"use client";

import Image from "next/image";
import Link from "next/link";
import { useEffect, useState } from "react";
import { call, isFinished, type RunListItem } from "@/lib/api";
import { demoName, statusName, when } from "@/lib/text";
import { Problem } from "./problem";

export function RunHistory() {
  const [runs, setRuns] = useState<RunListItem[]>();
  const [error, setError] = useState<unknown>();

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      let again = true;
      try {
        const latest = await call<RunListItem[]>("/v1/runs");
        if (stopped) return;
        setRuns(latest);
        setError(undefined);
        again = latest.some((run) => !isFinished(run));
      } catch (problem) {
        if (stopped) return;
        setError(problem);
      }
      if (again) timer = setTimeout(load, 3000);
    }
    load();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  return (
    <>
      <Problem error={error} />
      {!runs && !error && <div className="skeleton" aria-label="Loading runs" role="status" />}
      {runs?.length === 0 && (
        <div className="nothing">
          <Image src="/cow.svg" width={186} height={140} alt="" unoptimized />
          <p>No runs yet. Start one and its live progress, verdict and evidence will be kept here.</p>
        </div>
      )}
      {runs && runs.length > 0 && (
        <>
          <ul className="history">
            {runs.map((run) => (
              <li key={run.id}>
                <Link href={`/runs/${run.id}`}>
                  <span><strong>{demoName(run.demo)}</strong><small>{run.parent_id ? "Retest, " : ""}{when(run.created_at)}</small></span>
                  <span className="result">
                    <span className="mark" data-verdict={run.verdict ?? run.status}>{run.verdict ?? statusName(run.status)}</span>
                    {run.score !== null && <small>Score {Math.round(run.score)}</small>}
                  </span>
                </Link>
              </li>
            ))}
          </ul>
          {runs.length === 50 && <p className="note">Showing the 50 newest runs.</p>}
        </>
      )}
    </>
  );
}
