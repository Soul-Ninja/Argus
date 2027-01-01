"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { post, type Demo, type Run, type RunRequest } from "@/lib/api";
import { DEMOS } from "@/lib/text";
import { Bug, Eye } from "./eyes";
import { Problem } from "./problem";

export function StartRun() {
  const router = useRouter();
  const [demo, setDemo] = useState<Demo>("checkout");
  const [targets, setTargets] = useState(50);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function start(event: React.SubmitEvent) {
    event.preventDefault();
    setBusy(true);
    setError(undefined);
    try {
      const run = await post<Run>("/v1/runs", { demo, page_targets: targets } satisfies RunRequest);
      router.push(`/runs/${run.id}`);
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <form className="start" onSubmit={start}>
      <fieldset className="stores">
        <legend>Store to test</legend>
        {(Object.keys(DEMOS) as Demo[]).map((name) => (
          <label key={name} className="choice">
            <input type="radio" name="demo" value={name} checked={demo === name} onChange={() => setDemo(name)} />
            {DEMOS[name].bug ? <Bug name={DEMOS[name].bug} /> : <Eye />}
            <span><strong>{DEMOS[name].name}</strong><small>{DEMOS[name].about}</small></span>
          </label>
        ))}
      </fieldset>
      <label className="field">
        How much to test
        <select value={targets} onChange={(e) => setTargets(Number(e.target.value))}>
          <option value={50}>Whole store</option>
          <option value={4}>Quick look, 4 page visits</option>
        </select>
      </label>
      <Problem error={error} />
      <button className="primary" disabled={busy}>{busy ? "Starting…" : "Start test run"}</button>
    </form>
  );
}
