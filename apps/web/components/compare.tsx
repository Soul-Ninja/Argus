"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { call, isSite, type Change, type Run, type RunListItem } from "@/lib/api";
import { count, demoName, describeCase, sentenceCase, when } from "@/lib/text";
import { OutcomeLabel } from "./outcome";
import { Problem } from "./problem";

const ORDER: Change["change"][] = ["new", "persistent", "unverified", "resolved", "unchanged"];

export function Changes({ changes }: { changes: Change[] }) {
  return (
    <ul className="feed">
      {changes.map((c) => {
        const { check, where } = describeCase(c.case);
        return (
          <li key={c.case} className="change">
            <strong className="tag">{sentenceCase(c.change)}</strong>
            <span><strong>{check}</strong><small>{where}</small></span>
            <span className="shift"><Result outcome={c.before} /> then <Result outcome={c.after} /></span>
          </li>
        );
      })}
    </ul>
  );
}

function Result({ outcome }: { outcome: Change["before"] }) {
  return outcome ? <OutcomeLabel outcome={outcome} /> : <span>Not checked</span>;
}

/** Offers earlier full runs that were asked to cover the same amount. */
export function CompareRuns({ run }: { run: Run }) {
  const [runs, setRuns] = useState<RunListItem[]>([]);
  const [chosen, setChosen] = useState("");
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    let stopped = false;
    call<RunListItem[]>("/v1/runs").then(
      (all) => {
        if (stopped) return;
        setRuns(all.filter((r) =>
          r.status === "completed" && !r.parent_id && r.page_targets === run.page_targets &&
          (r.demo === run.demo || (!isSite(r) && !isSite(run))) &&
          Date.parse(r.created_at) < Date.parse(run.created_at)));
      },
      (problem) => !stopped && setError(problem),
    );
    return () => {
      stopped = true;
    };
  }, [run]);

  if (runs.length === 0 && !error) return null;
  return (
    <section aria-labelledby="compare">
      <h2 id="compare">Compare with an earlier run</h2>
      <Problem error={error} />
      {runs.length > 0 && (
        <label className="field compare">
          Earlier run
          <select value={chosen} onChange={(e) => setChosen(e.target.value)}>
            <option value="">Choose a run</option>
            {runs.map((r) => (
              <option key={r.id} value={r.id}>{demoName(r.demo)}, {when(r.created_at)}, {r.verdict}</option>
            ))}
          </select>
        </label>
      )}
      {chosen && <Comparison key={chosen} runId={run.id} earlier={chosen} />}
    </section>
  );
}

function Comparison({ runId, earlier }: { runId: string; earlier: string }) {
  const [changes, setChanges] = useState<Change[]>();
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    let stopped = false;
    call<Change[]>(`/v1/runs/${runId}/comparison?earlier=${earlier}`).then(
      (found) => !stopped && setChanges(found),
      (problem) => !stopped && setError(problem),
    );
    return () => {
      stopped = true;
    };
  }, [runId, earlier]);

  if (error) return <Problem error={error} />;
  if (!changes) return <div className="skeleton" aria-label="Comparing runs" role="status" />;
  const problems = changes
    .filter((c) => c.before === "fail" || c.after === "fail")
    .sort((a, b) => ORDER.indexOf(a.change) - ORDER.indexOf(b.change));
  const unchanged = changes.filter((c) => c.change === "unchanged").length;
  const unclear = changes.length - problems.length - unchanged;
  return (
    <>
      {problems.length > 0 ? <Changes changes={problems} /> : <p>Neither run has a confirmed failure.</p>}
      <p className="note">
        {count(unchanged, "other check")} passed both times.
        {unclear > 0 && ` ${count(unclear, "other check")} had no clear result in at least one run.`}
        {problems.some((c) => c.change === "unverified") && " Unverified means one run has no clear result, so the problem can't be called new or fixed."}
        {" "}<Link href={`/runs/${earlier}`}>Open the earlier run</Link>
      </p>
    </>
  );
}
