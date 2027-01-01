"""The workspace behind the public website, run locally with stand-ins for GitHub and the internet."""

import importlib.util
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from functools import partial
from http.server import BaseHTTPRequestHandler, SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).parents[1]
CHECKER = ROOT / "services" / "checker"
WRANGLER = "wrangler@4.177.0"
HOSTS = ("good", "broken", "slow", "closed", "away", "reload", "flaky", "guarded", "busy")
STYLE = "<meta name=viewport content='width=device-width'><style>a:focus,button:focus{outline:3px solid blue}</style>"
TEXT = "<p>Plenty of ordinary words, so that the page does not look empty. " * 5
PAGES = {
    "good": {"/": f"{STYLE}<title>Good</title><h1>Good</h1>{TEXT}{'<div tabindex=0>Scroll me</div>' * 9}<a href=/two>Two</a> <a href=/logout>Log out</a>", "/two": f"{STYLE}<h1>Two</h1>{TEXT}<a href=/>Home</a>"},
    "broken": {"/": f"{STYLE}<h1>Broken</h1>{TEXT}<div style='width:900px'>A very wide box</div><button></button><img src=/none.png alt='A cow' width=50 height=50>"
                    "<span role=button>Size guide</span> <a href=/gone>Gone</a>"},
    "slow": {"/": f"{STYLE}<body>Loading<script>setTimeout(() => {{ document.body.innerHTML = `<h1>Ready</h1>{TEXT}<button></button><a href=/>Home</a>`; }}, 3000)</script>"},
    "closed": {"/": STYLE + TEXT, "/robots.txt": "User-agent: *\nDisallow: /"},
    "reload": {"/": f"{STYLE}<h1>Reload</h1>{TEXT}<a href=/>Home</a><script>if (!sessionStorage.once) {{ sessionStorage.once = 1; setTimeout(() => location.reload(), 300); }}</script>"},
}


BUSY = f"""{STYLE}<h1>Lanterns and lamps</h1>{TEXT}<a href=/>Home</a><script src=http://good.argus-check.com/other.js></script>
<button aria-expanded=false onclick="const end = performance.now() + 900; while (performance.now() < end) {{}}; this.ariaExpanded = true">Shop</button>
<button aria-expanded=false onclick="fetch('/harm')">Delete everything</button><form method=post action=/harm><button aria-expanded=false>Send</button></form>
<form action=/find><input type=search name=q aria-label=Search></form>"""


class Sites(BaseHTTPRequestHandler):
    methods: list[str] = []
    passes: list[tuple] = []
    right_pass = None
    visits = 0

    def do_GET(self):
        name = self.headers["Host"].split(".")[0]
        Sites.methods.append(f"GET {self.path}")
        if name == "127":  # robots.txt arrives from the worker, which uses the port
            name = {port: host for host, port in PORTS.items()}[self.server.server_port]
        Sites.passes.append((name, self.path, self.headers["x-argus-pass"]))
        if name == "guarded" and (not Sites.right_pass or self.headers["x-argus-pass"] != Sites.right_pass):
            # Like a real firewall, it lets a browser in that waits for its script.
            return self.answer(429, "<script>setTimeout(() => location.reload(), 300)</script>", {"x-vercel-mitigated": "challenge"})
        if name in ("guarded", "busy") and self.path == "/":
            return self.answer(200, BUSY)
        if name == "away":
            return self.answer(403, "No robots")
        if name == "flaky" and self.path == "/":
            Sites.visits += 1  # The first desktop and phone visits have a fault that later ones do not
            return self.answer(200, STYLE + TEXT + ("<button></button>" if Sites.visits <= 2 else "<button>Go</button>") + "<a href=/>Home</a>")
        page = PAGES.get(name, {}).get(self.path)
        self.answer(200 if page else 404, page or "<h1>Not found</h1>")

    def do_POST(self):
        Sites.methods.append(f"POST {self.path}")
        self.answer(200, "")

    def answer(self, status, text, headers={}):
        self.send_response(status)
        for key, value in headers.items():
            self.send_header(key, value)
        self.send_header("Content-Type", "text/plain" if self.path == "/robots.txt" else "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(text.encode())

    def log_message(self, *_args):
        pass


PORTS: dict[str, int] = {}


class Files(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class NoRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args):
        return None


class Workspace:
    """Talks to the worker as different people."""

    def __init__(self, url, chrome):
        self.chrome = chrome
        self.url, self.sessions, self.people = url, {}, iter(range(1, 99))

    def send(self, method, path, body=None, cookie="", origin=None):
        headers = {"Cookie": cookie} | ({} if method == "GET" else {"Origin": origin or self.url})
        request = urllib.request.Request(f"{self.url}/api/{path}", body and json.dumps(body).encode(), headers, method=method)
        try:
            answer = urllib.request.build_opener(NoRedirects).open(request, timeout=100)
        except urllib.error.HTTPError as error:
            answer = error
        return answer.status, answer.headers, answer.read().decode()

    def sign_in(self, person):
        status, headers, _ = self.send("GET", "sign-in")
        state = headers["Set-Cookie"].split(";")[0]
        assert status == 302 and headers["Location"].startswith("https://github.com/login/oauth/authorize?")
        status, headers, _ = self.send("GET", f"signed-in?code=person-{person}&state={state.split('=')[1]}", cookie=state)
        cookies = headers.get_all("Set-Cookie")
        assert (status, headers["Location"]) == (302, "/app") and all("HttpOnly; Secure; SameSite=Lax" in c for c in cookies)
        self.sessions[person] = cookies[-1].split(";")[0]

    def call(self, person, method, path, body=None):
        if person not in self.sessions:
            self.sign_in(person)
        status, _, text = self.send(method, path, body, self.sessions[person])
        return status, [json.loads(line) for line in text.splitlines()]

    def add(self, person, url):
        status, [site] = self.call(person, "POST", "sites", {"url": url, "permission": True})
        assert status in (200, 201), site
        return site["id"]

    def test(self, url, person=None):
        """One whole test by someone new."""
        person = person or next(self.people)
        self.wait_for_browser()
        try:
            return self.call(person, "POST", f"sites/{self.add(person, url)}/runs")
        finally:
            time.sleep(1)  # The browser of this test needs a moment to close

    def wait_for_browser(self):
        for _ in range(300):
            try:
                return urllib.request.urlopen(f"{self.chrome}/json/version", timeout=2).close()
            except OSError:
                time.sleep(0.1)
        raise AssertionError("The test browser did not open")


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_rules():
    done = subprocess.run(["node", "--no-warnings", "tests/checker_rules.mjs"], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, done.stderr


def test_probes_match_the_worker():
    spec = importlib.util.spec_from_file_location("make_probes", CHECKER / "make_probes.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.FILE.read_text(encoding="utf-8") == module.probes(), "Run uv run python services/checker/make_probes.py"


@pytest.fixture(scope="module")
def checker(tmp_path_factory):
    npx = shutil.which("npx")
    if not npx:
        pytest.skip("Node is needed")
    servers = [ThreadingHTTPServer(("127.0.0.1", 0), Sites) for _ in HOSTS]
    for host, server in zip(HOSTS, servers):
        PORTS[host] = server.server_port
        threading.Thread(target=server.serve_forever, daemon=True).start()
    names = {f"{host}.argus-check.com": f"127.0.0.1:{port}" for host, port in PORTS.items()}
    files = ThreadingHTTPServer(("127.0.0.1", 0), partial(Files, directory=ROOT / "apps" / "site"))
    threading.Thread(target=files.serve_forever, daemon=True).start()
    debug, port = free_port(), free_port()
    with sync_playwright() as playwright:
        # The worker closes its browser after each test, so a loop opens the next one.
        chrome = playwright.chromium.executable_path
    rules = ", ".join(f"MAP {name} {address}" for name, address in names.items())
    stop = threading.Event()
    browsers = []

    def keep_open():
        while not stop.is_set():
            browsers.append(subprocess.Popen([chrome, "--headless=new", "--hide-scrollbars", f"--remote-debugging-port={debug}", "--no-first-run",
                                              "--disable-features=HttpsUpgrades,HttpsFirstModeIncognito,HttpsFirstBalancedMode,HttpsFirstBalancedModeAutoEnable",
                                              f"--user-data-dir={tmp_path_factory.mktemp('chrome')}", f"--host-resolver-rules={rules}", "about:blank"],
                                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            browsers[-1].wait()

    threading.Thread(target=keep_open, daemon=True).start()
    log = open(tmp_path_factory.mktemp("log") / "wrangler.log", "w+", encoding="utf-8")
    process = subprocess.Popen([npx, "-y", WRANGLER, "dev", "../../tests/checker_entry.js", "--config", "wrangler.toml", "--ip", "127.0.0.1", "--port", str(port),
                                "--persist-to", str(tmp_path_factory.mktemp("state")), "--var", "GITHUB_CLIENT_ID:argus", "--var", "GITHUB_CLIENT_SECRET:shh",
                                "--var", f"PAGES:http://127.0.0.1:{files.server_port}", "--var", f"CHROME:http://127.0.0.1:{debug}",
                                "--var", f"SITES:{json.dumps(names)}"], cwd=CHECKER, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                               env=os.environ | {"WRANGLER_SEND_METRICS": "false"}, start_new_session=sys.platform != "win32")
    for _ in range(300):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=2)
        except urllib.error.HTTPError:
            break
        except OSError:
            time.sleep(0.2)
    yield Workspace(f"http://127.0.0.1:{port}", f"http://127.0.0.1:{debug}")
    stop.set()
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True)
    else:
        os.killpg(process.pid, 15)
    for browser in browsers:
        browser.kill()
    for server in (*servers, files):
        server.shutdown()


def results(events):
    return [e["result"] for e in events if "result" in e]


def done(events):
    return next(e["done"] for e in events if "done" in e)


def test_a_sound_site_passes_and_nothing_is_sent(checker):
    Sites.methods.clear()
    status, events = checker.test("http://good.argus-check.com")
    assert status == 200 and done(events)["failed"] == 0, events[-1]
    assert next(e for e in events if "pages" in e)["pages"] == ["/", "/two"]  # Never the log-out link
    assert done(events)["passed"] == 32
    assert sum("picture" in e for e in events) == 2
    assert not any(m.startswith("POST") or "logout" in m for m in Sites.methods)


def test_each_fault_is_found_and_seen_twice(checker):
    _, events = checker.test("http://broken.argus-check.com")
    failed = {(r["kind"], r["page"]) for r in results(events) if r["ok"] is False}
    assert failed == {("fits", "/"), ("names", "/"), ("images", "/"), ("keyboard", "/"), ("loads", "/gone")}, results(events)
    assert any("Trying /" in e.get("step", "") for e in events)
    assert any('Did not load: img "A cow"' in r["why"] for r in results(events))


def test_opens_menus_and_searches_but_touches_nothing_else(checker):
    Sites.methods.clear()
    _, events = checker.test("http://busy.argus-check.com")
    notes = " ".join(e.get("note", "") for e in events)
    assert "Opening the menu “Shop”" in notes and "Searching for “lanterns”" in notes
    found = {r["kind"]: r for r in results(events) if r["kind"] in ("interaction", "search")}
    assert found["interaction"]["ok"] is False and 'Froze for over 500 ms when opened: "Shop"' in found["interaction"]["why"]
    assert found["search"]["ok"] is False and "HTTP 404" in found["search"]["why"]
    assert "GET /find?q=lanterns" in Sites.methods and not any("harm" in m or m.startswith("POST") for m in Sites.methods)
    frames = [e for e in events if "frame" in e]
    assert {e["view"] for e in frames} == {"desktop", "phone"} and len(frames) > 10


def test_a_firewall_is_respected_until_its_owner_gives_argus_a_pass(checker):
    person, url = 905, "http://guarded.argus-check.com"
    Sites.right_pass = None
    _, events = checker.test(url, person)
    assert "turn robots away" in events[-1]["problem"] and not results(events)
    given = next(e["pass"] for e in events if "pass" in e)
    site = checker.add(person, url)
    assert checker.call(person, "GET", f"sites/{site}")[1][0]["pass"] == given and given["by"] == "Vercel"
    assert checker.call(person, "GET", "me")[1][0]["left"] == 5  # A closed door does not use up a test
    Sites.right_pass = given["pass"]
    Sites.passes.clear()
    _, events = checker.test(url, person)
    assert done(events)["passed"] >= 15, events[-1]
    sent = {(name, value) for name, _, value in Sites.passes if name in ("guarded", "good")}
    assert sent == {("guarded", given["pass"]), ("good", None)}  # Other hosts never see it


def test_waits_for_apps_and_survives_a_reload(checker):
    _, events = checker.test("http://slow.argus-check.com")
    assert {r["kind"] for r in results(events) if r["ok"] is False} == {"names"}  # The fault appears after the loading screen
    _, events = checker.test("http://reload.argus-check.com")
    assert done(events)["failed"] == 0 and done(events)["passed"] >= 15


def test_a_fault_seen_once_is_not_reported(checker):
    Sites.visits = 0
    _, events = checker.test("http://flaky.argus-check.com")
    assert done(events)["failed"] == 0 and done(events)["unsure"] >= 1, results(events)


@pytest.mark.parametrize(("url", "words"), [
    ("http://closed.argus-check.com", "robots.txt"), ("http://away.argus-check.com", "HTTP 403"),
    ("http://inside.argus-check.com", "public internet"), ("http://nowhere.argus-check.com", "No website was found"),
])
def test_refusals_are_explained(checker, url, words):
    _, events = checker.test(url)
    assert words in events[-1]["problem"] and not results(events)


def test_signing_in_needs_the_same_browser_and_a_real_answer(checker):
    _, headers, _ = checker.send("GET", "sign-in")
    state = headers["Set-Cookie"].split(";")[0]
    value = state.split("=")[1]
    for path, cookie in ((f"signed-in?code=person-5&state={value}", ""), ("signed-in?code=person-5&state=other", state),
                         (f"signed-in?code=wrong&state={value}", state), (f"signed-in?state={value}", state)):
        status, headers, _ = checker.send("GET", path, cookie=cookie)
        assert (status, headers["Location"]) == (302, "/app?sign-in=failed")
        assert not any("session" in c for c in headers.get_all("Set-Cookie"))


def test_a_workspace_is_private(checker):
    ada, eve = 901, 902
    site = checker.add(ada, "http://good.argus-check.com")
    assert checker.add(ada, "http://good.argus-check.com/") == site  # The same website is kept once
    checker.test("http://good.argus-check.com", ada)
    _, [mine] = checker.call(ada, "GET", f"sites/{site}")
    run = mine["runs"][0]["id"]
    status, saved = checker.call(ada, "GET", f"runs/{run}")
    assert status == 200 and done(saved)["passed"] == mine["runs"][0]["passed"] == 32
    for method, path in (("GET", f"sites/{site}"), ("DELETE", f"sites/{site}"), ("POST", f"sites/{site}/runs"), ("GET", f"runs/{run}")):
        assert checker.call(eve, method, path)[0] == 404, path
        assert checker.send(method, path)[0] == 401, path
    # Another website cannot act in a visitor's name.
    assert checker.send("DELETE", f"sites/{site}", cookie=checker.sessions[ada], origin="https://elsewhere.example")[0] == 403
    _, [home] = checker.call(ada, "GET", "me")
    assert (home["login"], home["left"], len(home["sites"])) == ("person901", 4, 1)
    # Deleting an account leaves nothing behind, and does not bring back the day's tests.
    assert checker.call(ada, "DELETE", "me")[0] == 204 and checker.call(ada, "GET", "me")[0] == 401
    checker.sign_in(ada)
    _, [home] = checker.call(ada, "GET", "me")
    assert home["sites"] == [] and home["left"] == 4
    assert checker.call(ada, "DELETE", "session")[0] == 204 and checker.call(ada, "GET", "me")[0] == 401


def test_limits_and_permission(checker):
    person = 903
    for body, words in (({"url": "good.argus-check.com"}, "Tick the box"), ({"url": "http://127.0.0.1", "permission": True}, "name instead")):
        status, [answer] = checker.call(person, "POST", "sites", body)
        assert status == 422 and words in answer["problem"]
    site = checker.add(person, "http://nowhere.argus-check.com")
    for _ in range(5):
        assert checker.call(person, "POST", f"sites/{site}/runs")[0] == 200
    status, [answer] = checker.call(person, "POST", f"sites/{site}/runs")
    assert status == 429 and "for today" in answer["problem"]
    for n in range(9):
        checker.add(person, f"http://n{n}.argus-check.com")
    status, [answer] = checker.call(person, "POST", "sites", {"url": "one-more.argus-check.com", "permission": True})
    assert status == 422 and "holds 10" in answer["problem"]


def test_a_visitor_signs_up_tests_a_site_and_finds_it_again(checker):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        errors = []
        # The fade between two pages is given up when a visitor comes back from GitHub, which is fine.
        page.on("pageerror", lambda error: "ViewTransition" in str(error) or errors.append(str(error)))
        # Stands in for GitHub, which sends the visitor back with a code and the same state.
        def github(route):
            answer = route.fetch(max_redirects=0)
            state = answer.headers["location"].split("state=")[1].split("&")[0]
            route.fulfill(status=302, headers={"Set-Cookie": answer.headers["set-cookie"],
                                               "Location": f"{checker.url}/api/signed-in?code=person-904&state={state}"})
        page.route("**/api/sign-in", github)
        page.goto(checker.url)
        assert page.locator("input[name=url]:not([value])").count() == 0  # The landing page only leads to the workspace
        page.get_by_role("link", name="Get started free").first.click()
        page.get_by_role("link", name="Continue with GitHub").click()
        expect(page.get_by_role("heading", name="Welcome to Argus")).to_be_visible()
        expect(page.get_by_text("None yet.")).to_be_visible()
        page.get_by_role("link", name="Test a website").click()
        page.get_by_label("Website address").fill("http://broken.argus-check.com")
        page.get_by_role("button", name="Test it").click()
        expect(page.get_by_text("Tick the box first")).to_be_visible()
        page.get_by_label("This is my website").check()
        checker.wait_for_browser()
        page.get_by_role("button", name="Test it").click()
        expect(page.get_by_role("heading", name="Too wide for the screen")).to_be_visible(timeout=60_000)
        expect(page.get_by_text("It saw each one twice")).to_be_visible(timeout=60_000)
        found = page.locator("#found li").count()
        page.reload()
        expect(page.locator("#found li")).to_have_count(found)
        page.get_by_role("link", name="Home", exact=True).click()
        row = page.get_by_role("link", name="broken.argus-check.com")
        expect(row).to_contain_text("failed")
        expect(page.get_by_text("4 tests left today")).to_be_visible()
        row.click()
        page.get_by_role("button", name="Remove this website").click()
        page.get_by_role("button", name="Yes, delete it").click()
        expect(page.get_by_text("None yet.")).to_be_visible()
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("link", name="Continue with GitHub")).to_be_visible()
        browser.close()
    assert errors == []
