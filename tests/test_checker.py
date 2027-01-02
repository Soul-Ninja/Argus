"""The workspace behind the public website, run locally with stand-ins for GitHub and the internet."""

import importlib.util
import json
import os
import re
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
HOSTS = ("good", "broken", "slow", "closed", "away", "reload", "flaky", "guarded", "busy", "large", "stuck", "boxes", "club")
STYLE = "<meta name=viewport content='width=device-width'><style>a:focus,button:focus{outline:3px solid blue}</style>"
TEXT = "<p>Plenty of ordinary words, so that the page does not look empty. " * 5
BOX = "<style>@keyframes pulse{50%{opacity:.5}} .box{height:60px;background:#ddd;animation:pulse 2s infinite}</style>"
PAGES = {
    "good": {"/": f"{STYLE}<title>Good</title><h1>Good</h1>{TEXT}{'<div tabindex=0>Scroll me</div>' * 9}<a href=/two>Two</a> <a href=/logout>Log out</a>", "/two": f"{STYLE}<h1>Two</h1>{TEXT}<a href=/>Home</a>"},
    "broken": {"/": f"{STYLE}<h1>Broken</h1>{TEXT}<div style='width:900px'>A very wide box</div><button></button><img src=/none.png alt='A cow' width=50 height=50>"
                    "<span role=button>Size guide</span> <a href=/gone>Gone</a>"},
    "slow": {"/": f"{STYLE}<body>Loading<script>setTimeout(() => {{ document.body.innerHTML = `<h1>Ready</h1>{TEXT}<button></button><a href=/>Home</a>`; }}, 3000)</script>"},
    "closed": {"/": STYLE + TEXT, "/robots.txt": "User-agent: *\nDisallow: /"},
    "boxes": {"/": f"{STYLE}{BOX}<h1>Recipes</h1>{TEXT}<a href=/>Home</a> <a href=/forever>More</a><div class=box></div><script>setTimeout(() => {{ document.querySelector('.box').outerHTML = '<button></button>'; }}, 4000)</script>",
              "/forever": f"{STYLE}{BOX}<h1>More</h1>{TEXT}<a href=/>Home</a><div class=box></div>"},
    "stuck": {"/": f"{STYLE}<h1>Stuck</h1>{TEXT}<a href=/>Home</a><script async src=/never.js></script>"},
    "reload": {"/": f"{STYLE}<h1>Reload</h1>{TEXT}<a href=/>Home</a><script>if (!sessionStorage.once) {{ sessionStorage.once = 1; setTimeout(() => location.reload(), 300); }}</script>"},
}


BUSY = f"""{STYLE}<h1>Lanterns and lamps</h1>{TEXT}<a href=/>Home</a> <a href=/leave>Leave</a><script src=http://good.argus-check.com/other.js></script><script src=/hop.js></script>
<button aria-expanded=false onclick="const end = performance.now() + 900; while (performance.now() < end) {{}}; this.ariaExpanded = true">Shop</button>
<button aria-expanded=false onclick="fetch('/harm')">Delete everything</button><form method=post action=/harm><button aria-expanded=false>Send</button></form>
<form action=/find><input type=search name=q aria-label=Search></form>"""


CLUB = f"""{STYLE}<title>Club</title><main><h1>Club</h1>{TEXT}
<button onclick="this.nextElementSibling.textContent = '1 like'">Like</button> <span>0 likes</span> <button>Reply</button>
<button onclick="fetch('/harm')">Delete everything</button> <button onclick="fetch('/harm')">Buy now</button>
<form onsubmit="localStorage.note = this.note.value; show(); return false"><input name=note aria-label=Note></form><p id=note></p>
<form onsubmit="document.cookie = 'in=' + this.email.value; show(); return false"><input name=email aria-label=Email><input name=password type=password aria-label=Password><button>Sign in</button></form><p id=who></p></main>
<script>const show = () => {{ note.textContent = localStorage.note || ""; who.textContent = document.cookie ? "Hello " + document.cookie.slice(3) : ""; }}; show();</script>"""


class Sites(BaseHTTPRequestHandler):
    methods: list[str] = []
    passes: list[tuple] = []
    right_pass = right_key = None
    visits = 0
    full = False  # Whether the day's browser time is used up
    low = False  # Whether little of it is left

    def do_GET(self):
        if self.path == "/full":
            return self.answer(200 if Sites.full else 404, "")
        if self.path == "/low":
            return self.answer(200 if Sites.low else 404, "")
        name = self.headers["Host"].split(".")[0]
        Sites.methods.append(f"GET {self.path}")
        if name == "127":  # robots.txt arrives from the worker, which uses the port
            name = {port: host for host, port in PORTS.items()}[self.server.server_port]
        mine, vercel = self.headers["x-argus-pass"], self.headers["x-vercel-protection-bypass"]
        Sites.passes.append((name, self.path, mine, vercel))
        if name == "guarded" and not (Sites.right_pass and mine == Sites.right_pass) and not (Sites.right_key and vercel == Sites.right_key):
            # Like a real firewall, it lets a browser in that waits for its script.
            return self.answer(429, "<script>setTimeout(() => location.reload(), 300)</script>", {"x-vercel-mitigated": "challenge"})
        if name == "club" and self.path == "/":
            return self.answer(200, CLUB)
        if name == "guarded" and self.path in ("/hop.js", "/leave"):
            return self.answer(302, "", {"Location": "http://good.argus-check.com" + {"/hop.js": "/hopped.js", "/leave": "/left"}[self.path]})
        if name in ("guarded", "busy") and self.path == "/":
            return self.answer(200, BUSY)
        if name == "stuck" and self.path == "/never.js":
            time.sleep(60)
        if name == "large":
            inside = {"/hats/2": "<a href=/behind>Found inside</a>"}.get(self.path, "")
            links = "".join(f"<a href=/{part}/{n}>{part} {n}</a> " for part in ("shoes", "hats", "bags") for n in range(1, 6))
            return self.answer(200, f"{STYLE}<h1>Large</h1>{TEXT}{links}{inside}")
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
    log = open(tmp_path_factory.mktemp("log") / "wrangler.log", "w+", encoding="utf-8")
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
    assert [e["open"] for e in events if "open" in e] == ["/", "/two"]  # Never the log-out link
    assert done(events)["passed"] == 32
    assert {(e["page"], e["view"]) for e in events if "picture" in e} == {(page, view) for page in ("/", "/two") for view in ("desktop", "phone")}
    assert done(events)["left"] == []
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
    assert "Opening “Shop”" in notes and "Searching for “lanterns”" in notes
    found = {r["kind"]: r for r in results(events) if r["kind"] in ("interaction", "search")}
    assert found["interaction"]["ok"] is False and 'Froze for over 500 ms when opened: "Shop"' in found["interaction"]["why"]
    assert found["search"]["ok"] is False and "HTTP 404" in found["search"]["why"]
    assert "GET /find?q=lanterns" in Sites.methods and not any("harm" in m or m.startswith("POST") for m in Sites.methods)
    frames = [e for e in events if "frame" in e]
    assert {e["view"] for e in frames} == {"desktop", "phone"} and len(frames) > 10


def test_opens_many_pages_from_every_part_and_says_what_it_left_out(checker):
    _, events = checker.test("http://large.argus-check.com")
    opened = [e["open"] for e in events if "open" in e]
    assert len(opened) == len(set(opened)) == 10 and opened[:4] == ["/", "/shoes/1", "/hats/1", "/bags/1"], opened
    assert {r["page"] for r in results(events)} == set(opened) and done(events)["failed"] == 0, results(events)
    left = done(events)["left"]
    assert len(left) >= 6 and not set(left) & set(opened)


def test_grey_boxes_are_not_taken_for_the_finished_page(checker):
    _, events = checker.test("http://boxes.argus-check.com")
    found = {(r["page"], r["kind"]): r["ok"] for r in results(events) if r["view"] == "desktop"}
    assert found["/", "names"] is False and found["/", "loads"] is True  # The fault only appears once the boxes are gone
    assert found["/forever", "loads"] is None, results(events)


def test_one_stuck_file_does_not_hold_up_what_can_be_seen(checker):
    _, events = checker.test("http://stuck.argus-check.com")
    assert any("frame" in e for e in events) and done(events)["failed"] == 0 and done(events)["passed"] >= 13, results(events)
    images = next(r for r in results(events) if r["kind"] == "images")
    assert images["ok"] is None and "looked at everything else" in images["why"]  # So nothing else waited for it


def test_a_firewall_is_respected_until_its_owner_gives_argus_a_pass(checker):
    person, url = 905, "http://guarded.argus-check.com"
    Sites.right_pass = None
    _, events = checker.test(url, person)
    assert "turn robots away" in events[-1]["problem"] and not results(events)
    given = next(e["pass"] for e in events if "pass" in e)
    site = checker.add(person, url)
    assert checker.call(person, "GET", f"sites/{site}")[1][0]["pass"] == given and given["by"] == "Vercel"
    assert checker.call(person, "GET", "me")[1][0]["left"] == 10  # A closed door does not use up a test
    Sites.right_pass = given["pass"]
    Sites.passes.clear()
    _, events = checker.test(url, person)
    assert done(events)["passed"] >= 15, events[-1]
    sent = {(name, mine, vercel) for name, _, mine, vercel in Sites.passes if name in ("guarded", "good")}
    assert sent == {("guarded", given["pass"], None), ("good", None, None)}  # Other hosts never see it
    assert {("good", "/hopped.js"), ("good", "/left")} <= {entry[:2] for entry in Sites.passes}  # Not even when the website sends the browser there


def test_a_key_from_vercel_lets_argus_in_and_stays_secret(checker):
    person, url, key = 908, "http://guarded.argus-check.com", "Zk3vXq81LmPw05TyRb7NcHd2"
    Sites.right_pass, Sites.right_key = None, key
    site = checker.add(person, url)
    for bad in ("", "short", "has spaces in the middle", "x" * 300, "line\nbreak-line-break"):
        assert checker.call(person, "PUT", f"sites/{site}/key", {"key": bad})[0] == 422, bad
    assert checker.call(909, "PUT", f"sites/{site}/key", {"key": key})[0] == 404
    checker.call(person, "PUT", f"sites/{site}/key", {"key": "an-old-key-that-is-wrong"})
    _, events = checker.test(url, person)
    assert "did not accept the secret" in events[-1]["problem"] and checker.call(person, "GET", "me")[1][0]["left"] == 10
    assert checker.call(person, "PUT", f"sites/{site}/key", {"key": f" {key} "})[0] == 204
    Sites.passes.clear()
    _, events = checker.test(url, person)
    assert done(events)["passed"] >= 15, events[-1]
    assert {vercel for name, _, _, vercel in Sites.passes if name == "guarded"} == {key}
    assert {vercel for name, _, _, vercel in Sites.passes if name == "good"} == {None} and {("good", "/hopped.js"), ("good", "/left")} <= {entry[:2] for entry in Sites.passes}
    found = checker.call(person, "GET", f"sites/{site}")[1]
    assert found[0]["pass"]["key"] is True and key not in json.dumps(found) + json.dumps(events)
    assert checker.call(person, "DELETE", f"sites/{site}/key")[0] == 204
    assert checker.call(person, "GET", f"sites/{site}")[1][0]["pass"]["key"] is False
    assert "turn robots away" in checker.test(url, person)[1][-1]["problem"]
    Sites.right_key = None


def test_uses_the_features_that_the_owner_chose(checker):
    person, url = 906, "http://club.argus-check.com"
    _, events = checker.test(url, person)
    plan = next(e["plan"] for e in events if "plan" in e)
    assert plan["purpose"] == "A club for lamps." and len(plan["tests"]) == 7
    run, chosen = events[-1]["saved"], {"tests": [t["id"] for t in plan["tests"]], "own": ["Dance"]}
    status, [answer] = checker.call(person, "POST", f"runs/{run}/tests", chosen)
    assert status == 422 and "Tick the box" in answer["problem"]  # Nothing is used without the owner's word
    assert checker.call(907, "POST", f"runs/{run}/tests", chosen | {"changes": True})[0] == 404
    Sites.methods.clear()
    checker.wait_for_browser()
    status, events = checker.call(person, "POST", f"runs/{run}/tests", chosen | {"changes": True, "account": {"email": "ada@club.example", "password": "open-sesame"}})
    titles = {t["id"]: t["title"] for e in events for t in e.get("tests", [])}
    found = {titles[e["verdict"]["id"]]: e["verdict"] for e in events if "verdict" in e}
    assert {title: v["verdict"] for title, v in found.items()} == {
        "Sign in with the test account": "passed", "Like it": "passed", "Keep a note": "passed", "Dance": "blocked",
        "Reply to it": "failed", "Clear out": "blocked", "Buy it": "blocked", "Make things up": "unsure", "Doubt it": "unsure"}, json.dumps(found)
    assert found["Reply to it"]["sign"] == "“Reply” did nothing." and sum(e.get("trying") == "t2" for e in events) == 2  # Seen twice
    assert found["Doubt it"]["look"] is True and "cause" not in found["Doubt it"]  # A model's word alone is no failure
    assert "/harm" not in " ".join(Sites.methods)
    assert not any(secret in json.dumps([e for e in events if "frame" not in e and "picture" not in e]) for secret in ("ada@club", "open-sesame"))
    status, saved = checker.call(person, "GET", f"runs/{run}")
    assert sum("verdict" in e for e in saved) == 9 and next(e["tried"] for e in saved if "tried" in e) == {"passed": 3, "failed": 1, "unsure": 5}
    site = checker.add(person, url)
    found = checker.call(person, "GET", f"sites/{site}")[1][0]
    assert found["runs"][0]["failed"] == 1 and found["own"] == "Dance"
    _, [home] = checker.call(person, "GET", "me")
    assert {(f["title"], f["level"]) for f in home["found"] if f["kind"] == "test"} == {("Reply to it", "failed"), ("Doubt it", "look")}
    assert home["steps"] == {"looked": 1, "used": 1, "again": 0} and home["own"] == [{"site": site, "own": "Dance"}]
    # With too little browser time nothing starts, nothing is counted and the last result stays.
    Sites.low = True
    try:
        status, [answer] = checker.call(person, "POST", f"runs/{run}/tests", chosen | {"changes": True})
    finally:
        Sites.low = False
    assert status == 422 and "enough free browser time" in answer["problem"]
    assert checker.call(person, "GET", f"runs/{run}")[1] == saved and checker.call(person, "GET", "me")[1][0]["left"] == home["left"]


def test_a_workspace_is_made_ones_own(checker):
    person, other, url = 910, 911, "http://broken.argus-check.com"
    checker.test(url, person)
    site = checker.add(person, url)
    _, [home] = checker.call(person, "GET", "me")
    assert set(home["caught"]) == {"fits", "names", "images", "keyboard", "loads"} and home["sites"][0]["face"] == 1 and "look" not in home
    assert {f["kind"] for f in home["found"]} == set(home["caught"])
    cookie = checker.sessions[person]
    request = urllib.request.Request(f"{checker.url}/api/sites/{site}/face", headers={"Cookie": cookie})
    with urllib.request.urlopen(request) as answer:
        assert answer.headers["Content-Type"] == "image/webp" and answer.read()[8:12] == b"WEBP" and answer.headers["Cache-Control"].startswith("private")
    for bad in ({"name": "x", "figure": "dog", "colour": "sky"}, {"name": "x", "figure": "cow", "colour": "red;}"}, None):
        assert checker.call(person, "PATCH", "me", bad or {})[0] == 422
    assert checker.call(person, "PATCH", "me", {"name": "  A  <b>lab</b> " + "x" * 99, "figure": "both", "colour": "sky"})[0] == 204
    assert checker.call(person, "PATCH", f"sites/{site}", {"name": "Mine"})[0] == 204
    _, [home] = checker.call(person, "GET", "me")
    assert home["look"] == {"name": ("A <b>lab</b> " + "x" * 99)[:40], "figure": "both", "colour": "sky"} and home["sites"][0]["name"] == "Mine"
    assert checker.call(other, "GET", f"sites/{site}/face")[0] == checker.call(other, "PATCH", f"sites/{site}", {"name": "Theirs"})[0] == 404
    _, [theirs] = checker.call(other, "GET", "me")
    assert theirs["found"] == theirs["caught"] == theirs["own"] == [] and "look" not in theirs
    assert checker.call(person, "PATCH", f"sites/{site}", {"name": " "})[0] == 204 and checker.call(person, "GET", "me")[1][0]["sites"][0]["name"] is None
    # Nothing stays behind when the website or the account goes.
    assert checker.call(person, "DELETE", f"sites/{site}")[0] == 204
    _, [home] = checker.call(person, "GET", "me")
    assert home["found"] == home["sites"] == [] and len(home["caught"]) == 5
    checker.call(person, "DELETE", "me")
    checker.sign_in(person)
    _, [home] = checker.call(person, "GET", "me")
    assert home["caught"] == [] and "look" not in home


def test_bugs_play_without_getting_in_the_way(checker):
    me = {"login": "ada", "left": 6, "of": 10, "credit": {"left": 60, "you": 60, "ai": 80, "browser": 90}, "sites": [], "found": [], "caught": [], "own": [], "steps": {}}
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()

        def visit(**options):
            page = browser.new_page(**options)
            page.route("**/api/**", lambda route: route.fulfill(json=me))
            page.clock.install()
            page.goto(f"{checker.url}/app#home")
            expect(page.get_by_role("heading", name="ada's workspace")).to_be_visible()
            return page

        def wait(page):
            page.clock.run_for(60_000)
            return page.locator(".critter").count()
        # None while people work, one on the jar when it is in view, and several during a test.
        page = visit(viewport={"width": 1280, "height": 500})
        assert wait(page) == 0
        page.evaluate("document.querySelector('#jar').scrollIntoView({block: 'center', behavior: 'instant'})")
        assert wait(page) == 1
        page.evaluate("document.body.dataset.testing = ''")
        assert wait(page) >= 3
        page.evaluate("delete document.body.dataset.testing")
        expect(page.locator(".critter")).to_have_count(0, timeout=1500)  # They leave as soon as the test is over
        page.evaluate("document.body.dataset.testing = ''")
        assert wait(page) >= 3
        bug = page.locator(".critter")
        assert page.locator(".critters[aria-hidden=true]").count() == 1
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.evaluate("scrollTo({top: 0, behavior: 'instant'})")
        # One that stands on a button lets the button work, and is squashed all the same.
        page.evaluate("""() => {
            const bug = document.querySelector(".critter"), box = document.querySelector("#decorate").getBoundingClientRect();
            bug.getAnimations().forEach((move) => move.cancel());
            document.querySelector(".critters").append(bug);
            Object.assign(bug.style, {position: "fixed", left: box.x + "px", top: box.y + "px", bottom: "auto"});
        }""")
        bug.last.dispatch_event("click", page.evaluate("(() => { const b = document.querySelector('#decorate').getBoundingClientRect(); return {clientX: b.x + 20, clientY: b.y + 15, bubbles: true}; })()"))
        expect(page.locator("#dress")).to_be_visible()
        expect(page.locator(".critter.squashed")).to_have_count(1)
        still = visit(reduced_motion="reduce")
        still.evaluate("document.body.dataset.testing = ''")
        assert wait(still) == 0
        browser.close()


def test_the_owner_pastes_the_key_into_the_box(checker):
    site = {"id": "s", "address": "https://shop.example/", "runs": [], "pass": {"pass": "p", "by": "Vercel", "key": False}}
    sent = []

    def api(route):
        method, path = route.request.method, route.request.url.split("/api/")[1]
        if method != "GET":
            sent.append((method, path, route.request.post_data))
        if path.endswith("/key"):
            return route.fulfill(status=204)
        if path.endswith("/runs"):
            return route.fulfill(body=json.dumps({"pass": site["pass"] | {"key": True}}) + "\n" + json.dumps({"problem": "Vercel did not accept the secret."}) + "\n")
        route.fulfill(json=site if path.startswith("sites") else {"login": "ada", "left": 6, "of": 10, "credit": {"left": 60, "you": 60, "ai": 80, "browser": 90}, "sites": []})

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page()
        page.route("**/api/**", api)
        page.goto(f"{checker.url}/app#site/s")
        expect(page.get_by_role("link", name="Open the right page in Vercel")).to_have_attribute("href", re.compile("%23protection-bypass-for-automation"))
        expect(page.get_by_text("x-argus-pass")).to_be_hidden()  # The longer way stays folded
        page.get_by_role("button", name="Save and test").click()
        expect(page.get_by_text("Paste the secret from Vercel first.")).to_be_visible()
        page.get_by_label("Paste the secret here").fill("Zk3vXq81LmPw05TyRb7NcHd2")
        page.get_by_role("button", name="Save and test").click()
        expect(page.get_by_text("Vercel did not accept the secret.")).to_be_visible()
        expect(page.get_by_label("Paste the secret here")).to_have_value("")
        page.get_by_role("button", name="More for this website").click()
        page.get_by_role("menuitem", name="Forget Vercel secret").click()
        expect(page.get_by_text("The secret is forgotten.")).to_be_visible()
        # While the next website is still loading, its buttons wait instead of acting on the one before.
        slow = browser.new_page()
        slow.route("**/api/**", lambda route: route.fulfill(json={"login": "ada", "left": 6, "of": 10, "credit": {"left": 60, "you": 60, "ai": 80, "browser": 90}, "sites": []}) if route.request.url.endswith("/me") else None)
        slow.goto(f"{checker.url}/app#site/s")
        expect(slow.locator("#login")).to_have_text("ada")
        assert slow.locator(".tools").evaluate("(tools) => tools.inert")
        browser.close()
    assert [entry[:2] for entry in sent] == [("PUT", "sites/s/key"), ("POST", "sites/s/runs"), ("DELETE", "sites/s/key")]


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
    assert (home["login"], home["left"], len(home["sites"])) == ("person901", 9, 1)
    assert home["credit"]["you"] == 90 and home["credit"]["browser"] == home["credit"]["left"] == 75 <= home["credit"]["ai"]
    # Deleting an account leaves nothing behind, and does not bring back the day's tests.
    assert checker.call(ada, "DELETE", "me")[0] == 204 and checker.call(ada, "GET", "me")[0] == 401
    checker.sign_in(ada)
    _, [home] = checker.call(ada, "GET", "me")
    assert home["sites"] == [] and home["left"] == 9
    assert checker.call(ada, "DELETE", "session")[0] == 204 and checker.call(ada, "GET", "me")[0] == 401


def test_limits_and_permission(checker):
    person = 903
    for body, words in (({"url": "good.argus-check.com"}, "Tick the box"), ({"url": "http://127.0.0.1", "permission": True}, "name instead")):
        status, [answer] = checker.call(person, "POST", "sites", body)
        assert status == 422 and words in answer["problem"]
    site = checker.add(person, "http://nowhere.argus-check.com")
    for _ in range(10):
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
        expect(page.get_by_role("heading", name="person904's workspace")).to_be_visible()
        expect(page.get_by_text("0 of 5 done")).to_be_visible()
        page.get_by_role("link", name="New test").click()
        page.get_by_label("Website address").fill("http://club.argus-check.com")
        page.get_by_role("button", name="Test it").click()
        expect(page.get_by_text("Tick the box first")).to_be_visible()
        page.get_by_label("This is my website").check()
        checker.wait_for_browser()
        page.get_by_role("button", name="Test it").click()
        # It says what it understood and asks what to test.
        expect(page.get_by_role("heading", name="What should Argus test?")).to_be_visible(timeout=60_000)
        expect(page.locator("#map .node")).to_have_count(1)
        expect(page.get_by_text("A club for lamps.")).to_be_visible()
        page.get_by_label("Is it finished?").fill("Not yet")
        for name in ("Clear out", "Buy it", "Make things up", "Doubt it", "Keep a note"):
            page.get_by_label(name).uncheck()
        page.get_by_role("button", name="Run 2 tests").click()
        expect(page.get_by_text("Tick the box first")).to_be_visible()
        page.get_by_label("Argus may fill in forms").check()
        checker.wait_for_browser()
        page.get_by_role("button", name="Run 2 tests").click()
        expect(page.get_by_text("1 of 2 tests passed, 1 failed.")).to_be_visible(timeout=60_000)
        problem = page.locator(".found li")
        expect(problem).to_contain_text("“Reply” did nothing.")
        page.reload()
        expect(problem).to_have_count(1)
        problem.get_by_role("button", name="See the steps").click()
        expect(page.locator("#panel .steps li")).to_contain_text("Press “Reply”")
        page.get_by_role("button", name="Back to all tests").click()
        page.locator("#map .node").first.click()
        expect(page.locator("#panel").get_by_role("heading", name="How it looks and loads")).to_be_visible()
        # When the day's browser time is used up, it says until when, keeps the last result and does not count.
        Sites.full = True
        page.get_by_role("button", name="Test again").click()
        expect(page.get_by_text("Today's free browser time is used up")).to_contain_text("It comes back to")
        expect(problem).to_have_count(1)
        page.get_by_role("button", name="Change").click()
        page.get_by_label("Argus may fill in forms").check()
        page.get_by_role("button", name="Run 2 tests").click()
        expect(page.get_by_text("Today's free browser time is used up")).to_be_visible()
        expect(problem).to_have_count(1)
        Sites.full = False
        # Deleting lives in the menu of the website, and the account in the settings.
        page.get_by_role("link", name="Home", exact=True).click()
        expect(page.get_by_text("75% of the credit left", exact=True)).to_be_visible()
        page.goto(f"{checker.url}/app#settings")
        expect(page.locator("#parts")).to_contain_text("8 of 10 left")
        page.goto(f"{checker.url}/app#home")
        # The home page knows what happened, and the visitor makes it their own.
        expect(page.locator("#fixes")).to_contain_text("Reply to it")
        expect(page.locator(".face-of img")).to_have_js_property("naturalWidth", 768)
        expect(page.get_by_text("3 of 5 done")).to_be_visible()
        page.locator("#path").get_by_role("button", name="Make it yours").click()
        page.locator("#workspace-name").fill("Lamp lab")
        page.get_by_text("The peacock").click()
        page.get_by_text("Plum").click()
        page.get_by_role("button", name="Save").click()
        expect(page.get_by_role("heading", name="Lamp lab")).to_be_visible()
        page.reload()
        expect(page.locator("#cover[data-figure=peacock][data-colour=plum]")).to_contain_text("Lamp lab")
        page.get_by_role("button", name="More for club.argus-check.com").click()
        page.get_by_role("menuitem", name="Rename").click()
        page.locator("#new-name").fill("The Club")
        page.get_by_role("button", name="Save name").click()
        expect(page.locator("#sites")).to_contain_text("The Club")
        page.get_by_role("button", name="More for The Club").click()
        page.get_by_role("menuitem", name="Delete website").click()
        page.get_by_role("button", name="Cancel").click()
        page.get_by_role("link", name="The Club").first.click()
        page.get_by_role("button", name="More for this website").click()
        page.get_by_role("menuitem", name="Delete website").click()
        page.get_by_role("button", name="Delete website").click()
        expect(page.get_by_text("None yet.")).to_be_visible()
        page.locator(".who").click()
        page.get_by_role("menuitem", name="Settings").click()
        expect(page.get_by_role("button", name="Delete account")).to_be_visible()
        page.get_by_role("button", name="Sign out").click()
        expect(page.get_by_role("link", name="Continue with GitHub")).to_be_visible()
        browser.close()
    assert errors == []
