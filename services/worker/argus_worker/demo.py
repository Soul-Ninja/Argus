"""Explore the demo store, optionally with one seeded fault, and write a report."""

import argparse
import json
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path

from demo_store import FAULTS, DemoStore

from .cases import DEMO_STORE
from .monitor import Monitor
from .records import Case, Outcome
from .run import Limits, Run, explore, retest
from .scoring import show
from .specs import Build, Spec, write_specs


def run_demo(
    fault: str | None,
    folder: Path,
    *,
    limits: Limits = Limits(),
    monitor: Monitor = Monitor(),
    cases: list[Case] | None = None,
) -> tuple[Run, list[Spec]]:
    """Explore a demo store, or run only `cases`, then write tests for confirmed failures."""
    with DemoStore(fault=fault) as store:
        # The seeded fault is the answer key, so it is never passed to the explorer.
        if cases is None:
            run = explore(store.url, store.reset, DEMO_STORE, folder, limits=limits, monitor=monitor)
        else:
            run = retest(store.url, store.reset, cases, folder, limits=limits, monitor=monitor)
        monitor.phase("reporting", {})
        if monitor.stop_reason():
            return run, []
        with DemoStore() as repaired:
            specs = write_specs(
                run.results, folder / "specs", Build(store.url, store.reset), Build(repaired.url, repaired.reset)
            )
    return run, specs


def exit_code(run: Run) -> int:
    outcomes = {r.outcome for r in run.results}
    if Outcome.FAIL in outcomes:
        return 1
    return 0 if outcomes == {Outcome.PASS} and not run.interrupted else 2


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fault", choices=FAULTS, help="seed one fault")
    parser.add_argument("--page-targets", type=int, default=Limits.page_targets, help="page and viewport pairs to visit")
    parser.add_argument("--out", type=Path, default=Path("artifacts"), help="directory for run evidence")
    args = parser.parse_args(argv)

    run_id = f"{datetime.now(UTC):%Y%m%dT%H%M%S%fZ}"
    folder = args.out / run_id
    folder.mkdir(parents=True)
    run, specs = run_demo(args.fault, folder, limits=Limits(page_targets=args.page_targets))
    report = folder / "report.json"
    record = {"run_id": run_id} | run.as_dict() | {"specs": [asdict(s) for s in specs]}
    report.write_text(json.dumps(record, indent=2), encoding="utf-8")

    score = run.score
    print("Pages")
    for page in run.inventory.pages.values():
        print(f"  {page.status:<12} {page.url} ({page.source}){f': {page.reason}' if page.reason else ''}")
    print("Cases: " + ", ".join(f"{n} {o}" for o, n in score.outcomes.items() if n))
    for result in run.results:
        if result.outcome is not Outcome.PASS:
            print(f"  {result.outcome.upper()} {result.case.key}")
    for finding in run.findings:
        print(f"Finding ({finding.severity}, {len(finding.case_keys)} case(s)): {finding.symptom}")
    for spec in specs:
        print(f"Test {spec.status}: {spec.file or spec.case_key}. {spec.reason}")
    print(f"Verdict: {score.verdict}")
    print(f"Score: {show(score.overall)}{' (provisional)' if score.provisional else ''}")
    print(f"Pass rate {score.pass_rate}, page coverage {score.page_coverage}, case coverage {score.case_coverage}")
    for reason in score.incomplete_reasons:
        print(f"  - {reason}")
    print(f"Report: {report}")
    return exit_code(run)


if __name__ == "__main__":
    raise SystemExit(main())
