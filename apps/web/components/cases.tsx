"use client";

import { useState } from "react";
import { artifactUrl } from "@/lib/api";
import { OUTCOMES, type Attempt, type CaseResult } from "@/lib/report";
import { count, describeCase, sentenceCase } from "@/lib/text";
import { Eyes } from "./eyes";
import { OutcomeLabel } from "./outcome";

const FILTERS = {
  outcome: { label: "Outcome", of: (c: CaseResult): string => c.outcome },
  page: { label: "Page", of: (c: CaseResult) => c.case.page },
  device: { label: "Device", of: (c: CaseResult) => c.case.viewport },
  severity: { label: "Severity if broken", of: (c: CaseResult) => c.case.severity },
};
type Name = keyof typeof FILTERS;
const NAMES = Object.keys(FILTERS) as Name[];
const NONE: Record<Name, string> = { outcome: "", page: "", device: "", severity: "" };

export function Cases({ runId, cases }: { runId: string; cases: CaseResult[] }) {
  const [chosen, setChosen] = useState(NONE);
  const shown = cases
    .filter((c) => NAMES.every((name) => !chosen[name] || FILTERS[name].of(c) === chosen[name]))
    .sort((a, b) => OUTCOMES.indexOf(a.outcome) - OUTCOMES.indexOf(b.outcome));

  return (
    <section>
      <h2>All checks</h2>
      <Eyes outcomes={cases.map((c) => c.outcome)} planned={cases.length} />
      <div className="filters">
        {NAMES.map((name) => (
          <label key={name} className="field">
            {FILTERS[name].label}
            <select value={chosen[name]} onChange={(e) => setChosen({ ...chosen, [name]: e.target.value })}>
              <option value="">All</option>
              {[...new Set(cases.map(FILTERS[name].of))].map((value) => (
                <option key={value} value={value}>{name === "page" ? value : sentenceCase(value)}</option>
              ))}
            </select>
          </label>
        ))}
      </div>
      <p role="status" className="note">Showing {shown.length} of {count(cases.length, "check")}.</p>
      {shown.length === 0 && (
        <p className="empty">No check matches these filters. <button onClick={() => setChosen(NONE)}>Clear filters</button></p>
      )}
      <div className="cases">
        {shown.map((c) => {
          const { check, where } = describeCase(c.case.key);
          return (
            <details key={c.case.key}>
              <summary>
                <OutcomeLabel outcome={c.outcome} />
                <span><strong>{check}</strong><small>{where}</small></span>
              </summary>
              <div className="detail">
                <p>{c.reason}</p>
                <p className="note">Expected {c.case.expected.check}. Source: {c.case.expected.source}.</p>
                {c.attempts.map((a) => <AttemptView key={a.number} runId={runId} attempt={a} result={c} />)}
              </div>
            </details>
          );
        })}
      </div>
    </section>
  );
}

function AttemptView({ runId, attempt, result }: { runId: string; attempt: Attempt; result: CaseResult }) {
  return (
    <div className="attempt">
      <div>
        <h3>{result.attempts.length === 1 ? "What happened" : attempt.number === 1 ? "First try" : "Clean replay"}</h3>
        <ol>
          {attempt.actions.map((a) => (
            <li key={a.id}>{a.summary}<small>{Math.round(a.duration_ms)} ms{!a.ok && ", did not work"}</small></li>
          ))}
        </ol>
        {attempt.alerts.map((text) => <p key={text}>The page said “{text}”</p>)}
        {attempt.page_errors.map((text) => <p key={text}>Script error: <code>{text}</code></p>)}
        <ul className="requests">
          {attempt.requests.map((r, i) => (
            <li key={i}><code>{r.method} {r.path}</code> <span>{r.status ?? "No response"}</span></li>
          ))}
        </ul>
      </div>
      {attempt.screenshot && (
        <figure className={result.case.viewport}>
          <img src={artifactUrl(runId, attempt.screenshot)} loading="lazy" alt={`${result.case.page} at the end of this try`} />
        </figure>
      )}
    </div>
  );
}
