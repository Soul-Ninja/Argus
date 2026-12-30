"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, call, isFinished, type Artifact, type Run, type RunEvent } from "./api";
import type { Report } from "./report";

const KINDS = [
  "run.queued", "run.started", "run.testing", "run.reporting", "run.cancel_requested", "run.finished",
  "page.visited", "case.finished",
];
const RETRY_MS = 3000;

type State = { run?: Run; events: RunEvent[]; error?: unknown; connected: boolean };

/** Load a run and follow it until it ends. A reload replays every event from the start. */
export function useRun(id: string) {
  const [state, setState] = useState<State>({ events: [], connected: true });

  useEffect(() => {
    let stopped = false;
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let last = 0;

    async function load() {
      try {
        const run = await call<Run>(`/v1/runs/${id}`);
        if (stopped) return;
        setState((s) => ({ ...s, run, error: undefined, connected: true }));
        if (!isFinished(run)) follow();
      } catch (error) {
        if (stopped) return;
        setState((s) => ({ ...s, error, connected: false }));
        const permanent = error instanceof ApiError && error.status >= 400 && error.status < 500;
        if (!permanent) timer = setTimeout(load, RETRY_MS);
      }
    }

    function follow() {
      const stream = (source = new EventSource(`/v1/runs/${id}/events`));
      stream.onopen = () => setState((s) => ({ ...s, connected: true }));
      stream.onerror = () => {
        setState((s) => ({ ...s, connected: false }));
        // The browser resumes a dropped stream itself, but gives up when the server refuses it.
        if (stream.readyState === EventSource.CLOSED) timer = setTimeout(load, RETRY_MS);
      };
      for (const kind of KINDS) {
        stream.addEventListener(kind, (message) => {
          const event: RunEvent = JSON.parse(message.data);
          if (event.sequence <= last) return; // Replayed after a reconnect
          last = event.sequence;
          setState((s) => ({ ...s, events: [...s.events, event] }));
          if (kind === "run.finished") {
            stream.close();
            load();
          }
        });
      }
    }

    load();
    return () => {
      stopped = true;
      source?.close();
      clearTimeout(timer);
    };
  }, [id]);

  const setRun = useCallback((run: Run) => setState((s) => ({ ...s, run })), []);
  return { ...state, setRun };
}

type ReportState = { report?: Report; artifacts?: Artifact[]; error?: unknown };

/** The full report of a completed run. Without a report, the evidence was deleted or has expired. */
export function useReport(runId: string) {
  const [state, setState] = useState<ReportState>({});

  useEffect(() => {
    let stopped = false;
    (async () => {
      try {
        const artifacts = await call<Artifact[]>(`/v1/runs/${runId}/artifacts`);
        const report = artifacts.some((a) => a.name === "report.json")
          ? await call<Report>(`/v1/runs/${runId}/artifacts/report.json`)
          : undefined;
        if (!stopped) setState({ artifacts, report });
      } catch (error) {
        if (!stopped) setState({ error });
      }
    })();
    return () => {
      stopped = true;
    };
  }, [runId]);

  const forget = useCallback(() => setState({ artifacts: [] }), []);
  return { ...state, forget };
}
