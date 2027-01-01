"""Copy the checks that run inside a page from the worker, so both products judge pages the same way.

Run `uv run python services/checker/make_probes.py` after changing one. A test fails when the copy is old.
"""

import json
from pathlib import Path

from argus_worker import accessibility, page_checks, runner

FILE = Path(__file__).with_name("probes.json")


def probes() -> str:
    found = {
        "overflow": runner.OVERFLOW, "images": page_checks.IMAGES, "covered": page_checks.COVERED,
        "clipped": page_checks.CLIPPED, "shift": page_checks.SHIFT, "answer": page_checks.ANSWER,
        "describe": accessibility.DESCRIBE, "prepare": accessibility.PREPARE, "stop": accessibility.STOP,
        "result": accessibility.RESULT, "watch": page_checks.WATCH, "slowest": page_checks.SLOWEST, "freeze_ms": page_checks.FREEZE_MS, "settle_ms": page_checks.SETTLE_MS, "shift_limit": page_checks.SHIFT_LIMIT,
        "answer_ms": page_checks.ANSWER_MS, "max_named": accessibility.MAX_NAMED,
    }
    return json.dumps(found, indent=1) + "\n"


if __name__ == "__main__":
    FILE.write_text(probes(), encoding="utf-8", newline="\n")
