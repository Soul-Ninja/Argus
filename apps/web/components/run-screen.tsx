"use client";

import Link from "next/link";
import { useState } from "react";
import { ApiError, isFinished, post, type Run } from "@/lib/api";
import { demoName, when } from "@/lib/text";
import { useRun } from "@/lib/use-run";
import { Bug } from "./eyes";
import { LiveRun } from "./live-run";
import { Problem } from "./problem";
import { Results } from "./results";

export function RunScreen({ id }: { id: string }) {
  const { run, events, error, connected, setRun } = useRun(id);
  const [cancelling, setCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<unknown>();

  if (!run) {
    if (error instanceof ApiError && (error.status === 404 || error.status === 422)) {
      return (
        <main className="lost">
          <Bug name="loads" />
          <h1>Run not found</h1>
          <p>Runs are private to the browser that started them, and that access lasts seven days.</p>
          <p><Link href="/">Start a new run</Link></p>
        </main>
      );
    }
    return <main>{error ? <Problem error={error} /> : <div className="skeleton" aria-label="Loading run" role="status" />}</main>;
  }

  async function cancel() {
    setCancelling(true);
    setCancelError(undefined);
    try {
      setRun(await post<Run>(`/v1/runs/${id}/cancel`));
    } catch (problem) {
      setCancelError(problem);
    }
    setCancelling(false);
  }

  const stopping = run.cancel_requested || events.some((e) => e.kind === "run.cancel_requested");
  return (
    <main>
      <header className="run-head">
        <div>
          <h1>{demoName(run.demo)}</h1>
          <p>
            {run.parent_id && <><Link href={`/runs/${run.parent_id}`}>Retest of an earlier run</Link>, </>}
            {run.parent_id ? "started" : "Started"} {when(run.created_at)}
          </p>
        </div>
        {!isFinished(run) && (
          <button onClick={cancel} disabled={cancelling || stopping}>{stopping ? "Stopping…" : "Cancel run"}</button>
        )}
      </header>
      <Problem error={cancelError} />
      {isFinished(run) ? <Results run={run} /> : <LiveRun run={run} events={events} connected={connected} />}
    </main>
  );
}
