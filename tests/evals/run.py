"""Measure Argus on pages whose faults are known. `uv run qa-eval --suite frontend-v1`"""

import argparse
import json
import platform
import re
import tempfile
import time
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path

from argus_worker.planner import Target
from argus_worker.records import Case, Category, Click, Fill, Goto, Severity, Visible
from argus_worker.run import Limits, Run, explore

from .site import PAGES, Site

HERE = Path(__file__).parent
TARGET_RECALL = 0.85


def _journey(name: str, viewport: str, page: str, steps: tuple, heading: str) -> Case:
    return Case(
        key=f"journey:{page}:{viewport}", page=page, viewport=viewport, category=Category.FUNCTIONALITY,
        preconditions=(), steps=(Goto(page), *steps), expected=Visible("heading", heading, 3000, "Owner's journey"),
        severity=Severity.MAJOR, severity_reason=f"Visitors cannot {name}", writes=True,
    )


def declared() -> Target:
    """What an owner would state, the same for both builds: three journeys and one scroll budget for all pages."""
    journeys = [
        _journey(name, viewport, page, steps, heading)
        for viewport in ("desktop", "mobile")
        for name, page, steps, heading in (
            ("place an order", "/order", (Fill("Name", "Sam Sample"), Click("button", "Place order")), "Order received"),
            ("subscribe", "/newsletter", (Fill("Email", "sam@example.test"), Click("button", "Subscribe")), "You are subscribed"),
            ("find a product", "/search", (Fill("Find a product", "lamp"), Click("button", "Search")), "Results"),
        )
    ]
    return Target(journeys=tuple(journeys), scroll_budgets_ms=dict.fromkeys(PAGES, 300))


def compact(run: Run) -> dict:
    """The part of a run that scoring needs, kept in the results so they can be checked by hand."""
    pages = {r.case.key: r.case.page for r in run.results}
    conclusive = {r.case.page for r in run.results if r.outcome in ("pass", "fail")}
    return {
        "findings": [
            {"pages": sorted({pages[k] for k in f.case_keys}), "kinds": sorted({k.split(":")[0] for k in f.case_keys}),
             "symptom": f.symptom} for f in run.findings],
        "tested": sorted(conclusive),
        "outcomes": {str(o): n for o, n in run.score.outcomes.items()},
        "interrupted": run.interrupted,
    }


def score(seeds: list[dict], seeded: dict, clean: dict) -> dict:
    """Each seed counts once, and each finding can explain only one seed."""
    left, found = list(seeded["findings"]), []
    for seed in seeds:
        match = next((f for f in left if seed["page"] in f["pages"] and set(seed["kinds"]) & set(f["kinds"])
                      and re.search(seed["symptom"], f["symptom"])), None)
        if match:
            left.remove(match)
            found.append(seed["id"])
    controls = [page for page in PAGES if page in clean["tested"]]
    flagged = sorted({page for f in clean["findings"] for page in f["pages"]})
    return {
        "found": found,
        "missed": [s["id"] for s in seeds if s["id"] not in found],
        "recall": len(found) / len(seeds),
        "unsupported": left,  # Reported on the seeded build, but matching no seed
        "controls_tested": len(controls),
        "controls_flagged": [p for p in controls if p in flagged],
        "controls_not_tested": [p for p in PAGES if p not in controls],
        "false_positive_rate": len([p for p in controls if p in flagged]) / len(controls) if controls else None,
        "other_pages_flagged": [p for p in flagged if p not in PAGES],
    }


def measure(seeds: list[dict]) -> dict:
    record = {}
    for name in ("seeded", "clean"):
        with Site(seeded=name == "seeded") as site, tempfile.TemporaryDirectory() as folder:
            start = time.monotonic()
            run = explore(site.url, lambda: None, declared(), Path(folder), limits=Limits(seconds=1800))
            record[name] = compact(run) | {"seconds": round(time.monotonic() - start, 1)}
    return score(seeds, record["seeded"], record["clean"]) | record


def summarize(seeds: list[dict], runs: list[dict]) -> dict:
    recalls = [r["recall"] for r in runs]
    return {
        "recall_lowest": min(recalls), "recall_highest": max(recalls), "target_recall": TARGET_RECALL,
        "target_met": min(recalls) >= TARGET_RECALL,
        "times_found": {s["id"]: sum(s["id"] in r["found"] for r in runs) for s in seeds},
        "false_positive_rates": [r["false_positive_rate"] for r in runs],
        "unsupported_findings": [len(r["unsupported"]) for r in runs],
        "seconds": [r["seeded"]["seconds"] + r["clean"]["seconds"] for r in runs],
        "model_tokens": 0, "model_cost": 0,  # The planner is rule-based
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--suite", choices=["frontend-v1"], default="frontend-v1")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", type=Path, help="where to save the full results as JSON")
    args = parser.parse_args(argv)
    seeds = json.loads((HERE / f"{args.suite}.json").read_text(encoding="utf-8"))["seeds"]
    runs = []
    for number in range(1, args.runs + 1):
        runs.append(measure(seeds))
        last = runs[-1]
        print(f"Run {number}: found {len(last['found'])} of {len(seeds)}, flagged {len(last['controls_flagged'])} of "
              f"{last['controls_tested']} clean pages, {len(last['unsupported'])} unsupported", flush=True)
    summary = summarize(seeds, runs)
    for seed in seeds:
        print(f"  {summary['times_found'][seed['id']]}/{args.runs}  {seed['group']:<12} {seed['fault']}")
    print(f"Lowest recall {summary['recall_lowest']:.0%}, target {TARGET_RECALL:.0%}")
    if args.out:
        record = {
            "suite": args.suite, "measured": f"{datetime.now(UTC):%Y-%m-%d}", "playwright": version("playwright"),
            "system": f"{platform.system()} {platform.machine()}", "summary": summary, "runs": runs,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    return 0 if summary["target_met"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
