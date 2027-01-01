import type { Outcome } from "@/lib/report";
import { count } from "@/lib/text";

export function Eye({ outcome }: { outcome?: Outcome }) {
  return (
    <svg className={`eye ${outcome ?? ""}`} viewBox="0 0 24 24" aria-hidden="true">
      <circle className="white" cx="12" cy="12" r="10" />
      <circle className="pupil" cx="13.5" cy="13" r="5" />
      <circle className="spark" cx="15.5" cy="11" r="1.6" />
    </svg>
  );
}

/** One eye for each check. It is shut until the check has a result. */
export function Eyes({ outcomes, planned }: { outcomes: Outcome[]; planned: number }) {
  if (planned === 0) return null;
  const failed = outcomes.filter((outcome) => outcome === "fail").length;
  const shut = Math.max(0, planned - outcomes.length);
  return (
    <div className="eyes" role="img" aria-label={`${count(outcomes.length, "eye")} open, one for each finished check. ${failed} saw a failure. ${shut} still shut.`}>
      {outcomes.map((outcome, i) => <Eye key={i} outcome={outcome} />)}
      {Array.from({ length: shut }, (_, i) => (
        <svg key={outcomes.length + i} className="eye shut" viewBox="0 0 24 24" aria-hidden="true"><path d="M3 12c5 6 13 6 18 0" /></svg>
      ))}
    </div>
  );
}

/** A drawing from public/bugs.svg, the same bugs as on the public website. */
export function Bug({ name }: { name: string }) {
  return <svg className="bug" viewBox="-70 -62 140 70" aria-hidden="true"><use href={`/bugs.svg#${name}`} x="-70" y="-62" width="140" height="70" /></svg>;
}
