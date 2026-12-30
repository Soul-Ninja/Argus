"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { isSite, post, type Demo, type RetestRequest, type Run } from "@/lib/api";
import { count, demoName } from "@/lib/text";
import { Problem } from "./problem";

export function Retest({ run, caseKeys }: { run: Run; caseKeys: string[] }) {
  const router = useRouter();
  const same = run.demo as Demo;
  const [build, setBuild] = useState<Demo>("repaired");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function retest(event: React.SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const child = await post<Run>(`/v1/runs/${run.id}/retest`, { case_keys: caseKeys, demo: isSite(run) ? null : build } satisfies RetestRequest);
      router.push(`/runs/${child.id}`);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <form className="retest" onSubmit={retest}>
      {!isSite(run) && (
        <label className="field">
          Retest against
          <select value={build} onChange={(e) => setBuild(e.target.value as Demo)}>
            <option value="repaired">{demoName("repaired")}</option>
            {same !== "repaired" && <option value={same}>{demoName(same)} (same build)</option>}
          </select>
        </label>
      )}
      <button className="primary" disabled={busy}>{busy ? "Starting…" : `Retest ${count(caseKeys.length, "failed check")}`}</button>
      <Problem error={error} />
    </form>
  );
}
