"""One identical case against the broken and repaired store, in a real browser."""

import urllib.request
from dataclasses import replace

import pytest
from argus_worker import runner
from argus_worker.cases import CHECKOUT
from argus_worker.records import AttemptResult, Click, Goto, Outcome, group_findings
from demo_store import DemoStore


def run(store, tmp_path, case=CHECKOUT, reset=None):
    with runner.Runner(store.url, reset or store.reset, tmp_path) as active:
        return active.run_case(case)


def test_repaired_store_passes(tmp_path):
    with DemoStore() as store:
        store.cart.append("lamp")  # Left over from an earlier run
        result = run(store, tmp_path)
    assert result.outcome is Outcome.PASS, result.reason
    [attempt] = result.attempts
    assert "Order confirmed" in attempt.reason
    assert [r.status for r in attempt.requests if r.path == "/api/checkout"] == [200]
    assert not attempt.page_errors and not attempt.alerts
    assert group_findings([result]) == []


def test_repaired_store_empties_the_cart(tmp_path):
    case = replace(CHECKOUT, expected=replace(CHECKOUT.expected, role="link", name="Cart (0)"))
    with DemoStore() as store:
        result = run(store, tmp_path, case)
    assert result.outcome is Outcome.PASS, result.reason


def test_broken_store_fails_for_the_intended_reason(tmp_path):
    with DemoStore(fault="checkout") as store:
        result = run(store, tmp_path)
        assert store.cart == ["notebook"]  # Each attempt started clean; the failure kept the cart
    assert result.outcome is Outcome.FAIL, result.reason
    assert len(result.attempts) == 2
    for attempt in result.attempts:
        assert attempt.result is AttemptResult.CONTRADICTED
        assert all(action.ok for action in attempt.actions) and len(attempt.actions) == 4
        assert [(r.path, r.status) for r in attempt.requests if (r.status or 599) >= 400] == [("/api/checkout", 500)]
        assert attempt.alerts == ["We could not place your order. Please try again."]
        assert attempt.page_errors == ["Checkout failed with status 500"]
        assert (tmp_path / attempt.screenshot).stat().st_size > 0
    [finding] = group_findings([result])
    assert "POST /api/checkout 500" in finding.symptom


@pytest.mark.parametrize("target", ["browser", "page"])
@pytest.mark.parametrize("when", ["before checkout", "after checkout"])
def test_crash_is_an_error_not_a_failure(tmp_path, monkeypatch, target, when):
    perform = runner._perform

    def crash(page):
        try:
            if target == "browser":
                page.context.browser.new_browser_cdp_session().send("Browser.crash")
            else:
                page.goto("chrome://crash", timeout=2000)
        except runner.Error:
            pass  # The connection dies with its target

    def sabotage(page, action, base_url):
        checkout = action == Click("button", "Checkout")
        if checkout and when == "before checkout":
            crash(page)
        perform(page, action, base_url)
        if checkout and when == "after checkout":
            crash(page)

    monkeypatch.setattr(runner, "_perform", sabotage)
    with DemoStore(fault="checkout") as store:
        result = run(store, tmp_path)
    assert result.outcome is Outcome.ERROR, result.reason
    assert group_findings([result]) == []


def test_frozen_page_cannot_hang_the_runner(tmp_path, monkeypatch):
    perform = runner._perform

    def freeze(page, action, base_url):
        perform(page, action, base_url)
        if action == Click("button", "Checkout"):
            page.evaluate("() => { setTimeout(() => { while (true) {} }, 0) }")

    monkeypatch.setattr(runner, "_perform", freeze)
    monkeypatch.setattr(runner, "ACTION_TIMEOUT_MS", 2000)
    with DemoStore(fault="checkout") as store:
        result = run(store, tmp_path)
    assert result.outcome is Outcome.FAIL, result.reason
    assert all(attempt.screenshot is None for attempt in result.attempts)


def test_missing_control_is_inconclusive(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "ACTION_TIMEOUT_MS", 500)
    case = replace(CHECKOUT, steps=(Goto("/"), Click("button", "Buy now")))
    with DemoStore() as store:
        result = run(store, tmp_path, case)
    assert result.outcome is Outcome.INCONCLUSIVE
    assert result.attempts[0].result is AttemptResult.INTERACTION_FAILED
    assert [a.ok for a in result.attempts[0].actions] == [True, False]


def test_unreachable_store_is_blocked(tmp_path):
    with DemoStore() as store:
        pass
    result = run(store, tmp_path)
    assert result.outcome is Outcome.BLOCKED and "unreachable" in result.reason


def test_failure_that_does_not_repeat_is_inconclusive(tmp_path):
    with DemoStore(fault="checkout") as store:
        resets = []

        def reset():
            store.reset()
            resets.append(1)
            store.fault = "checkout" if len(resets) == 1 else None

        result = run(store, tmp_path, reset=reset)
    assert result.outcome is Outcome.INCONCLUSIVE and len(result.attempts) == 2


def test_external_targets_are_refused(tmp_path):
    with pytest.raises(ValueError, match="loopback"):
        runner.Runner("https://example.com", lambda: None, tmp_path)


def test_store_reset_endpoint():
    with DemoStore() as store:
        store.cart.append("mug")
        urllib.request.urlopen(urllib.request.Request(f"{store.url}/__fixture/reset", method="POST"))
        assert store.cart == []


def test_sanitizer_removes_personal_data():
    text = runner._sanitize("shopper@example.test other@site.org http://x.test/a?token=abc", CHECKOUT)
    assert text == "[redacted] [redacted] http://x.test/a?[redacted]"


def test_runner_recovers_after_a_crash(tmp_path, monkeypatch):
    perform = runner._perform

    def crash_once(page, action, base_url):
        monkeypatch.setattr(runner, "_perform", perform)
        page.context.browser.close()
        return perform(page, action, base_url)

    monkeypatch.setattr(runner, "_perform", crash_once)
    with DemoStore() as store, runner.Runner(store.url, store.reset, tmp_path) as active:
        outcomes = [active.run_case(CHECKOUT).outcome for _ in range(2)]
    assert outcomes == [Outcome.ERROR, Outcome.PASS]


def test_unapproved_writes_never_reach_the_store(tmp_path):
    with DemoStore() as store:
        result = run(store, tmp_path, replace(CHECKOUT, writes=False))
        assert not [r for r in store.requests if r[0] == "POST"]
    assert result.outcome is Outcome.BLOCKED and "writes are not approved" in result.reason


def test_redirect_off_the_site_is_blocked(tmp_path):
    with DemoStore() as store:
        result = run(store, tmp_path, replace(CHECKOUT, steps=(Goto("/leave"),)))
    assert result.outcome is Outcome.BLOCKED and "external.test" in result.reason
