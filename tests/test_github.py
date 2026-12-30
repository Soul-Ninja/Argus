"""The read-only GitHub connection, against a stand-in for GitHub."""

import pytest
from argus_api.main import app
from argus_worker.jobs import work_once
from argus_worker.routes import find_routes, locate, match_route
from fastapi.testclient import TestClient

from fake_github import SHA, FakeGitHub

ROUTES = ["/", "/about", "/old", "/blog/[slug]", "/blog/new", "/docs/[...path]", "/help/[[...path]]"]


@pytest.fixture
def github(monkeypatch, tmp_path):
    return FakeGitHub(monkeypatch, tmp_path)


@pytest.fixture
def client(storage):
    with TestClient(app, follow_redirects=False) as client:
        client.post("/v1/session")
        yield client


def connect(client, github, code="good"):
    state = github.sign_in(client.post("/v1/github/connect").json()["url"])
    return client.get("/v1/github/finish", params={"code": code, "state": state}).headers["location"], state


def start(client, storage, **repository):
    origin = client.post("/v1/origins", json={"address": "shop.argus-check.com"}).json()
    with storage._transaction() as db:
        db.execute("update origins set verified_at = now(), method = 'dns'")
        db.execute("update runs set status = 'failed', finished_at = now() where finished_at is null")
    body = {"repository": {"name": "me/shop"} | repository} if repository is not None else {}
    return client.post(f"/v1/origins/{origin['id']}/runs", json=body)


@pytest.mark.parametrize("file, route", [
    ("app/page.tsx", "/"), ("src/app/(shop)/cart/page.jsx", "/cart"), ("app/@modal/login/page.tsx", "/login"),
    ("app/blog/[slug]/page.mdx", "/blog/[slug]"), ("app/docs/[...path]/page.ts", "/docs/[...path]"),
    ("app/_parts/x/page.tsx", None), ("app/feed/(..)photo/page.tsx", None), ("app/api/x/route.ts", None),
    ("app/about/layout.tsx", None), ("app/a b/page.tsx", None), ("app/%2e%2e/page.tsx", None),
    ("pages/index.tsx", "/"), ("pages/blog/index.js", "/blog"), ("src/pages/blog/[id].tsx", "/blog/[id]"),
    ("pages/_app.tsx", None), ("pages/api/hello.ts", None), ("pages/404.tsx", None), ("lib/app/page.tsx", None),
])
def test_routes_come_from_file_names(file, route):
    assert find_routes(["next.config.js", file]) == ([{"route": route, "file": file}] if route else [])


def test_the_app_folder_must_be_clear():
    files = ["web/next.config.mjs", "web/app/page.tsx", "docs/next.config.js", "docs/app/guide/page.tsx"]
    with pytest.raises(ValueError, match="docs, web"):
        find_routes(files)
    assert find_routes(files, "docs") == [{"route": "/guide", "file": "docs/app/guide/page.tsx"}]
    assert find_routes(files[:2])[0]["file"] == "web/app/page.tsx"
    with pytest.raises(ValueError, match="No Next.js app"):
        find_routes(["app/page.tsx"])


@pytest.mark.parametrize("page, route", [
    ("/", "/"), ("/about?x=1", "/about"), ("/blog/hi", "/blog/[slug]"), ("/blog/new", "/blog/new"), ("/blog/a/b", None),
    ("/docs/a/b", "/docs/[...path]"), ("/docs", None), ("/help", "/help/[[...path]]"), ("/help/a", "/help/[[...path]]"),
    ("/abouts", None),
])
def test_pages_match_the_most_specific_route(page, route):
    assert match_route(page, ROUTES) == route


def test_a_different_version_is_visible():
    repository = {"name": "me/shop", "commit": SHA, "problem": None, "routes": [
        {"route": r, "file": f"app{r}/page.tsx"} for r in ("/about", "/old")]}
    pages = [{"url": "/about", "status": "loaded"}, {"url": "/extra", "status": "loaded"},
             {"url": "/old", "status": "not_deployed"}]
    code = locate(repository, {"inventory": {"pages": pages}})
    assert code["pages"] == [{"page": "/about", "route": "/about", "file": "app/about/page.tsx"}]
    assert (code["missing"], code["unmatched"]) == (["/old"], ["/extra"])


def test_nothing_is_offered_without_settings(client):
    assert client.get("/v1/github").json() == {
        "configured": False, "connected": False, "repositories": [], "install_url": None}
    assert client.post("/v1/github/connect").status_code == 503


def test_connect_start_and_disconnect(client, storage, github):
    assert start(client, storage, name="me/shop").status_code == 409  # Not connected yet
    assert connect(client, github)[0] == "/sites?github=connected"
    seen = client.get("/v1/github").json()
    assert seen["connected"] and len(seen["repositories"]) == 101 and "me/shop" in seen["repositories"]
    assert start(client, storage, name="someone/else").status_code == 409
    assert start(client, storage, ref="gone").status_code == 422
    assert start(client, storage, ref="../../x").status_code == 422

    run = start(client, storage, ref="feature/x").json()["id"]
    kept = storage.get_run(run)["repository"]
    assert (kept["name"], kept["commit"], kept["problem"]) == ("me/shop", SHA, None)
    assert {"route": "/blog/[slug]", "file": "app/blog/[slug]/page.tsx"} in kept["routes"]
    with storage._transaction() as db:
        saved = str(db.execute("select * from sessions").fetchall()) + str(db.execute("select * from runs").fetchall())
    assert not [secret for secret in ("'user'", "'repo'", "hidden", "PRIVATE") if secret in saved]
    assert {method for method, path in github.calls if path.startswith("/repos/")} == {"GET"}

    assert client.delete("/v1/github").status_code == 204
    assert storage.get_run(run)["repository"] is None
    assert not client.get("/v1/github").json()["connected"]
    assert start(client, storage).status_code == 409


def test_sign_in_belongs_to_one_browser_and_works_once(client, github):
    assert connect(client, github, code="stolen")[0] == "/sites?github=failed"
    location, state = connect(client, github)
    assert location == "/sites?github=connected"
    calls = len(github.calls)
    replay = client.get("/v1/github/finish", params={"code": "good", "state": state})
    assert replay.headers["location"] == "/sites?github=failed"
    # Someone else's sign-in link must not connect their repositories to this browser.
    theirs = github.sign_in(client.post("/v1/github/connect").json()["url"])
    client.cookies.clear()
    client.post("/v1/session")
    crossed = client.get("/v1/github/finish", params={"code": "good", "state": theirs})
    assert crossed.headers["location"] == "/sites?github=failed" and len(github.calls) == calls
    assert not client.get("/v1/github").json()["connected"]
    page = client.get("/v1/github/callback", params={"code": '"><script>', "state": "x"})
    assert "<script" not in page.text and page.headers["referrer-policy"] == "no-referrer"


@pytest.mark.parametrize("trouble, problem", [
    ("permission", "no longer read"), ("outage", "didn't answer"), ("other framework", "No Next.js app"),
    ("huge", "too large"),
])
def test_the_site_is_still_tested_when_github_fails(client, storage, github, tmp_path, trouble, problem):
    connect(client, github)
    if trouble == "permission":
        github.readable = False
    elif trouble == "outage":
        github.broken = True
    elif trouble == "huge":
        github.truncated = True
    else:
        github.files = ["main.py"]
    run = start(client, storage, name="me/shop").json()["id"]

    def perform(job, folder, monitor):
        assert "me/shop" not in str(job) and bool(job["routes"]) is (trouble == "huge")
        ratio = {"count": 1, "total": 1, "percent": 100.0}
        return {"score": {"verdict": "Incomplete", "overall": None, "provisional": True, "incomplete_reasons": [],
                          "outcomes": {}, "page_coverage": ratio, "case_coverage": ratio, "pass_rate": ratio},
                "interrupted": None, "findings": [], "cases": [], "specs": [],
                "inventory": {"pages": [{"url": "/about", "status": "loaded", "reason": None}], "skipped": {}, "templates": []}}

    assert work_once(storage, tmp_path, perform)
    code = client.get(f"/v1/runs/{run}").json()["summary"]["code"]
    assert problem in code["problem"]
    html = (tmp_path / run / "report.html").read_text(encoding="utf-8")
    assert "The browser did not confirm them" in html and "Likely code locations" in html
    assert ("app/about/page.tsx" in html) is (trouble == "huge")
    client.delete("/v1/github")
    assert client.get(f"/v1/runs/{run}").json()["summary"]["code"] is None
