"use client";

import { useState } from "react";
import { call } from "@/lib/api";
import { Problem } from "./problem";

export function DeleteEvidence({ runId, onDeleted }: { runId: string; onDeleted: () => void }) {
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>();

  async function remove() {
    setBusy(true);
    setError(undefined);
    try {
      await call(`/v1/runs/${runId}/artifacts`, { method: "DELETE" });
      onDeleted();
    } catch (problem) {
      setError(problem);
      setBusy(false);
    }
  }

  return (
    <section>
      <h2>Delete evidence</h2>
      <p>Evidence is deleted after seven days. You can delete it now instead.</p>
      {asking ? (
        <div className="confirm" role="group" aria-label="Confirm deletion">
          <p>This removes the screenshots, step details, reports and generated tests for good. The verdict and the list of problems stay.</p>
          <button className="primary" onClick={remove} disabled={busy}>{busy ? "Deleting…" : "Delete for good"}</button>
          <button onClick={() => setAsking(false)} disabled={busy} autoFocus>Keep evidence</button>
        </div>
      ) : (
        <button onClick={() => setAsking(true)}>Delete evidence…</button>
      )}
      <Problem error={error} />
    </section>
  );
}
