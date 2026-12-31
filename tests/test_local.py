"""The command that tests a site on this machine."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from argus_worker import local
from argus_worker.local import SettingsError, main, read_settings
from demo_store import DemoStore

ROOT = Path(__file__).parents[1]
BASE = "http://127.0.0.1:3000"
SEARCH = {"name": "Search works", "open": "/search", "see": "Results"}
PAGE = """<!doctype html><html lang="en"><head><title>Shop</title><meta name="viewport" content="width=device-width">
<style>button,a{font:16px sans-serif;margin:8px}</style></head><body><h1>Shop</h1>%s</body></html>"""
TWINS = "<button>Add</button><button>Add</button>"
REVEAL = """<p hidden>Saved</p><p id="b" hidden>Saved</p><button onclick="b.hidden=false">Save</button>"""


@pytest.fixture
def site():
    """A site made of the pages a test puts in. A page that starts with > redirects."""
    pages: dict[str, str] = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            body = pages.get(self.path)
            if body and body.startswith(">"):
                self.send_response(302)
                self.send_header("Location", body[1:])
                self.send_header("Content-Length", "0")
                return self.end_headers()
            content = (PAGE % body if body else "missing").encode()
            self.send_response(200 if body else 404)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    pages["url"] = f"http://localhost:{server.server_port}"
    yield pages
    server.shutdown()
    server.server_close()


@pytest.fixture
def api():
    """A server on another port, as many sites have. It notes the requests it got."""
    calls: list[str] = []

    class Handler(BaseHTTPRequestHandler):
        def answer(self):
            calls.append(f"{self.command} {self.path}")
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            content = b"Desk Lamp" if self.command == "GET" else b"Saved"
            self.send_response(204 if self.command == "OPTIONS" else 200)
            for name, value in (("Origin", "*"), ("Headers", "*"), ("Methods", "*")):
                self.send_header(f"Access-Control-Allow-{name}", value)
            self.send_header("Content-Length", "0" if self.command == "OPTIONS" else str(len(content)))
            self.end_headers()
            if self.command != "OPTIONS":
                self.wfile.write(content)

        do_GET = do_POST = do_OPTIONS = answer

        def log_message(self, *_args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}", calls
    server.shutdown()
    server.server_close()


def run(tmp_path, url, *expect, **more):
    settings = tmp_path / "argus.json"
    settings.write_text(json.dumps({"expect": list(expect)} | more), encoding="utf-8")
    code = main([url, "--settings", str(settings), "--out", str(tmp_path / "out"), "--page-targets", "2", "--wait", "5"])
    return code, json.loads((tmp_path / "out/report.json").read_text(encoding="utf-8"))


def outcomes(report):
    return {c["case"]["key"]: (c["outcome"], c["reason"]) for c in report["cases"] if c["case"]["key"].startswith("expect:")}


@pytest.mark.parametrize("settings, message", [
    ("{", "not valid JSON"),
    ("[]", "must be a JSON object"),
    ({"expects": []}, "unknown setting: expects"),
    ({"expect": {}}, "expect must be a list"),
    ({"expect": [{"name": "x", "open": "/"}]}, "Expectation 1 needs see"),
    ({"expect": [SEARCH | {"see": " "}]}, "see must be a text"),
    ({"expect": [SEARCH | {"open": "https://example.com/"}]}, "open must be a page of the site"),
    ({"expect": [SEARCH | {"open": "//example.com/"}]}, "open must be a page of the site"),
    ({"expect": [SEARCH | {"on": ["tablet"]}]}, "desktop and mobile"),
    ({"expect": [SEARCH | {"steps": [{"press": "x"}]}]}, "step 1 has an unknown setting: press"),
    ({"expect": [SEARCH | {"steps": [{"fill": "Name"}]}]}, "step 1 needs with"),
    ({"expect": [SEARCH | {"steps": [{"click": "x", "role": "body"}]}]}, "role can be"),
    ({"expect": [SEARCH, SEARCH]}, "same name"),
    ({"asset_hosts": ["https://cdn.example.com"]}, "host names"),
    ({"asset_hosts": ["a.example, EXCLUDE *"]}, "host names"),
    ({"ignore_hosts": ["*.example.com/x"]}, "ignore_hosts takes"),
    ({"apis": ["http://api.example.com"]}, "on this machine"),
    ({"apis": ["https://127.0.0.1:4000"]}, "on this machine"),
    ({"apis": ["http://127.0.0.1:4000/v1"]}, "on this machine"),
    ({"apis": [4000]}, "on this machine"),
    ({"allow_page_writes": "yes"}, "true or false"),
])
def test_mistakes_in_the_settings_are_explained(settings, message):
    with pytest.raises(SettingsError, match=message):
        read_settings(settings if isinstance(settings, str) else json.dumps(settings), BASE)


def test_an_expectation_covers_both_screens_unless_told_otherwise():
    settings = read_settings(json.dumps({
        "asset_hosts": ["cdn.example.com"], "expect": [SEARCH, SEARCH | {"name": "Menu", "on": ["mobile"]}]}), BASE)
    assert [c.key for c in settings.target.journeys] == [
        "expect:Search works:desktop", "expect:Search works:mobile", "expect:Menu:mobile"]
    assert settings.asset_hosts == ["cdn.example.com"]


@pytest.mark.parametrize("url", ["https://example.com", "http://example.com", "http://127.0.0.1:80/shop", "http://localhost.example.com",
                                 "http://me@localhost:3000", "http://localhost:99999"])
def test_only_this_machine_can_be_tested(url, capsys):
    with pytest.raises(SystemExit):
        main([url])
    assert "on this machine" in capsys.readouterr().err


def test_a_site_that_never_answers_is_not_a_failure(tmp_path, capsys):
    assert main(["http://127.0.0.1:9", "--out", str(tmp_path / "out"), "--wait", "0"]) == 2
    assert "Nothing answered" in capsys.readouterr().out


def test_a_crash_of_argus_is_not_a_problem_of_the_site(site, tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(local, "explore", lambda *_args, **_kw: 1 / 0)
    site["/"] = "<p>Fine</p>"
    assert main([site["url"], "--out", str(tmp_path / "out")]) == 3
    assert "Argus itself failed" in capsys.readouterr().out


def test_the_sample_store_is_caught_only_when_it_is_broken(tmp_path, monkeypatch):
    settings = json.loads((ROOT / "fixtures/demo_store/argus.json").read_text(encoding="utf-8"))["expect"]
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    for fault, code in ((None, 0), ("checkout", 1)):
        folder = tmp_path / str(fault)
        folder.mkdir()
        with DemoStore(fault=fault) as store:
            got, report = run(folder, store.url, *settings)
        assert got == code, report["findings"]
        assert "Order confirmed" in (folder / "out/report.html").read_text(encoding="utf-8")
    [finding] = report["findings"]
    assert "POST /api/checkout 500" in finding["symptom"]
    assert "shopper@example.test" not in json.dumps(report)
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert "found no problems" in summary and "confirmed 1 problem" in summary and "\n\n" not in summary


def test_unclear_steps_are_never_called_failures(site, tmp_path):
    site["/"] = TWINS + REVEAL
    code, report = run(
        tmp_path, site["url"],
        {"name": "twins", "open": "/", "steps": [{"click": "Add"}], "see": "Shop", "on": ["desktop"]},
        {"name": "renamed", "open": "/", "steps": [{"click": "Gone"}], "see": "Shop", "on": ["desktop"]},
        {"name": "hidden twin", "open": "/", "steps": [{"click": "Save"}], "see": "Saved", "on": ["desktop"]},
    )
    seen = outcomes(report)
    assert seen["expect:twins:desktop"] == ("inconclusive", 'More than one match for: Click button "Add"')
    assert seen["expect:renamed:desktop"][0] == "inconclusive"
    assert seen["expect:hidden twin:desktop"][0] == "pass"
    assert report["findings"] == [] and code == 2


def test_an_expectation_may_start_at_a_redirect(site, tmp_path):
    site["/"], site["/start"] = "<p>Hello</p>", ">/"
    code, report = run(tmp_path, site["url"], {"name": "hello", "open": "/start", "see": "Hello"})
    assert code == 0 and {o for o, _ in outcomes(report).values()} == {"pass"}


CALLS = """<p id="list"></p><p id="note"></p><button onclick="send('note')">Save</button><script>
const show = (id) => (r) => r.text().then((t) => { document.getElementById(id).textContent = t; });
const send = (id) => fetch("%s/items", {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"}).then(show(id));
fetch("%s/items").then(show("list"));%s</script>"""


def test_a_separate_api_is_used_only_when_it_is_listed(site, api, tmp_path):
    address, calls = api
    site["/"] = CALLS % (address, address, "")
    listed = {"name": "list", "open": "/", "see": "Desk Lamp", "on": ["desktop"]}
    saved = {"name": "save", "open": "/", "steps": [{"click": "Save"}], "see": "Saved", "on": ["desktop"]}
    for name, more in (("without", {}), ("with", {"apis": [address]})):
        (tmp_path / name).mkdir()
        code, report = run(tmp_path / name, site["url"], listed, saved, **more)
        seen = {key: outcome for key, (outcome, _) in outcomes(report).items()}
        if more:
            assert code == 0 and set(seen.values()) == {"pass"}, report["findings"]
            assert "POST /items" in calls and "GET /items" in calls
        else:
            assert code == 2 and set(seen.values()) == {"blocked"}
            assert not any("/items" in call for call in calls)


def test_a_page_writes_by_itself_only_when_allowed(site, api, tmp_path, capsys):
    address, calls = api
    site["/"] = CALLS % (address, address, "send('note').catch(() => {});")
    for allowed in (False, True):
        folder = tmp_path / str(allowed)
        folder.mkdir()
        run(folder, site["url"], apis=[address], allow_page_writes=allowed)
        assert "GET /items" in calls and ("POST /items" in calls) is allowed
        assert ("- refused: POST 127.0.0.1/items (writes are not approved)" in capsys.readouterr().out) is not allowed


def test_analytics_can_be_ignored_so_a_real_fault_counts(site, tmp_path, capsys):
    site["/"] = """<div style="width:500px">wide</div><script src="https://stats.example.com/a.js"></script>"""
    for ignored in ([], ["stats.example.com"]):
        folder = tmp_path / str(len(ignored))
        folder.mkdir()
        code, report = run(folder, site["url"], ignore_hosts=ignored)
        said = capsys.readouterr().out
        if ignored:
            assert code == 1 and "refused" not in said
            assert [f["case_keys"] for f in report["findings"]] == [["fits:/:mobile"]]
            assert "a.js" not in report["findings"][0]["symptom"]
        else:
            assert code == 0 and "but 1 check gave no clear result" in said and "refused: GET stats.example.com/a.js" in said


def test_a_shared_footer_that_is_too_wide_is_one_problem(site, tmp_path):
    footer = '<footer style="width:500px">Follow us</footer>'
    site["/"], site["/about"] = '<a href="/about">About</a>' + footer, "<p>About us</p>" + footer
    code = main([site["url"], "--out", str(tmp_path / "out"), "--page-targets", "4"])
    [finding] = json.loads((tmp_path / "out/report.json").read_text(encoding="utf-8"))["findings"]
    assert code == 1 and finding["case_keys"] == ["fits:/:mobile", "fits:/about:mobile"]


def test_page_text_cannot_leave_its_place(site, tmp_path, monkeypatch, capsys):
    trick = "<div role=alert>one<br><br>::error::two ![x](https://example.com/x) &lt;img src=x&gt;</div>"
    site["/"] = trick
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setattr(local, "SEE_MS", 300)
    code, _ = run(tmp_path, site["url"], {"name": "x", "open": "/", "see": "Never"})
    summary = (tmp_path / "summary.md").read_text(encoding="utf-8")
    assert code == 1 and "::error::two" in summary
    assert "<img" not in summary and "\n" not in summary.rstrip("\n")
    assert not any(line.startswith("::") for line in capsys.readouterr().out.splitlines())
