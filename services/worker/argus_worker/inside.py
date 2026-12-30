"""Runs in the container. It reads one job from stdin and writes progress and evidence to stdout.

The container shares no files with the host, so everything goes through this pipe, one JSON object
per line. When stdin closes the worker is gone, and the container ends with it.
"""

import base64
import json
import os
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path

from .job import perform
from .monitor import Monitor


class PipeMonitor(Monitor):
    def __init__(self, folder: Path, write: Callable[[dict], None]):
        self._folder, self._write = folder, write
        self._sent: set[str] = set()
        self.reason: str | None = None

    def phase(self, status: str, payload: dict) -> None:
        self._write({"type": "phase", "status": status, "payload": payload})

    def emit(self, kind: str, payload: dict) -> None:
        self.send_files()  # Evidence has to arrive before the event that mentions it
        self._write({"type": "emit", "kind": kind, "payload": payload})

    def checkpoint(self, report: Callable[[], dict]) -> None:
        self._write({"type": "checkpoint", "report": report()})

    def stop_reason(self) -> str | None:
        return self.reason

    def send_files(self) -> None:
        for path in sorted(p for p in self._folder.rglob("*") if p.is_file()):
            name = path.relative_to(self._folder).as_posix()
            if name not in self._sent:
                self._sent.add(name)
                content = base64.b64encode(path.read_bytes()).decode()
                self._write({"type": "file", "name": name, "content": content})


def main() -> None:
    # Keep the real stdout for messages, so a stray print cannot corrupt them.
    pipe = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)

    def write(message: dict) -> None:
        pipe.write(json.dumps(message) + "\n")
        pipe.flush()

    job = json.loads(sys.stdin.readline())
    with tempfile.TemporaryDirectory() as folder:
        monitor = PipeMonitor(Path(folder), write)

        def listen() -> None:
            for line in sys.stdin:
                monitor.reason = json.loads(line)["stop"]
            os._exit(1)

        threading.Thread(target=listen, daemon=True).start()
        report = perform(job, Path(folder), monitor)
        monitor.send_files()
        write({"type": "done", "report": report})
        # The host removes the container once it has read this.
        threading.Event().wait()


if __name__ == "__main__":
    main()
