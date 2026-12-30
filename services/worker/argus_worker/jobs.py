"""The worker process. It claims queued runs, executes them and cleans up after lost workers."""

import json
import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from uuid import UUID

from .cases import DEMO_STORE
from .demo import run_demo
from .devdb import DATA, database_url
from .html_report import render
from .monitor import Monitor
from .planner import plan_cases
from .records import Case, Outcome
from .run import Limits
from .storage import LostLease, Storage

REPAIRED = "repaired"
CANCELLED = "The run was cancelled"
log = logging.getLogger("argus.worker")


def artifact_root() -> Path:
    return Path(os.environ.get("ARTIFACT_ROOT", DATA / "artifacts"))


class LeaseMonitor(Monitor):
    """Keeps the lease alive in the background and relays progress and cancellation."""

    def __init__(self, storage: Storage, run: dict, folder: Path, interval: float = 1):
        self._storage, self._run, self._folder, self._interval = storage, run, folder, interval
        self._lost = self._cancelled = False
        self._done = threading.Event()
        self._thread = threading.Thread(target=self._keep_alive, daemon=True)

    def __enter__(self) -> "LeaseMonitor":
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._done.set()
        self._thread.join()

    def _keep_alive(self) -> None:
        while not self._done.wait(self._interval):
            try:
                self._cancelled = self._storage.renew(self._run["id"], self._run["lease_token"])
            except LostLease:
                self._lost = True
                return
            except Exception:
                log.warning("Could not renew the lease on run %s", self._run["id"])

    def phase(self, status: str, payload: dict) -> None:
        self._storage.emit(self._run["id"], self._run["lease_token"], f"run.{status}", payload, status)

    def emit(self, kind: str, payload: dict) -> None:
        if payload.get("evidence"):
            self._storage.add_artifacts(self._run["id"], self._run["lease_token"], self._folder)
        self._storage.emit(self._run["id"], self._run["lease_token"], kind, payload)

    def checkpoint(self, report: Callable[[], dict]) -> None:
        self._storage.checkpoint(self._run["id"], self._run["lease_token"], report())

    def stop_reason(self) -> str | None:
        if self._lost:
            raise LostLease
        return CANCELLED if self._cancelled else None


def work_once(storage: Storage, root: Path) -> bool:
    """Handle one run. Returns whether there was anything to do."""
    if lost := storage.take_expired():
        log.warning("Reporting run %s after its worker stopped", lost["id"])
        _publish(storage, lost, root / str(lost["id"]), lost["report"], "worker_lost")
        return True
    run = storage.claim()
    if run is None:
        return False
    folder = root / str(run["id"])
    folder.mkdir(parents=True, exist_ok=True)
    try:
        try:
            with LeaseMonitor(storage, run, folder) as monitor:
                report, reason = _execute(storage, run, folder, monitor)
        except LostLease:
            raise
        except Exception:
            log.exception("Run %s failed", run["id"])
            report, reason = storage.get_run(run["id"])["report"], "runner_error"
        _publish(storage, run, folder, report, reason)
    except LostLease:
        log.warning("Run %s was taken over by another worker", run["id"])
    return True


def _execute(storage: Storage, run: dict, folder: Path, monitor: Monitor) -> tuple[dict, str]:
    parent = storage.get_run(run["parent_id"]) if run["parent_id"] else None
    limits = Limits(page_targets=run["page_targets"])
    result, specs = run_demo(
        None if run["demo"] == REPAIRED else run["demo"],
        folder,
        limits=limits,
        monitor=monitor,
        cases=select_cases(parent["report"], run["case_keys"]) if parent else None,
    )
    report = result.as_dict() | {"specs": [asdict(s) for s in specs]}
    if parent:
        report["comparison"] = compare(parent["report"], report)
    interrupted = result.interrupted or ""
    if CANCELLED in interrupted:
        return report, "cancelled"
    return report, "limit_reached" if "limit was reached" in interrupted else "finished"


def _publish(storage: Storage, run: dict, folder: Path, report: dict | None, reason: str) -> None:
    if report:
        folder.mkdir(parents=True, exist_ok=True)
        text = json.dumps({"run_id": str(run["id"]), "completion_reason": reason} | report, indent=2)
        (folder / "report.json").write_text(text, encoding="utf-8")
        try:
            (folder / "report.html").write_text(render(run, report, reason, folder), encoding="utf-8")
        except Exception:
            log.exception("No HTML report for run %s", run["id"])  # A copy must not cost the result
        storage.add_artifacts(run["id"], run["lease_token"], folder)
    storage.finish(run["id"], run["lease_token"], report, reason)


def select_cases(report: dict, keys: list[str]) -> list[Case]:
    """Rebuild chosen cases from the parent's inventory, so their meaning cannot drift."""
    pages = report["inventory"]["pages"]
    loaded = [p["url"] for p in pages if p["status"] == "loaded"]
    unreachable = [p["url"] for p in pages if p["status"] == "unreachable"]
    # A retest records its pages as selected, and its own cases can be retested in turn.
    loaded += [p["url"] for p in pages if p["status"] == "selected"]
    known = {c.key: c for c in plan_cases(DEMO_STORE, loaded, unreachable)}
    return [known[key] for key in keys]


def compare(before: dict, after: dict, *, include_missing: bool = False) -> list[dict]:
    """Classify each case of `after`, and with `include_missing` those only `before` has.

    A case that one run lacks has no outcome there, so its change is unverified.
    """
    old = {c["case"]["key"]: c["outcome"] for c in before["cases"]}
    new = {c["case"]["key"]: c["outcome"] for c in after["cases"]}
    keys = dict.fromkeys([*new, *old]) if include_missing else new
    changes = []
    for key in keys:
        was, now = old.get(key), new.get(key)
        change = {
            (Outcome.FAIL, Outcome.PASS): "resolved",
            (Outcome.FAIL, Outcome.FAIL): "persistent",
            (Outcome.PASS, Outcome.FAIL): "new",
            (Outcome.PASS, Outcome.PASS): "unchanged",
        }.get((was, now), "unverified")
        changes.append({"case": key, "before": was, "after": now, "change": change})
    return changes


def delete_evidence(storage: Storage, root: Path, run_id: UUID) -> None:
    """Remove a finished run's evidence for its owner. The verdict and findings stay."""
    storage.revoke_evidence(run_id)  # Unreadable from here on, even if a file cannot be removed yet
    folder = root / str(run_id)
    shutil.rmtree(folder, ignore_errors=True)
    if not folder.exists():
        storage.forget_artifacts(run_id)


def purge(storage: Storage, root: Path) -> None:
    storage.drop_expired_attempts()
    for artifact in storage.expired_artifacts():
        path = root / str(artifact["run_id"]) / artifact["name"]
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("Could not delete %s yet", path)  # It may be open. The next purge tries again
            continue
        storage.forget_artifact(artifact["run_id"], artifact["name"])


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    root, next_purge = artifact_root(), 0.0
    with Storage(database_url(), max_size=3) as storage:
        log.info("Waiting for runs")
        try:
            while True:
                if time.monotonic() > next_purge:
                    purge(storage, root)
                    next_purge = time.monotonic() + 3600
                if not work_once(storage, root):
                    time.sleep(0.5)
        except KeyboardInterrupt:
            log.info("Stopped")


if __name__ == "__main__":
    main()
