"use client";

import { artifactUrl, type Artifact, type Run } from "@/lib/api";
import type { CaseResult, Report } from "@/lib/report";
import { count, describeCase, endingOf, sentenceCase } from "@/lib/text";
import { useReport } from "@/lib/use-run";
import { Cases } from "./cases";
import { Changes, CompareRuns } from "./compare";
import { DeleteEvidence } from "./delete-evidence";
import { Problem } from "./problem";
import { Retest } from "./retest";

type Summary = NonNullable<Run["summary"]>;

export function Results({ run }: { run: Run }) {
  const { summary } = run;
  if (!summary) {
    return (
      <section className="verdict">
        <h2>No result</h2>
        <p>
          {run.completion_reason === "cancelled"
            ? "The run was cancelled before any testing started."
            : "The run stopped before it could record anything. This says nothing about the store, so start another run."}
        </p>
      </section>
    );
  }
  return <Completed run={run} summary={summary} />;
}

function Completed({ run, summary }: { run: Run; summary: Summary }) {
  const { report, artifacts, error, forget } = useReport(run.id);
  const failed = [...new Set(summary.findings.flatMap((f) => f.case_keys))];

  return (
    <>
      <section className="verdict" data-verdict={summary.verdict}>
        <h2>{summary.verdict}</h2>
        <p>{endingOf(run.completion_reason)}</p>
        <dl>
          <div>
            <dt>Score</dt>
            <dd>{summary.score === null ? "Not scored" : `${Math.round(summary.score)} of 100`}{summary.provisional && <small>Provisional</small>}</dd>
          </div>
          <Figure name="Checks passed" value={summary.pass_rate} />
          <Figure name="Pages covered" value={summary.page_coverage} />
          <Figure name="Checks covered" value={summary.case_coverage} />
        </dl>
        {summary.incomplete_reasons.length > 0 && (
          <>
            <h3>Why this is not a full verdict</h3>
            <ul>{summary.incomplete_reasons.map((reason) => <li key={reason}>{reason}</li>)}</ul>
          </>
        )}
      </section>

      {summary.comparison && (
        <section>
          <h2>Compared with the earlier run</h2>
          <Changes changes={summary.comparison} />
        </section>
      )}

      <section>
        <h2>{summary.findings.length ? count(summary.findings.length, "confirmed problem") : "No confirmed problems"}</h2>
        {summary.findings.length === 0 && (
          <p className="empty">
            {summary.verdict === "Incomplete"
              ? "Nothing that was tested failed twice in a row. The run did not cover everything, so this is not a clean bill of health."
              : "Nothing that was tested failed."}
          </p>
        )}
        {summary.findings.map((finding) => (
          <Finding key={finding.symptom} finding={finding} run={run} report={report} />
        ))}
        {failed.length > 0 && run.status === "completed" && <Retest run={run} caseKeys={failed} />}
      </section>

      {!run.parent_id && <CompareRuns run={run} />}

      <Problem error={error} />
      {!report && !error && !artifacts && <div className="skeleton" aria-label="Loading evidence" role="status" />}
      {artifacts && !report && <p className="empty">The detailed evidence for this run is gone. It was deleted, or its seven days are over.</p>}
      {report && (
        <>
          <Cases runId={run.id} cases={report.cases} />
          <Pages inventory={report.inventory} />
        </>
      )}
      {artifacts && report && <Downloads runId={run.id} artifacts={artifacts} specs={report.specs} />}
      {artifacts && artifacts.length > 0 && <DeleteEvidence runId={run.id} onDeleted={forget} />}
    </>
  );
}

function Figure({ name, value }: { name: string; value: Summary["pass_rate"] }) {
  return (
    <div>
      <dt>{name}</dt>
      <dd>{value.count} of {value.total}{value.percent !== null && <small>{Math.floor(value.percent)}%</small>}</dd>
    </div>
  );
}

function Finding({ finding, run, report }: { finding: Summary["findings"][number]; run: Run; report?: Report }) {
  const results = (report?.cases ?? []).filter((c) => finding.case_keys.includes(c.case.key));
  const shown = results[0]?.attempts[0];
  const specs = report?.specs.filter((s) => s.file && finding.case_keys.includes(s.case_key)) ?? [];
  return (
    <article className="finding">
      <h3><span className="tag">{sentenceCase(finding.severity)}</span> {finding.severity_reason}</h3>
      <p>{finding.symptom}</p>
      <div className="evidence">
        {shown && (
          <div>
            <h4>How to reproduce it</h4>
            <ol>{shown.actions.map((a) => <li key={a.id}>{a.summary}</li>)}</ol>
          </div>
        )}
        <div>
          <h4>Affected checks</h4>
          <ul>
            {finding.case_keys.map((key) => {
              const { check, where } = describeCase(key);
              return <li key={key}>{check}{where && `, ${where}`}</li>;
            })}
          </ul>
          {specs.map((s) => (
            <p key={s.case_key}>
              <a href={artifactUrl(run.id, `specs/${s.file}`)} download>Download the Playwright test, {describeCase(s.case_key).where}</a>
              <small>{s.reason}</small>
            </p>
          ))}
        </div>
      </div>
      <div className="shots">{results.map((r) => <Shot key={r.case.key} runId={run.id} result={r} />)}</div>
      {report && <p className="note">Anything typed into a form is covered in screenshots.</p>}
    </article>
  );
}

function Shot({ runId, result }: { runId: string; result: CaseResult }) {
  const shot = result.attempts[0]?.screenshot;
  if (!shot) return null;
  return (
    <figure className={result.case.viewport}>
      <img src={artifactUrl(runId, shot)} loading="lazy" alt={`${result.case.page} on ${result.case.viewport} when the check failed`} />
      <figcaption>{result.case.page} on {result.case.viewport}</figcaption>
    </figure>
  );
}

function Pages({ inventory }: { inventory: Report["inventory"] }) {
  const skipped = Object.entries(inventory.skipped);
  return (
    <section>
      <h2>Pages</h2>
      <div className="scroll" tabIndex={0} role="region" aria-label="Pages">
        <table>
          <thead><tr><th>Page</th><th>Result</th><th>Found through</th></tr></thead>
          <tbody>
            {inventory.pages.map((p) => (
              <tr key={p.url}>
                <td><code>{p.url}</code></td>
                <td>{sentenceCase(p.status)}{p.reason && <small>{p.reason}</small>}</td>
                <td>{sentenceCase(p.source)}{p.found_on && <> on <code>{p.found_on}</code></>}</td>
              </tr>
            ))}
            {skipped.map(([url, reason]) => (
              <tr key={url}><td><code>{url}</code></td><td>Skipped<small>{reason}</small></td><td>Link</td></tr>
            ))}
            {inventory.templates.map((route) => (
              <tr key={route}><td><code>{route}</code></td><td>Unresolved<small>No concrete address was found</small></td><td>Route pattern</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

function Downloads({ runId, artifacts, specs }: { runId: string; artifacts: Artifact[]; specs: Report["specs"] }) {
  const files = artifacts.filter((a) => !a.name.endsWith(".png"));
  const withheld = specs.filter((s) => !s.file);
  return (
    <section>
      <h2>Downloads</h2>
      <ul className="files">
        {files.map((a) => (
          <li key={a.name}><a href={artifactUrl(runId, a.name)} download>{a.name}</a><small>{Math.max(1, Math.round(a.size / 1024))} KB</small></li>
        ))}
      </ul>
      {withheld.map((s) => <p key={s.case_key} className="note">No test for {describeCase(s.case_key).check.toLowerCase()}, {describeCase(s.case_key).where}. {s.reason}</p>)}
    </section>
  );
}
