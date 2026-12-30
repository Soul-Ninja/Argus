"""One run described as plain data, so the same work can happen here or inside a container."""

from dataclasses import asdict, replace
from pathlib import Path

from .cases import select_cases
from .demo import run_demo
from .monitor import Monitor
from .planner import Target
from .run import Limits, explore, retest

REPAIRED = "repaired"
SITE_SECONDS = 1200  # Visits to a website are spaced out, so a full run needs longer


def describe(run: dict, parent: dict | None) -> dict:
    """What a runner needs to know about a stored run. It never sees sessions, leases or URLs."""
    job = {"page_targets": run["page_targets"]}
    if run["demo"].startswith("https://"):
        job |= {"origin": run["demo"], "asset_hosts": run["asset_hosts"]}
        job |= {"routes": [r["route"] for r in run["repository"]["routes"]] if run["repository"] else []}
    else:
        job |= {"demo": run["demo"]}
    if parent:
        pages = [{"url": p["url"], "status": p["status"]} for p in parent["report"]["inventory"]["pages"]]
        job |= {"parent": {"inventory": {"pages": pages}}, "case_keys": run["case_keys"]}
    return job


def perform(job: dict, folder: Path, monitor: Monitor) -> dict:
    limits = Limits(page_targets=job["page_targets"])
    if "origin" in job:
        # A website has no declared journeys and no reset, so it is only read.
        limits = replace(limits, seconds=SITE_SECONDS)
        options = {"limits": limits, "monitor": monitor, "proxy": job.get("proxy"), "asset_hosts": job["asset_hosts"]}
        if "parent" in job:
            cases = select_cases(job["parent"], job["case_keys"], Target())
            run = retest(job["origin"], lambda: None, cases, folder, **options)
        else:
            run = explore(job["origin"], lambda: None, Target(), folder, routes=job["routes"], **options)
        return run.as_dict() | {"specs": []}
    run, specs = run_demo(
        None if job["demo"] == REPAIRED else job["demo"],
        folder,
        limits=limits,
        monitor=monitor,
        cases=select_cases(job["parent"], job["case_keys"]) if "parent" in job else None,
    )
    return run.as_dict() | {"specs": [asdict(s) for s in specs]}
