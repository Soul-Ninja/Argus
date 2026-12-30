"""The worker process. It claims queued runs, executes them and cleans up after lost workers."""

import argparse
import json
import logging
import os
import shutil
import threading
import time
from collections.abc import Callable
from pathlib import Path
from uuid import UUID

from . import container, job
from .devdb import DATA, database_url
from .html_report import render
from .monitor import Monitor
from .records import Outcome
from .routes import locate
from .storage import LostLease, Storage

CANCELLED = "The run was cancelled"
log = logging.getLogger("argus.worker")
Perform = Callable[[dict, Path, Monitor], dict]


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


def work_once(storage: Storage, root: Path, perform: Perform = job.perform) -> bool:
    """Handle one run, done by `perform`. Returns whether there was anything to do."""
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
                report, reason = _execute(storage, run, folder, monitor, perform)
        except LostLease:
            raise
        except Exception:
            log.exception("Run %s failed", run["id"])
            report, reason = storage.get_run(run["id"])["report"], "runner_error"
        _publish(storage, run, folder, report, reason)
    except LostLease:
        log.warning("Run %s was taken over by another worker", run["id"])
    return True


def _execute(
    storage: Storage, run: dict, folder: Path, monitor: Monitor, perform: Perform
) -> tuple[dict, str]:
    parent = storage.get_run(run["parent_id"]) if run["parent_id"] else None
    report = perform(job.describe(run, parent), folder, monitor)
    if repository := storage.get_run(run["id"])["repository"]:  # Read again, as GitHub may be disconnected by now
        report["code"] = locate(repository, report)
    if parent:
        report["comparison"] = compare(parent["report"], report)
    interrupted = report["interrupted"] or ""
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
    parser = argparse.ArgumentParser(description="Run queued tests")
    parser.add_argument("--no-container", action="store_true",
                        help="open the demo stores in a browser on this computer instead of an isolated container")
    on_host = parser.parse_args().no_container
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    if on_host:
        log.warning("Running without isolation. Only the built-in demo stores can be tested this way")
    else:
        try:
            container.ensure_image()
        except container.ContainerError as error:
            raise SystemExit(f"{error}\nTo test the demo stores without Docker, use --no-container") from None
    root, next_purge = artifact_root(), 0.0
    with Storage(database_url(), max_size=3) as storage:
        log.info("Waiting for runs")
        try:
            while True:
                if time.monotonic() > next_purge:
                    purge(storage, root)
                    next_purge = time.monotonic() + 3600
                if not work_once(storage, root, job.perform if on_host else container.perform):
                    time.sleep(0.5)
        except KeyboardInterrupt:
            log.info("Stopped")


if __name__ == "__main__":
    main()
