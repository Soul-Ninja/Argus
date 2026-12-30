"""Whole runs against the demo store and its seeded faults."""

import json

import pytest
from argus_worker import demo
from argus_worker.cases import DEMO_STORE
from argus_worker.policy import Press
from argus_worker.planner import Target
from argus_worker.records import Outcome
from argus_worker.run import Limits, explore
from argus_worker.scoring import Verdict
from demo_store import DemoStore

NO_CASES = Target(viewports=("desktop",))


def failed(run):
    return {r.case.key for r in run.results if r.outcome is Outcome.FAIL}


def test_repaired_store(tmp_path):
    with DemoStore() as store:
        run = explore(store.url, store.reset, DEMO_STORE, tmp_path)
    assert {r.outcome for r in run.results} == {Outcome.PASS}, [r.reason for r in run.results]
    assert run.findings == [] and run.interrupted is None
    assert run.score.verdict is Verdict.PASSED and run.score.overall == 100
    assert run.score.incomplete_reasons == ()

    pages = run.inventory.pages
    assert set(run.inventory.in_scope) == {"/", "/cart", "/catalog", "/catalog?sort=price", "/shipping", "/about"}
    assert (pages["/about"].source, pages["/about"].found_on) == ("menu", "/")
    assert pages["/shop"].status == "redirected"
    assert {"/catalog/?…", "/catalog#top"} <= set(pages["/catalog"].aliases)
    assert run.inventory.skipped == {"https://example.com/": "Outside the approved origin"}


@pytest.mark.parametrize("fault, keys, text", [
    ("checkout", {"checkout.confirm.desktop", "checkout.confirm.mobile"}, "POST /api/checkout 500"),
    ("catalog", {"scroll:/catalog:desktop", "scroll:/catalog:mobile"}, "over the 300 ms budget"),
    ("overflow", {"fits:/:mobile"}, "Free shipping on every demo order"),
    ("shipping", {"loads:/shipping:desktop", "loads:/shipping:mobile"}, "HTTP 404"),
    ("names", {"names:/:desktop", "names:/:mobile"}, "Without a name: button"),
    ("keyboard", {"keyboard:/:desktop"}, 'Not reachable with Tab: span "Size guide"'),
    ("focus", {"focus:/:desktop"}, 'No visible focus on: a "Browse the full catalog"'),
])
def test_each_fault_is_one_finding(tmp_path, fault, keys, text):
    with DemoStore(fault=fault) as store:
        run = explore(store.url, store.reset, DEMO_STORE, tmp_path)
    assert failed(run) == keys
    [finding] = run.findings
    assert set(finding.case_keys) == keys and text in finding.symptom
    assert run.inventory.pages["/shipping"].status == ("unreachable" if fault == "shipping" else "loaded")


def test_page_limit_leaves_a_partial_run(tmp_path):
    out = tmp_path / "out"
    assert demo.main(["--page-targets", "4", "--out", str(out)]) == 2
    [path] = out.glob("*/report.json")
    text = path.read_text(encoding="utf-8")
    report = json.loads(text)
    assert report["interrupted"] == "The page limit was reached"
    assert report["score"]["verdict"] == "Incomplete" and report["score"]["provisional"]
    assert report["score"]["page_coverage"]["count"] == 2 < report["score"]["page_coverage"]["total"]
    assert "shopper@example.test" not in text


def test_time_limit_blocks_remaining_work(tmp_path):
    with DemoStore() as store:
        run = explore(store.url, store.reset, DEMO_STORE, tmp_path, limits=Limits(seconds=0))
    assert run.score.verdict is Verdict.INCOMPLETE and run.score.overall is None
    assert {r.outcome for r in run.results} == {Outcome.BLOCKED}


def test_discovery_does_not_write(tmp_path):
    with DemoStore() as store:
        explore(store.url, store.reset, NO_CASES, tmp_path)
        assert {method for method, _ in store.requests} == {"GET"}


@pytest.mark.parametrize("pick, note", [
    (lambda seen: next(c for c in seen.controls if c.name.startswith("Add ")), "not a closed menu"),
    (lambda seen: None, "Stale or unknown"),
])
def test_unsafe_planner_is_refused(tmp_path, pick, note):
    class Rogue:
        def propose(self, seen, pressed):
            control = seen.page == "/" and pick(seen)
            return Press(control.id if control else "99.0")

    with DemoStore() as store:
        run = explore(store.url, store.reset, NO_CASES, tmp_path, planner=Rogue())
        assert {method for method, _ in store.requests} == {"GET"}
    assert any(note in n for n in run.inventory.notes)
