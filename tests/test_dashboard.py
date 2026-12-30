"""The dashboard in a real browser, against the real API, queue and worker."""

import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from argus_api import github
from playwright.sync_api import expect, sync_playwright

import website
from fake_github import FakeGitHub

WEB = Path(__file__).parents[1] / "apps" / "web"
NEXT = ["node", str(WEB / "node_modules" / "next" / "dist" / "bin" / "next")]
ENV = os.environ | {"NEXT_TELEMETRY_DISABLED": "1", "ARGUS_WEB_DIST": ".next-test"}
SLOW = 60_000


@pytest.fixture(scope="session")
def build():
    if os.environ.get("ARGUS_WEB_BUILT"):  # Parallel test processes must not build over each other
        return
    if not (WEB / "node_modules").exists():
        pytest.fail("Run corepack pnpm install first")
    done = subprocess.run([*NEXT, "build"], cwd=WEB, env=ENV, capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.fixture
def serve(build):
    processes = []

    def start(api_url):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        process = subprocess.Popen(
            [*NEXT, "start", "--hostname", "127.0.0.1", "--port", str(port)],
            cwd=WEB, env=ENV | {"ARGUS_API_URL": api_url}, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        processes.append(process)
        url = f"http://127.0.0.1:{port}"
        for _ in range(150):
            assert process.poll() is None
            try:
                urllib.request.urlopen(url, timeout=5).close()
                return url
            except (urllib.error.URLError, ConnectionError):
                time.sleep(0.1)
        raise AssertionError("The dashboard did not start")

    yield start
    for process in processes:
        process.kill()
        process.wait()


@pytest.fixture
def browser():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        yield browser
        browser.close()


def start_quick_run(page, url, store):
    page.goto(url)
    page.get_by_role("radio", name=store).check()
    page.get_by_label("How much to test").select_option(label="Quick look, 4 page visits")
    page.get_by_role("button", name="Start test run").click()
    page.wait_for_url("**/runs/*")


def assert_fits_a_phone(page):
    page.set_viewport_size({"width": 375, "height": 812})
    assert page.evaluate("document.documentElement.scrollWidth") <= 375
    page.set_viewport_size({"width": 1280, "height": 800})


def test_visitor_runs_reloads_inspects_downloads_and_retests(serve, api_url, worker, browser, tmp_path):
    url = serve(api_url)
    context = browser.new_context()
    page = context.new_page()
    problems = []
    page.on("console", lambda m: problems.append(m.text) if m.type == "error" else None)
    page.on("pageerror", lambda e: problems.append(str(e)))

    start_quick_run(page, url, "Broken checkout")
    expect(page.get_by_text("Waiting for a test worker")).to_be_visible()
    worker()
    # An event shows up while the run is still going, so the proxy is not holding the stream back.
    feed = page.get_by_role("region", name="Live progress").get_by_role("list").last
    expect(feed.get_by_text("Checkout confirms the order").first).to_be_visible(timeout=SLOW)
    page.reload()
    expect(feed.get_by_text("Checkout confirms the order").first).to_be_visible(timeout=SLOW)

    expect(page.get_by_role("heading", name="Release blocked")).to_be_visible(timeout=SLOW)
    expect(page.get_by_role("heading", name="1 confirmed problem")).to_be_visible()
    shot = page.get_by_alt_text("/cart on desktop when the check failed")
    shot.scroll_into_view_if_needed()
    expect(shot).to_have_js_property("complete", True)
    assert shot.evaluate("image => image.naturalWidth") == 1440

    with page.expect_download() as download:
        page.get_by_role("link", name="Download the Playwright test, /cart on desktop").click()
    assert "Order confirmed" in Path(download.value.path()).read_text(encoding="utf-8")

    with page.expect_download() as download:
        page.get_by_role("link", name="report.html").click()
    saved = tmp_path / "report.html"
    download.value.save_as(saved)
    offline = browser.new_context(offline=True).new_page()
    fetched = []
    offline.on("request", lambda r: fetched.append(r.url) if not r.url.startswith(("file:", "data:")) else None)
    offline.goto(saved.as_uri())
    expect(offline.get_by_role("heading", name="Argus report: Release blocked")).to_be_visible()
    embedded = offline.get_by_alt_text("/cart on mobile when the check failed")
    assert embedded.evaluate("image => image.naturalWidth") == 375
    assert_fits_a_phone(offline)
    assert fetched == []

    page.get_by_role("combobox", name="Outcome").select_option("fail")
    expect(page.get_by_text(re.compile(r"^Showing 2 of \d+ checks\.$"))).to_be_visible()
    page.get_by_role("combobox", name="Device").select_option("mobile")
    expect(page.get_by_text(re.compile(r"^Showing 1 of"))).to_be_visible()
    page.locator("summary").click()
    expect(page.get_by_role("heading", name="Clean replay")).to_be_visible()
    expect(page.get_by_text("POST /api/checkout").first).to_be_visible()
    assert_fits_a_phone(page)
    parent = page.url

    page.get_by_role("button", name="Retest 2 failed checks").click()
    page.wait_for_url(lambda new: new != parent)
    worker()
    expect(page.get_by_text("Resolved", exact=True)).to_have_count(2, timeout=SLOW)
    expect(page.get_by_role("heading", name="Incomplete")).to_be_visible()

    page.get_by_role("link", name="Argus").click()
    runs = page.get_by_role("list").get_by_role("link")
    expect(runs).to_have_count(2)
    expect(runs.last).to_contain_text("Release blocked")
    assert_fits_a_phone(page)
    assert problems == []

    stranger = browser.new_context().new_page()
    stranger.goto(parent)
    expect(stranger.get_by_role("heading", name="Run not found")).to_be_visible()

    page.goto(parent)
    page.get_by_role("button", name="Delete evidence…").click()
    page.get_by_role("button", name="Keep evidence").click()
    expect(page.get_by_role("heading", name="All checks")).to_be_visible()
    page.get_by_role("button", name="Delete evidence…").click()
    page.get_by_role("button", name="Delete for good").click()
    expect(page.get_by_text("evidence for this run is gone")).to_be_visible()
    page.reload()
    expect(page.get_by_text("evidence for this run is gone")).to_be_visible()
    expect(page.get_by_role("heading", name="Release blocked")).to_be_visible()
    expect(page.get_by_role("button", name="Delete evidence…")).to_have_count(0)
    assert not (tmp_path / parent.rsplit("/", 1)[1]).exists()
    assert problems == []


def test_dropped_connection_then_cancel_keeps_partial_results(serve, api_url, worker, browser, storage):
    context = browser.new_context()
    page = context.new_page()
    start_quick_run(page, serve(api_url), "Repaired store")
    expect(page.get_by_text("Waiting for a test worker")).to_be_visible()
    context.set_offline(True)
    page.evaluate("dispatchEvent(new Event('offline'))")
    page.get_by_role("button", name="Cancel run").click()
    expect(page.get_by_role("main").get_by_role("alert")).to_contain_text("can't be reached")
    context.set_offline(False)

    worker()
    expect(page.get_by_text("Pass", exact=True).first).to_be_visible(timeout=SLOW)
    page.get_by_role("button", name="Cancel run").click()
    expect(page.get_by_text("The run was cancelled. Results up to that point are kept.")).to_be_visible(timeout=SLOW)
    expect(page.get_by_role("heading", name="Incomplete")).to_be_visible()
    expect(page.get_by_role("heading", name="No confirmed problems")).to_be_visible()
    page.get_by_role("combobox", name="Outcome").select_option("blocked")
    expect(page.get_by_text(re.compile(r"^Showing [1-9]\d* of"))).to_be_visible()

    with storage._transaction() as db:
        db.execute("update artifacts set expires_at = now()")
    page.reload()
    expect(page.get_by_text("evidence for this run is gone")).to_be_visible()
    expect(page.get_by_role("heading", name="Incomplete")).to_be_visible()  # The verdict outlives its evidence


def finish(storage, outcomes):
    """Complete the oldest queued run with these outcomes, without a browser."""
    run = storage.claim()
    ratio = {"count": 0, "total": 0, "percent": None}
    report = {
        "score": {"verdict": "Incomplete", "overall": None, "provisional": True, "incomplete_reasons": [],
                  "outcomes": {}, "page_coverage": ratio, "case_coverage": ratio, "pass_rate": ratio},
        "findings": [], "inventory": {"pages": []},
        "cases": [{"case": {"key": key}, "outcome": outcome, "attempts": []} for key, outcome in outcomes.items()],
    }
    storage.finish(run["id"], run["lease_token"], report, "finished")
    return run["id"]


def test_compares_with_an_earlier_run_of_equal_scope(serve, api_url, storage, browser):
    url = serve(api_url)
    page = browser.new_page()
    page.goto(url)
    expect(page.get_by_text("No runs yet")).to_be_visible()

    def run(demo, outcomes, targets=50):
        page.request.post(f"{url}/v1/runs", data={"demo": demo, "page_targets": targets})
        return finish(storage, outcomes)

    first = run("checkout", {"checkout.confirm.desktop": "fail", "loads:/:desktop": "pass", "fits:/:desktop": "pass",
                             "fits:/gone:mobile": "fail", "loads:/cart:mobile": "pass"})
    run("catalog", {}, targets=4)
    last = run("repaired", {"checkout.confirm.desktop": "pass", "loads:/:desktop": "pass", "fits:/:desktop": "fail",
                            "loads:/cart:mobile": "blocked"})

    page.goto(f"{url}/runs/{last}")
    choice = page.get_by_role("combobox", name="Earlier run")
    expect(choice.get_by_role("option")).to_have_count(2)  # The prompt and one run, not the quick look
    choice.select_option(str(first))
    section = page.get_by_role("region", name="Compare with an earlier run")
    expect(section.get_by_role("listitem")).to_have_text([
        re.compile("^New.*Page fits the screen"), re.compile("^Unverified.*/gone on mobile.*Not checked"),
        re.compile("^Resolved.*Checkout confirms")])
    expect(section.get_by_text("1 other check passed both times. 1 other check had no clear result in at least one run.")).to_be_visible()
    assert_fits_a_phone(page)
    page.goto(f"{url}/runs/{first}")
    expect(page.get_by_role("heading", name="Incomplete")).to_be_visible()
    expect(page.get_by_role("combobox", name="Earlier run")).to_have_count(0)  # Nothing came before it


def test_missing_api_is_explained(serve, browser):
    page = browser.new_page()
    page.goto(serve("http://127.0.0.1:9"))
    page.get_by_role("button", name="Start test run").click()
    alerts = page.get_by_role("main").get_by_role("alert")
    expect(alerts).to_have_count(2)
    expect(alerts.first).to_contain_text("API isn't answering")
    expect(page.get_by_role("button", name="Start test run")).to_be_enabled()


def test_client_types_match_the_api(tmp_path):
    saved = WEB / "lib" / "api-types.ts"
    fresh = tmp_path / "api-types.ts"
    script = 'import json; from argus_api.main import app; print(json.dumps(app.openapi()))'
    schema = subprocess.run([sys.executable, "-c", script], capture_output=True, check=True)
    cli = WEB / "node_modules" / "openapi-typescript" / "bin" / "cli.js"
    subprocess.run(["node", str(cli), "--output", str(fresh)], input=schema.stdout, cwd=WEB, capture_output=True, check=True)
    assert fresh.read_text(encoding="utf-8") == saved.read_text(encoding="utf-8"), "Run corepack pnpm --dir apps/web types"


def test_visitor_proves_a_website_is_theirs(serve, api_url, storage, browser, monkeypatch):
    with website.serve(monkeypatch) as site:
        url = serve(api_url)
        context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        page = context.new_page()
        page.goto(url)
        page.get_by_role("link", name="Your websites").click()
        expect(page.get_by_text("None yet.")).to_be_visible()
        page.get_by_label("Website address").fill("http://localhost")
        page.get_by_role("button", name="Add website").click()
        expect(page.get_by_role("alert").filter(has_text="Only https:// websites")).to_be_visible()
        page.get_by_label("Website address").fill(f"{website.HOST}/cart")
        page.get_by_role("button", name="Add website").click()
        expect(page.get_by_role("heading", name=website.HOST)).to_be_visible()
        for method in ("DNS record", "File", "Meta tag"):
            page.get_by_role("radio", name=method).check()
            assert_fits_a_phone(page)

        page.get_by_role("button", name="Check now").click()
        expect(page.get_by_text("The home page answered with status 404")).to_be_visible()
        page.get_by_role("button", name="Copy: Add this inside the head of your home page").click()
        expect(page.get_by_role("button", name="Copied")).to_be_visible()
        site.page("/", f"<head>{page.evaluate('navigator.clipboard.readText()')}</head>")
        with storage._transaction() as db:
            db.execute("update sessions set origin_checked_at = null")
        page.get_by_role("button", name="Check now").click()
        expect(page.get_by_text("Verified by meta tag")).to_be_visible()
        page.reload()
        expect(page.get_by_text("Verified by meta tag")).to_be_visible()
        assert_fits_a_phone(page)
        page.get_by_label("Other hosts it loads files from").fill("cdn.argus-check.com, fonts.gstatic.com")
        page.get_by_role("button", name="Test this website").click()
        expect(page.get_by_role("heading", name=website.ORIGIN)).to_be_visible()
        expect(page.get_by_text("Waiting for a test worker")).to_be_visible()
        page.goto(f"{url}/sites")

        with storage._transaction() as db:
            db.execute("update origins set verified_at = null, method = null, expires_at = now()")
        page.reload()
        page.get_by_role("button", name="Get new instructions").click()
        expect(page.get_by_role("button", name="Check now")).to_be_visible()
        page.get_by_role("button", name=f"Remove {website.HOST}").click()
        expect(page.get_by_text("None yet.")).to_be_visible()


def test_github_sign_in_returns_to_the_same_browser(serve, api_url, browser, monkeypatch, tmp_path):
    """Browsers withhold the strict session cookie on the way back from another site."""
    fake = FakeGitHub(monkeypatch, tmp_path)
    url = serve(api_url)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            state = fake.sign_in(self.path)
            self.send_response(302)
            self.send_header("Location", f"{url}/v1/github/callback?code=good&state={state}")
            self.end_headers()

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as elsewhere:
        threading.Thread(target=elsewhere.serve_forever, daemon=True).start()
        monkeypatch.setattr(github, "WEB", f"http://localhost:{elsewhere.server_port}")  # Another site to the browser
        page = browser.new_context().new_page()
        page.goto(f"{url}/sites")
        expect(page.get_by_text("None yet.")).to_be_visible()
        page.evaluate("fetch('/v1/github/connect', {method: 'POST'}).then((r) => r.json()).then((r) => { location = r.url })")
        page.wait_for_url("**/sites?github=*")
        assert page.url == f"{url}/sites?github=connected"
        elsewhere.shutdown()
