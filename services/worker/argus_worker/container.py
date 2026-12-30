"""Run one job in a disposable container, and treat everything it says as untrusted.

The browser opens pages that other people wrote. If one of them takes over the browser and then the
whole container, it still finds no credentials, no host files and no network beyond what is set here.
"""

import base64
import hashlib
import json
import logging
import os
import queue
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from .gate import LISTEN_PORT
from .monitor import Monitor
from .records import Outcome
from .scoring import Verdict
from .specs import ROOT

IMAGE = "argus-runner"
DOCKERFILE = ROOT / "services/worker/container/Dockerfile"
SECCOMP = ROOT / "services/worker/container/seccomp.json"
INPUTS = ("package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", "pyproject.toml", "uv.lock", ".dockerignore",
          "services/worker/container/Dockerfile", "services/worker/argus_worker/**/*",
          "services/worker/spec_runner/*", "fixtures/demo_store/*")
SECONDS = 1500  # The run's own limit is shorter. This one is for a container that ignores it
MAX_LINE = 32 * 1024 * 1024
MAX_FILES = 1000
MAX_EVIDENCE = 200 * 1024 * 1024
FILE = re.compile(r"[a-z0-9][a-z0-9.-]{0,150}\.png|specs/[a-z0-9][a-z0-9.-]{0,150}\.spec\.ts")
STATUSES = {"testing", "reporting"}
KINDS = {"page.visited", "case.finished"}
LIMITS = [
    "--read-only", "--tmpfs=/tmp:rw,nosuid,nodev,size=512m,mode=1777",
    "--tmpfs=/app/.spec-check:rw,nosuid,nodev,noexec,size=64m,mode=1777", "--shm-size=512m",
    "--user=10001:10001", "--cap-drop=ALL", "--security-opt=no-new-privileges",
    "--memory=2g", "--memory-swap=2g", "--cpus=2", "--pids-limit=512",
]
log = logging.getLogger("argus.container")


class ContainerError(Exception):
    """The container stopped, misbehaved or could not start. It says nothing about the site."""


def docker() -> str:
    places = [Path(os.environ.get("PROGRAMFILES", "/nonexistent"), "Docker/Docker/resources/bin/docker.exe"),
              Path(os.environ.get("LOCALAPPDATA", "/nonexistent"), "Programs/DockerDesktop/resources/bin/docker.exe")]
    found = shutil.which("docker") or next((str(p) for p in places if p.exists()), None)
    if not found:
        raise ContainerError("Docker was not found. Install Docker Desktop and start it")
    return found


def _environment() -> dict[str, str]:
    # Docker looks for its own helpers on the PATH, which a fresh installation may not be on yet.
    return os.environ | {"PATH": os.pathsep.join([str(Path(docker()).parent), os.environ.get("PATH", "")])}


def _docker(*command: str, timeout: float = 60) -> str:
    try:
        done = subprocess.run([docker(), *command], stdin=subprocess.DEVNULL, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=timeout, env=_environment())
    except subprocess.TimeoutExpired:
        raise ContainerError(f"Docker did not answer in time ({command[0]})") from None
    if done.returncode:
        raise ContainerError(f"Docker could not {command[0]}: {done.stderr.strip()[-2000:]!r}")
    return done.stdout.strip()


def _fingerprint() -> str:
    digest = hashlib.sha256()
    for path in sorted({p for pattern in INPUTS for p in ROOT.glob(pattern)}):
        if path.is_file() and "__pycache__" not in path.parts:
            digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def ensure_image() -> None:
    """Build the image if the code it contains has changed, so a run never uses an old copy."""
    _docker("version", "--format", "{{.Server.Version}}")  # A clearer error when Docker is not running
    wanted = _fingerprint()
    try:
        old, label = _docker("image", "inspect", IMAGE, "--format", '{{.Id}} {{index .Config.Labels "argus"}}').split(" ")
    except (ContainerError, ValueError):
        old = label = None
    if label == wanted:
        return
    log.info("Building the runner image. The first time takes a few minutes")
    _docker("build", "--quiet", "--file", str(DOCKERFILE), "--tag", IMAGE, "--label", f"argus={wanted}", str(ROOT),
            timeout=1800)
    if old:
        try:
            _docker("image", "rm", old)
        except ContainerError:
            pass  # Another run is still using it


def _start(name: str, network: str, *command: str) -> subprocess.Popen:
    return subprocess.Popen(
        [docker(), "run", "--rm", "--interactive", "--init", "--pull=never", "--log-driver=none", f"--name={name}",
         "--label=argus=run", f"--network={network}", *LIMITS, f"--security-opt=seccomp={SECCOMP}", IMAGE,
         "python", "-m", *command],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=_environment(),
    )


def _remove(name: str, process: subprocess.Popen) -> None:
    try:
        _docker("rm", "--force", name)
    except ContainerError as error:
        log.warning("Could not remove a container. %s", error)
    process.kill()
    process.wait()
    for pipe in (process.stdin, process.stdout, process.stderr):
        try:
            pipe.close()
        except OSError:
            pass


@contextmanager
def _way_out(job: dict) -> Iterator[tuple[str, dict]]:
    """The network for a job. A demo gets none. A website gets one that leads only to its gate."""
    if "origin" not in job:
        yield "none", job
        return
    hosts = [job["origin"].removeprefix("https://"), *job["asset_hosts"]]
    network = f"argus-{uuid4().hex}"
    _docker("network", "create", "--internal", "--label=argus=run",
            "--opt=com.docker.network.bridge.gateway_mode_ipv4=isolated", network)
    try:
        gate = _start(f"{network}-gate", "bridge", "argus_worker.gate", *hosts)
        try:
            if gate.stdout.readline().strip() != b"ready":
                raise ContainerError(f"The network gate did not start: {gate.stderr.read(2000)!r}")
            _docker("network", "connect", "--alias=gate", network, f"{network}-gate")
            yield network, job | {"proxy": f"http://gate:{LISTEN_PORT}"}
        finally:
            _remove(f"{network}-gate", gate)
    finally:
        try:
            _docker("network", "rm", network)
        except ContainerError as error:
            log.warning("Could not remove a network. %s", error)


def perform(job: dict, folder: Path, monitor: Monitor) -> dict:
    """The same contract as job.perform, with the work done in a container."""
    with _way_out(job) as (network, job):
        name = f"argus-run-{uuid4().hex}"
        process = _start(name, network, "argus_worker.inside")
        try:
            return _follow(process, job, folder, monitor)
        finally:
            _remove(name, process)


def _follow(process: subprocess.Popen, job: dict, folder: Path, monitor: Monitor) -> dict:
    lines: queue.Queue[bytes] = queue.Queue(maxsize=16)
    errors = bytearray()
    over = threading.Event()

    def read() -> None:
        while not over.is_set():
            try:
                line = process.stdout.readline(MAX_LINE)
            except (OSError, ValueError):
                line = b""
            while not over.is_set():
                try:
                    lines.put(line, timeout=0.5)
                    break
                except queue.Full:
                    continue
            if not line:
                return

    def drain() -> None:
        try:
            while data := process.stderr.read1(4096):
                errors[:] = (errors + data)[-2000:]
        except (OSError, ValueError):
            pass

    def tell(message: dict) -> None:
        try:
            process.stdin.write(json.dumps(message).encode() + b"\n")
            process.stdin.flush()
        except OSError:
            pass  # It has ended, and reading says so next

    readers = [threading.Thread(target=t, daemon=True) for t in (read, drain)]
    for reader in readers:
        reader.start()
    inbox, told, deadline = _Inbox(folder, monitor), False, time.monotonic() + SECONDS
    tell(job)
    try:
        while True:
            if (reason := monitor.stop_reason()) and not told:
                tell({"stop": reason})
                told = True
            if time.monotonic() > deadline:
                raise ContainerError("The container did not finish in time")
            try:
                line = lines.get(timeout=0.5)
            except queue.Empty:
                continue
            if not line:
                readers[1].join(5)
                raise ContainerError(f"The container ended early: {bytes(errors)!r}")
            if (report := inbox.accept(line)) is not None:
                return report
    finally:
        over.set()


class _Inbox:
    """Checks each message before it reaches storage or the disk."""

    def __init__(self, folder: Path, monitor: Monitor):
        self._folder, self._monitor = folder, monitor
        self._files: set[str] = set()
        self._size = 0

    def accept(self, line: bytes) -> dict | None:
        try:
            return self._accept(json.loads(line))
        except (ValueError, KeyError, TypeError, AttributeError, RecursionError) as error:
            raise ContainerError(f"The container sent something unexpected ({type(error).__name__})") from None

    def _accept(self, message: dict) -> dict | None:
        match message["type"]:
            case "phase" if message["status"] in STATUSES:
                self._monitor.phase(message["status"], dict(message["payload"]))
            case "emit" if message["kind"] in KINDS:
                payload = dict(message["payload"])
                self._known(payload.get("evidence", []))
                self._monitor.emit(message["kind"], payload)
            case "checkpoint":
                report = self._report(message["report"])
                self._monitor.checkpoint(lambda: report)
            case "file":
                self._save(message["name"], base64.b64decode(message["content"], validate=True))
            case "done":
                return self._report(message["report"])
            case _:
                raise ValueError
        return None

    def _known(self, names: list[str]) -> None:
        if not self._files.issuperset(names):
            raise ValueError

    def _save(self, name: str, content: bytes) -> None:
        self._size += len(content)
        if (not FILE.fullmatch(name) or name in self._files or len(self._files) >= MAX_FILES
                or self._size > MAX_EVIDENCE or (name.endswith(".png") and not content.startswith(b"\x89PNG\r\n"))):
            raise ValueError
        path = self._folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        self._files.add(name)

    def _report(self, report: dict) -> dict:
        """Names in a report are later opened as files, so each must be one that arrived."""
        score = report["score"]
        Verdict(score["verdict"])
        if not isinstance(report["interrupted"], str | None) or not isinstance(score["overall"], int | float | None):
            raise TypeError
        for key in ("page_coverage", "case_coverage", "pass_rate"):
            score[key]["count"], score[key]["total"], score[key]["percent"]
        for finding in report["findings"]:
            finding["symptom"], finding["severity"], finding["severity_reason"], list(finding["case_keys"])
        for page in report["inventory"]["pages"]:
            page["url"], page["status"]
        for case in report["cases"]:
            case["case"]["key"], Outcome(case["outcome"])
            self._known([a["screenshot"] for a in case["attempts"] if a["screenshot"] is not None])
        self._known([f"specs/{s['file']}" for s in report.get("specs", []) if s["file"] is not None])
        return report
