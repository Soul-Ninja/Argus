"""Checks for any page, on designs unlike the benchmark's. Most of these must not be reported."""

import threading
import time
from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from argus_worker.planner import Target, plan_cases
from argus_worker.records import AttemptResult, Outcome
from argus_worker.runner import Runner

CASES = {c.key: c for c in plan_cases(Target(), ["/"], [], {"/": ["desktop"]})}
TEXT = "Our small team answers every letter that arrives at the studio. " * 12
GOOD_PICTURE = "/ok.svg"


@contextmanager
def serve(body, delay=0.0):
    hits = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            hits.append(self.path)
            found = self.path in ("/", GOOD_PICTURE)
            if self.path == "/":
                time.sleep(delay)
            self.send_response(200 if found else 404)
            self.send_header("Content-Type", "image/svg+xml" if self.path == GOOD_PICTURE else "text/html")
            self.end_headers()
            picture = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 9 9"><rect width="9" height="9"/></svg>'
            page = f"<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width'>{body}"
            self.wfile.write((page if self.path == "/" else picture if found else "").encode())

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        yield f"http://127.0.0.1:{server.server_port}", hits
        server.shutdown()


@pytest.fixture(scope="module")
def runner(tmp_path_factory):
    with Runner("http://127.0.0.1", lambda: None, tmp_path_factory.mktemp("shots")) as runner:
        yield runner


def attempt(runner, aspect, body, **options):
    with serve(body, **options) as (runner.base_url, _hits):
        found = runner._attempt(2, CASES[f"{aspect}:/:desktop"])  # A second attempt never shares a page
    return found


@pytest.mark.parametrize("aspect, body, words", [
    ("images", '<img src="/gone.jpg" alt="Team photo">', 'Did not load: img "Team photo"'),
    ("images", f'<img src="{GOOD_PICTURE}" alt="" width=50 height=50><img src="/gone.jpg" id="map" width=50 height=50>', "img"),
    ("covered", '<div style="position:relative"><a href="/x">Read more</a><div style="position:absolute;inset:-5px"></div></div>', '"Read more"'),
    ("covered", '<input id="city" style="width:200px"><div style="position:fixed;inset:0"></div>', '"#city"'),
    ("covered", '<div style="height:3000px"></div><button>Last</button><footer style="position:fixed;bottom:0;height:80px;width:100%">Bar</footer>', '"Last"'),
    ("clipped", f'<section style="height:90px;overflow:hidden"><h2>Hours</h2><p>{TEXT}</p></section>', "Text is cut off in: section"),
    ("clipped", f'<div style="max-height:4em;overflow:clip"><ul><li>{TEXT * 4}</li></ul></div>', "div"),
    ("shift", f"""<div id=a></div><p>{TEXT * 6}</p><script>setTimeout(() => a.style.height = "300px", 400)</script>""", "over the limit"),
    ("interaction", """<button aria-expanded=false onclick="const t = performance.now(); while (performance.now() - t < 800) {}
        this.setAttribute('aria-expanded', true)">Filters</button>""", 'Froze for over 500 ms when opened: "Filters"'),
])
def test_faults_are_found(runner, aspect, body, words):
    found = attempt(runner, aspect, body)
    assert found.result is AttemptResult.CONTRADICTED and words in found.reason, found.reason


@pytest.mark.parametrize("aspect, body", [
    ("images", f'<img src="{GOOD_PICTURE}" alt="No fixed size"><img alt="No source"><img src="/gone.jpg" style="display:none">'),
    ("images", f'<div style="height:6000px"></div><img src="/gone.jpg" loading="lazy" alt="Far below" width=9 height=9>{GOOD_PICTURE}'),
    ("covered", '<label>Name <input></label><label for=c>Agree</label><input id=c type=checkbox><button><b><i>Deep</i></b></button>'),
    ("covered", '<div style="height:3000px"></div><button>Low</button><footer style="position:fixed;bottom:0;height:80px;width:100%">Cookies <button>Accept</button></footer>'),
    ("covered", '<div style="height:3000px"></div><button>Low</button><div style="height:300px"></div><footer style="position:fixed;bottom:0;height:80px;width:100%">Bar</footer>'),
    ("covered", '<header style="position:sticky;top:0;height:90px;background:#fff">Top</header><a href="/x">Under a sticky bar</a><div style="height:3000px"></div>'),
    ("covered", '<button>Behind</button><div style="position:fixed;inset:0"></div><dialog open aria-modal=true style="z-index:9"><button>Accept</button></dialog>'),
    ("covered", '<a href="/x" style="position:absolute;left:-9999px">Skip to content</a>'),
    ("covered", '<div style="position:relative"><a href="/p">Card</a><a href="/p" style="position:absolute;inset:0" aria-label="Card"></a></div>'),
    ("covered", '<button>Go</button><div style="position:absolute;inset:0;pointer-events:none"></div>'),
    ("clipped", f'<div style="height:90px;overflow:auto">{TEXT}</div><p>{TEXT}</p>'),
    ("clipped", f'<p style="display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:2;overflow:hidden">{TEXT}</p>'),
    ("clipped", f'<div><div style="height:60px;overflow:hidden">{TEXT}</div><button aria-expanded=false>Read more</button></div>'),
    ("clipped", '<div style="position:absolute;width:1px;height:1px;overflow:hidden">Only for screen readers</div>'),
    ("clipped", f'<div style="width:300px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis">{TEXT}</div>'),
    ("clipped", '<div style="height:40px;overflow:hidden"><p style="margin:0">Fits</p><div style="height:90px"></div></div>'),
    ("shift", f'<div style="height:300px"></div><p>{TEXT}</p><script>setTimeout(() => document.body.append("Late, below"), 400)</script>'),
    ("speed", "Quick"),
    ("interaction", """<button aria-expanded=false onclick="this.setAttribute('aria-expanded', true)">Menu</button>
        <button onclick="document.title = 'pressed'; while (true) {}">Delete</button>"""),
])
def test_good_pages_are_left_alone(runner, aspect, body):
    found = attempt(runner, aspect, body)
    assert found.result is AttemptResult.SATISFIED, found.reason


def test_a_slow_server_needs_a_median(runner):
    found = attempt(runner, "speed", "Slow", delay=2.2)
    assert found.result is AttemptResult.CONTRADICTED and "took 2." in found.reason and len(found.measurements) == 3


def test_checks_that_only_look_share_one_visit(runner):
    looking = [c for c in CASES.values() if c.viewport == "desktop" and c.key.split(":")[0] not in
               ("keyboard", "focus", "interaction")]
    with serve('<img src="/gone.jpg" alt="Lost"><p>Hello') as (runner.base_url, hits):
        results = {c.key: runner.run_case(c) for c in looking}
        assert len(looking) == 8
        # One shared visit, two for the failure's own replay and the page after it.
        assert hits.count("/") == 3
    assert [k for k, r in results.items() if r.outcome is not Outcome.PASS] == ["images:/:desktop"]
    for result in results.values():
        assert result.attempts[0].actions and result.attempts[0].screenshot
        assert ("/gone.jpg", 404) in [(r.path, r.status) for r in result.attempts[0].requests]


def test_a_shared_page_is_never_used_for_another_case(runner):
    with serve("<p>Hello") as (runner.base_url, hits):
        look = CASES["loads:/:desktop"]
        for case in (look, replace(look, key="other", viewport="mobile"), replace(look, page="/x", steps=look.steps), look):
            runner.run_case(case)
        assert hits.count("/") == 4
        runner.run_case(look)
        assert hits.count("/") == 4
        runner._browser.close()  # A crash between checks must not reach the next one
        assert runner.run_case(look).outcome is Outcome.PASS
