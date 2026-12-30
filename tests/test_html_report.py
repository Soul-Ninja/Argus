"""The HTML report must show page text without obeying it."""

import base64
from datetime import UTC, datetime

from argus_worker.html_report import render

HOSTILE = '<script>alert(1)</script><img src=x onerror="alert(1)">'
RATIO = {"count": 0, "total": 1, "percent": 0.0}


def report(**extra):
    case = {
        "case": {"key": "k", "page": f"/{HOSTILE}", "viewport": "desktop", "expected": {"check": f'heading "{HOSTILE}"'}},
        "outcome": "fail",
        "reason": HOSTILE,
        "attempts": [{"actions": [{"summary": f"Click {HOSTILE}"}], "screenshot": "shot.png"}],
    }
    return {
        "score": {"verdict": "Release blocked", "overall": None, "provisional": True, "incomplete_reasons": [HOSTILE],
                  "pass_rate": RATIO, "page_coverage": RATIO, "case_coverage": RATIO},
        "findings": [{"symptom": HOSTILE, "severity": "critical", "severity_reason": HOSTILE, "case_keys": ["k"]}],
        "inventory": {"pages": [{"url": f"/{HOSTILE}", "status": "not_visited", "reason": HOSTILE}],
                      "skipped": {f"https://example.com/{HOSTILE}": HOSTILE}, "templates": [HOSTILE]},
        "cases": [case],
    } | extra


RUN = {"id": "r1", "demo": "checkout", "created_at": datetime(2026, 12, 30, tzinfo=UTC), "parent_id": None}


def test_page_text_is_escaped_and_screenshots_are_embedded(tmp_path):
    (tmp_path / "shot.png").write_bytes(b"png")
    text = render(RUN, report(), "limit_reached", tmp_path)
    assert "<script" not in text and "<img src=x" not in text and "&lt;script&gt;" in text
    assert text.count("<img ") == 1 and base64.b64encode(b"png").decode() in text
    assert "default-src 'none'" in text.replace("&#x27;", "'")
    assert "Not scored (provisional)" in text


def test_empty_results_and_a_missing_screenshot(tmp_path):
    assert "<img" not in render(RUN, report(), "finished", tmp_path)
    empty = report(findings=[], cases=[], inventory={"pages": [], "skipped": {}, "templates": []})
    assert "Confirmed problems: 0" in render(RUN, empty, "worker_lost", tmp_path)
