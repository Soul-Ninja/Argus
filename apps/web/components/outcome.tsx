import type { Outcome } from "@/lib/report";
import { sentenceCase } from "@/lib/text";

const SHAPES: Record<Outcome, React.ReactNode> = {
  pass: <><circle cx="8" cy="8" r="6.5" /><path d="m5 8.2 2.1 2.1L11 6" /></>,
  fail: <><circle cx="8" cy="8" r="6.5" /><path d="m5.7 5.7 4.6 4.6m0-4.6-4.6 4.6" /></>,
  inconclusive: <><circle cx="8" cy="8" r="6.5" strokeDasharray="2.6 2" /><path d="M5.5 8h5" /></>,
  blocked: <><circle cx="8" cy="8" r="6.5" /><path d="m3.6 12.4 8.8-8.8" /></>,
  error: <><path d="M8 1.8 14.8 14H1.2Z" /><path d="M8 6.2v3.6M8 11.7v.2" /></>,
};

export function OutcomeIcon({ outcome }: { outcome: Outcome }) {
  return <svg className={`icon ${outcome}`} viewBox="0 0 16 16" aria-hidden="true">{SHAPES[outcome]}</svg>;
}

/** Shape, colour and word together, so an outcome never depends on colour alone. */
export function OutcomeLabel({ outcome }: { outcome: Outcome }) {
  return <span className="outcome"><OutcomeIcon outcome={outcome} />{sentenceCase(outcome)}</span>;
}
