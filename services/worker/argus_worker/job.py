"""One run described as plain data, so the same work can happen here or inside a container."""

from dataclasses import asdict
from pathlib import Path

from .cases import select_cases
from .demo import run_demo
from .monitor import Monitor
from .planner import Target
from .run import Limits, explore

REPAIRED = "repaired"


def describe(run: dict, parent: dict | None) -> dict:
    """What a runner needs to know about a stored run. It never sees sessions, leases or URLs."""
    job = {"demo": run["demo"], "page_targets": run["page_targets"]}
    if parent:
        pages = [{"url": p["url"], "status": p["status"]} for p in parent["report"]["inventory"]["pages"]]
        job |= {"parent": {"inventory": {"pages": pages}}, "case_keys": run["case_keys"]}
    return job


def perform(job: dict, folder: Path, monitor: Monitor) -> dict:
    limits = Limits(page_targets=job["page_targets"])
    if "origin" in job:
        # A website has no declared journeys and no reset, so it is only read.
        run = explore(job["origin"], lambda: None, Target(), folder, limits=limits, monitor=monitor, proxy=job["proxy"])
        return run.as_dict() | {"specs": []}
    run, specs = run_demo(
        None if job["demo"] == REPAIRED else job["demo"],
        folder,
        limits=limits,
        monitor=monitor,
        cases=select_cases(job["parent"], job["case_keys"]) if "parent" in job else None,
    )
    return run.as_dict() | {"specs": [asdict(s) for s in specs]}
