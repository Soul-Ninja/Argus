"""Generated specs run through the real Node test runner."""

import json
from dataclasses import replace

import pytest
from argus_worker import demo, specs
from argus_worker.cases import CHECKOUT, DEMO_STORE
from argus_worker.planner import plan_cases
from argus_worker.records import CaseResult, Click, Goto, Outcome
from argus_worker.specs import Build, render, write_specs
from demo_store import DemoStore

CASES = {c.key: c for c in plan_cases(DEMO_STORE, ["/", "/catalog"], ["/shipping"])}


def write(tmp_path, case, fault, *, repaired=True):
    with DemoStore(fault=fault) as broken, DemoStore() as fixed:
        [spec] = write_specs(
            [CaseResult(case, Outcome.FAIL, "", [])], tmp_path, Build(broken.url, broken.reset),
            Build(fixed.url, fixed.reset) if repaired else None)
    assert [p.name for p in tmp_path.iterdir()] == ([spec.file] if spec.file else [])
    return spec


@pytest.mark.parametrize("key, fault", [
    ("checkout.confirm.desktop", "checkout"), ("checkout.confirm.mobile", "checkout"),
    ("fits:/:mobile", "overflow"), ("loads:/shipping:desktop", "shipping"),
])
def test_specs_tell_broken_from_repaired(tmp_path, key, fault):
    spec = write(tmp_path, CASES[key], fault)
    assert spec.status == "validated", spec.reason


def test_spec_without_a_repaired_build_says_so(tmp_path):
    spec = write(tmp_path, CASES["loads:/shipping:desktop"], "shipping", repaired=False)
    assert spec.status == "unrepaired" and "No repaired build" in spec.reason


def test_spec_that_fails_for_another_reason_is_withheld(tmp_path, monkeypatch):
    monkeypatch.setattr(specs, "ACTION_TIMEOUT_MS", 500)
    case = replace(CHECKOUT, steps=(Goto("/"), Click("button", "Buy now")))
    spec = write(tmp_path, case, "checkout")
    assert spec.status == "withheld" and "before its assertion" in spec.reason


def test_spec_that_does_not_reproduce_is_withheld(tmp_path):
    spec = write(tmp_path, CHECKOUT, None)
    assert spec.status == "withheld" and "does not reproduce" in spec.reason


def test_spec_that_still_fails_when_repaired_is_withheld(tmp_path):
    case = replace(CHECKOUT, expected=replace(CHECKOUT.expected, name="Never shown", within_ms=300))
    spec = write(tmp_path, case, "checkout")
    assert spec.status == "withheld" and "repaired build" in spec.reason


def test_timing_checks_and_missing_runner_are_withheld(tmp_path, monkeypatch):
    assert "no reliable template" in write(tmp_path, CASES["scroll:/catalog:desktop"], "catalog").reason
    monkeypatch.setattr(specs, "CLI", tmp_path / "missing.js")
    assert "not installed" in write(tmp_path, CHECKOUT, "checkout").reason


def test_page_text_cannot_become_code():
    hostile = '"}); process.exit(0); //\n`${1}`\u2028'
    source, line = render(replace(CHECKOUT, key=hostile, preconditions=(hostile,), steps=(Click("button", hostile),)))
    plain, plain_line = render(replace(CHECKOUT, steps=(Click("button", "x"),)))
    assert line == plain_line and len(source.splitlines()) == len(plain.splitlines())
    assert json.dumps(hostile) in source and hostile not in source


def test_demo_saves_validated_specs(tmp_path):
    assert demo.main(["--fault", "checkout", "--page-targets", "4", "--out", str(tmp_path)]) == 1
    [path] = tmp_path.glob("*/report.json")
    saved = json.loads(path.read_text(encoding="utf-8"))["specs"]
    assert [s["status"] for s in saved] == ["validated"] * 2
    assert {s["file"] for s in saved} == {p.name for p in (path.parent / "specs").iterdir()}
