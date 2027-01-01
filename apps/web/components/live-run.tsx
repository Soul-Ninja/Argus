import { artifactUrl, type Run, type RunEvent } from "@/lib/api";
import type { Outcome } from "@/lib/report";
import { count, describeCase, statusName } from "@/lib/text";
import { Eyes } from "./eyes";
import { OutcomeLabel } from "./outcome";

const PHASES = ["queued", "discovering", "testing", "reporting"];
type Finished = { case: string; outcome: Outcome; reason: string; evidence: string[] };

export function LiveRun({ run, events, connected }: { run: Run; events: RunEvent[]; connected: boolean }) {
  // Events arrive before the run itself is fetched again, so they decide the phase.
  let phase = run.status;
  let planned = 0;
  const pages: string[] = [];
  const cases: (Finished & { sequence: number })[] = [];
  for (const { kind, payload, sequence } of events) {
    if (kind === "run.started") phase = "discovering";
    else if (kind === "run.testing") [phase, planned] = ["testing", payload.cases as number];
    else if (kind === "run.reporting") phase = "reporting";
    else if (kind === "page.visited") pages.push(payload.page as string);
    else if (kind === "case.finished") cases.unshift({ ...(payload as Finished), sequence });
  }
  const latest = cases.find((c) => c.evidence.length > 0);
  const progress = {
    queued: "Waiting for a test worker to pick this up.",
    discovering: pages.length ? `${count(pages.length, "page")} visited so far.` : "Opening the site.",
    testing: `${cases.length} of ${count(planned, "check")} done.`,
    reporting: "Turning confirmed failures into tests you can download.",
  }[phase];

  return (
    <section aria-label="Live progress">
      <ol className="phases">
        {PHASES.map((name) => (
          <li key={name} aria-current={name === phase ? "step" : undefined}
              className={PHASES.indexOf(name) < PHASES.indexOf(phase) ? "done" : undefined}>
            {statusName(name)}
          </li>
        ))}
      </ol>
      <p role="status">{connected ? progress : "Connection lost. The run continues, and this page will catch up."}</p>
      <progress aria-label="Checks done" max={planned || 1} value={phase === "reporting" ? planned || 1 : cases.length} />
      <Eyes outcomes={cases.map((c) => c.outcome).reverse()} planned={planned} />
      <div className="live">
        <div>
          <h2>Latest results</h2>
          {cases.length === 0 && <p className="empty">Results appear here as each check finishes.</p>}
          <ul className="feed">
            {cases.map((c) => {
              const { check, where } = describeCase(c.case);
              return (
                <li key={c.sequence}>
                  <OutcomeLabel outcome={c.outcome} />
                  <span><strong>{check}</strong><small>{where}</small>{c.outcome !== "pass" && <span className="why">{c.reason}</span>}</span>
                </li>
              );
            })}
          </ul>
        </div>
        <div>
          <h2>In the browser</h2>
          {latest ? (
            <figure>
              <img src={artifactUrl(run.id, latest.evidence.at(-1)!)} alt={`The site during: ${describeCase(latest.case).check}`} />
              <figcaption>{describeCase(latest.case).check}, {describeCase(latest.case).where}</figcaption>
            </figure>
          ) : <p className="empty">The newest screenshot will show here.</p>}
        </div>
      </div>
    </section>
  );
}
