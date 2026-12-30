"""The accessibility checks on small pages, each with something that must not be reported."""

import time

import pytest
from argus_worker import accessibility
from argus_worker.planner import Target, plan_cases
from argus_worker.records import Attempt, AttemptResult, CaseResult, Category, Outcome, group_findings
from argus_worker.runner import _judge_accessibility, read
from playwright.sync_api import sync_playwright

CASES = {c.key: c for c in plan_cases(Target(), ["/", "/about"], ["/gone"])}
KEPT_RING = "<style>a:focus { outline: none; box-shadow: 0 0 0 3px red; transition: box-shadow 2s }</style>"


@pytest.fixture(scope="module")
def page():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser.new_page()
        browser.close()


def judge(page, aspect, body):
    page.goto("about:blank")
    page.set_content(f"<!doctype html><body>{body}")
    return _judge_accessibility(page, CASES[f"{aspect}:/:desktop"], aspect)


@pytest.mark.parametrize("aspect, body, named", [
    ("names", '<button class="icon close"><svg width="9" height="9"></svg></button>', 'button ".icon"'),
    ("names", '<a href="/cart?token=1"><img src="x" alt=""></a>', 'a "/cart"'),
    ("names", '<input name="email">', 'input "email"'),
    ("names", '<img src="x" id="hero" width="9" height="9">', 'img "#hero"'),
    ("keyboard", '<button>One</button><div role="button">Two</div>', 'div "Two"'),
    ("keyboard", '<button tabindex="-1">Off</button>', 'button "Off"'),
    ("keyboard", """<button onkeydown="event.preventDefault()">Trap</button><button>After</button>""", 'button "After"'),
    ("focus", '<a href="/x" style="outline: none">Link</a>', 'a "Link"'),
])
def test_faults_are_found(page, aspect, body, named):
    result, reason = judge(page, aspect, body)
    assert result is AttemptResult.CONTRADICTED and reason.endswith(f": {named}"), reason


@pytest.mark.parametrize("aspect, body", [
    ("names", '<button aria-label="Close"><svg width="9" height="9"></svg></button><label>Email<input></label>'),
    ("names", '<img src="x" alt="" width="9"><svg width="9" height="9"></svg><button hidden></button><input type="hidden">'),
    ("names", ""),
    ("keyboard", '<button disabled>Off</button><button style="display: none">No</button><p>Text</p>'),
    ("keyboard", '<a href="/p"><b>Card</b></a><a href="/p" tabindex="-1">Same card</a>'),
    ("keyboard", '<div role="tablist"><button role="tab">A</button><button role="tab" tabindex="-1">B</button></div>'),
    ("keyboard", '<input type="radio" name="r"><input type="radio" name="r"><button>Last</button>'),
    ("keyboard", '<button>Behind</button><dialog open aria-modal="true"><button>Accept</button></dialog>'),
    ("keyboard", '<iframe srcdoc="<button>In</button>"></iframe><button autofocus>Last</button><button>End</button>'),
    ("keyboard", '<button onfocus="this.nextSibling.remove()">Menu</button><button>Goes away</button>'),
    ("focus", '<a href="/x">Default ring</a><button>B</button><input>'),
    ("focus", KEPT_RING + '<a href="/x">Own ring</a>'),
    ("focus", '<style>input { outline: none } .f:focus-within { border: 2px solid red }</style><div class="f"><input></div>'),
    ("focus", ""),
])
def test_good_pages_are_left_alone(page, aspect, body):
    result, reason = judge(page, aspect, body)
    assert result is AttemptResult.SATISFIED, reason


def test_what_cannot_be_judged_is_not_a_failure(page, monkeypatch):
    monkeypatch.setattr(accessibility, "MAX_STOPS", 3)
    assert judge(page, "keyboard", "<button>x</button>" * 4)[0] is AttemptResult.METRIC_UNAVAILABLE


@pytest.mark.parametrize("aspect", ["names", "focus"])
def test_a_frozen_page_cannot_hang_the_checks(page, monkeypatch, aspect):
    monkeypatch.setattr("argus_worker.runner.read", lambda page, script: read(page, script, timeout=500))
    frozen = page.context.browser.new_page()
    frozen.set_content("<button>x</button>")
    frozen.evaluate("() => { setTimeout(() => { while (true) {} }, 0) }")
    time.sleep(0.2)
    assert _judge_accessibility(frozen, CASES[f"{aspect}:/:desktop"], aspect)[0] is AttemptResult.METRIC_UNAVAILABLE


def test_long_lists_are_shortened(page):
    _, reason = judge(page, "keyboard", '<i role="button">x</i>' * 8)
    assert reason.count('i "x"') == 5 and reason.endswith("and 3 more")


def test_a_shared_fault_is_one_finding():
    def failed(key, reason):
        return CaseResult(CASES[key], Outcome.FAIL, reason, [Attempt(1, AttemptResult.CONTRADICTED, reason)])

    same = [failed("names:/:desktop", "Without a name: a"), failed("names:/about:mobile", "Without a name: a")]
    assert len(group_findings(same)) == 1
    assert len(group_findings([*same, failed("names:/:mobile", "Without a name: b")])) == 2


def test_the_plan_covers_the_category():
    keys = [k for k, c in CASES.items() if c.category is Category.ACCESSIBILITY and c.page == "/"]
    assert keys == ["names:/:desktop", "keyboard:/:desktop", "focus:/:desktop", "names:/:mobile"]
    assert not any(k.startswith(("names:/gone", "keyboard:/gone")) for k in CASES)
