"""API rules, checked without a browser."""

import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from argus_api import main
from argus_api.main import app
from argus_worker.cases import select_cases
from argus_worker import storage as limits
from argus_worker.jobs import compare, delete_evidence, purge, work_once
from argus_worker.storage import MAX_ACTIVE_PER_SESSION, MIGRATIONS, LostLease, Storage
from fastapi import Request
from fastapi.testclient import TestClient

REPORT = {
    "score": {
        "verdict": "Incomplete", "overall": None, "provisional": True, "incomplete_reasons": ["x"], "outcomes": {},
        **{k: {"count": 0, "total": 0, "percent": None} for k in ("page_coverage", "case_coverage", "pass_rate")},
    },
    "findings": [],
    "inventory": {"pages": [{"url": "/cart", "status": "loaded"}]},
    "cases": [{"case": {"key": "checkout.confirm.desktop"}, "outcome": "fail"}],
}


@pytest.fixture
def client(storage):
    with TestClient(app) as client:
        assert client.post("/v1/session").status_code == 204
        yield client


def new_run(client, **body):
    response = client.post("/v1/runs", json={"demo": "checkout"} | body)
    assert response.status_code == 202, response.text
    return response.json()["id"]


def expire(storage, run_id):
    with storage._transaction() as db:
        db.execute("update runs set lease_until = now() - interval '1 second' where id = %s", [run_id])


def sequences(text):
    return [int(line[4:]) for line in text.splitlines() if line.startswith("id: ")]


def test_session_is_required_and_private(client):
    run = new_run(client)
    paths = [("GET", ""), ("GET", "/events"), ("GET", "/artifacts"), ("GET", "/artifacts/report.json"),
             ("DELETE", "/artifacts"), ("POST", "/cancel"), ("POST", "/retest")]
    body = {"json": {"case_keys": ["a"]}}
    owner, stranger = dict(client.cookies), client
    client.cookies.clear()
    for method, path in paths:
        extra = body if path == "/retest" else {}
        assert stranger.request(method, f"/v1/runs/{run}{path}", **extra).status_code == 401
    assert stranger.post("/v1/runs", json={"demo": "checkout"}).status_code == 401
    cookie = stranger.post("/v1/session").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie
    for method, path in paths:
        extra = body if path == "/retest" else {}
        assert stranger.request(method, f"/v1/runs/{run}{path}", **extra).status_code == 404
    client.cookies.clear()
    client.cookies.update(owner)
    assert client.get(f"/v1/runs/{run}").json()["cancel_requested"] is False


def test_tokens_are_stored_only_as_hashes(client, storage):
    token = client.cookies["argus_session"]
    with storage._transaction() as db:
        assert token not in str(db.execute("select * from sessions").fetchall())


def test_only_demos_can_be_requested(client):
    for body in ({"demo": "http://example.com"}, {"demo": "checkout", "url": "http://example.com"},
                 {"demo": "checkout", "page_targets": 51}, {}):
        assert client.post("/v1/runs", json=body).status_code == 422


def test_idempotency_key(client):
    key = {"Idempotency-Key": "k1"}
    first = client.post("/v1/runs", json={"demo": "checkout"}, headers=key).json()
    assert client.post("/v1/runs", json={"demo": "checkout"}, headers=key).json()["id"] == first["id"]
    assert client.post("/v1/runs", json={"demo": "catalog"}, headers=key).status_code == 409


def test_concurrent_requests_respect_the_quota(client):
    with ThreadPoolExecutor(6) as pool:
        codes = list(pool.map(lambda _: client.post("/v1/runs", json={"demo": "repaired"}).status_code, range(6)))
    assert sorted(codes) == [202] * MAX_ACTIVE_PER_SESSION + [429] * (6 - MAX_ACTIVE_PER_SESSION)


def test_clearing_cookies_does_not_reset_the_limits(client, monkeypatch):
    monkeypatch.setattr(limits, "MAX_ACTIVE_PER_VISITOR", 3)
    monkeypatch.setattr(limits, "MAX_SESSIONS_PER_VISITOR", 3)
    new_run(client), new_run(client)
    client.cookies.clear()
    assert client.post("/v1/session").status_code == 204
    new_run(client)
    refused = client.post("/v1/runs", json={"demo": "checkout"})
    assert refused.status_code == 429 and "network" in refused.json()["detail"]
    client.cookies.clear()
    assert client.post("/v1/session").status_code == 204
    assert client.post("/v1/session").status_code == 204  # The session is kept, so this costs nothing
    client.cookies.clear()
    assert client.post("/v1/session").status_code == 429
    other = TestClient(app, client=("203.0.113.9", 1))
    with other:
        assert other.post("/v1/session").status_code == 204
        new_run(other)


@pytest.mark.parametrize("name", ["MAX_DAILY", "MAX_DAILY_PER_VISITOR"])
def test_finished_runs_count_towards_the_day(client, storage, monkeypatch, name):
    storage.cancel(new_run(client))
    monkeypatch.setattr(limits, name, 1)
    assert client.post("/v1/runs", json={"demo": "checkout"}).status_code == 429
    with storage._transaction() as db:
        db.execute("update runs set created_at = now() - interval '25 hours'")
    new_run(client)


def test_one_customer_is_one_visitor(client):
    def visitor(address):
        return main.get_visitor(Request({"type": "http", "client": (address, 1)}))

    assert visitor("2001:db8:1:2::1") == visitor("2001:db8:1:2:ffff::9") != visitor("2001:db8:1:3::1")
    assert visitor("::ffff:203.0.113.9") == visitor("203.0.113.9") != visitor("203.0.113.8")


def test_live_views_are_limited_and_released(client, storage, monkeypatch):
    run = new_run(client)
    storage.cancel(run)
    for _ in range(3):  # Each ends, so none of them stays counted
        assert client.get(f"/v1/runs/{run}/events").status_code == 200
    assert not main.streams
    monkeypatch.setattr(main, "MAX_STREAMS_PER_SESSION", 0)
    assert client.get(f"/v1/runs/{run}/events").status_code == 429


def test_cancelling_a_queued_run_is_idempotent(client, storage):
    run = new_run(client)
    for _ in range(2):
        body = client.post(f"/v1/runs/{run}/cancel").json()
        assert (body["status"], body["completion_reason"], body["summary"]) == ("failed", "cancelled", None)
    assert storage.claim() is None
    stream = client.get(f"/v1/runs/{run}/events")
    assert stream.headers["content-type"].startswith("text/event-stream")
    assert sequences(stream.text) == [1, 2, 3] and stream.text.count("event: run.finished") == 1
    assert client.post(f"/v1/runs/{run}/retest", json={"case_keys": ["a"]}).status_code == 409


def test_events_replay_after_the_last_seen_one(client):
    run = new_run(client)
    client.post(f"/v1/runs/{run}/cancel")
    url = f"/v1/runs/{run}/events"
    assert sequences(client.get(url, headers={"Last-Event-ID": "1"}).text) == [2, 3]
    assert sequences(client.get(url, headers={"Last-Event-ID": "3"}).text) == []
    assert client.get(url, headers={"Last-Event-ID": "nope"}).status_code == 422


def test_list_shows_only_this_sessions_runs(client, storage, tmp_path):
    first, second = new_run(client), new_run(client, demo="catalog")
    claimed = storage.claim()
    storage.checkpoint(claimed["id"], claimed["lease_token"], REPORT)
    runs = client.get("/v1/runs").json()
    assert [r["id"] for r in runs] == [second, first]
    assert [r["verdict"] for r in runs] == [None, None]  # A fallback report is not a result
    expire(storage, first)
    assert work_once(storage, tmp_path)
    assert [r["verdict"] for r in client.get("/v1/runs").json()] == [None, "Incomplete"]
    client.cookies.clear()
    assert client.get("/v1/runs").status_code == 401
    client.post("/v1/session")
    assert client.get("/v1/runs").json() == []


def test_each_run_is_claimed_once(client, storage):
    runs = {new_run(client), new_run(client)}
    with ThreadPoolExecutor(5) as pool:
        claimed = [r for r in pool.map(lambda _: storage.claim(), range(5)) if r]
    assert sorted(str(r["id"]) for r in claimed) == sorted(runs)


def test_lost_worker_is_reported_and_locked_out(client, storage, tmp_path):
    saved, unsaved = new_run(client), new_run(client)
    old = {str(r["id"]): r for r in (storage.claim(), storage.claim())}
    storage.checkpoint(old[saved]["id"], old[saved]["lease_token"], REPORT)
    assert client.get(f"/v1/runs/{saved}").json()["summary"] is None  # Not published yet
    for run in (saved, unsaved):
        expire(storage, run)
        assert work_once(storage, tmp_path)
    states = [client.get(f"/v1/runs/{r}").json() for r in (saved, unsaved)]
    assert [(s["status"], s["completion_reason"]) for s in states] == [
        ("completed", "worker_lost"), ("failed", "worker_lost")]
    assert states[0]["summary"]["verdict"] == "Incomplete" and states[1]["summary"] is None
    stale = old[saved]
    for write in (
        lambda: storage.renew(stale["id"], stale["lease_token"]),
        lambda: storage.emit(stale["id"], stale["lease_token"], "x", {}),
        lambda: storage.finish(stale["id"], stale["lease_token"], REPORT, "finished"),
    ):
        with pytest.raises(LostLease):
            write()


def finished(client, storage, tmp_path):
    run = new_run(client)
    claimed = storage.claim()
    storage.checkpoint(claimed["id"], claimed["lease_token"], REPORT)
    expire(storage, run)
    work_once(storage, tmp_path)
    return run


def test_artifacts_are_listed_downloaded_and_expire(client, storage, tmp_path):
    run = finished(client, storage, tmp_path)
    (tmp_path / "secret.json").write_text("{}")
    url = f"/v1/runs/{run}/artifacts"
    [artifact] = client.get(url).json()
    response = client.get(f"{url}/{artifact['name']}")
    assert len(response.content) == artifact["size"] and response.json()["run_id"] == run
    assert response.headers["x-content-type-options"] == "nosniff"
    for name in ("../secret.json", "..%2Fsecret.json", "%2e%2e/secret.json", "missing.png"):
        assert client.get(f"{url}/{name}").status_code == 404
    with storage._transaction() as db:
        db.execute("update artifacts set expires_at = now()")
    assert client.get(url).json() == [] and client.get(f"{url}/report.json").status_code == 404
    purge(storage, tmp_path)
    assert not (tmp_path / run / "report.json").exists() and storage.expired_artifacts() == []


def test_owner_deletes_evidence_early(client, storage, tmp_path, monkeypatch):
    observed = REPORT | {"cases": [REPORT["cases"][0] | {"attempts": [{"alerts": ["seen on the page"]}]}]}
    monkeypatch.setitem(globals(), "REPORT", observed)
    run, other = finished(client, storage, tmp_path), finished(client, storage, tmp_path)
    url = f"/v1/runs/{run}/artifacts"
    before = client.get(f"/v1/runs/{run}").json()
    for _ in range(2):  # Asking twice is harmless
        assert client.delete(url).status_code == 204
    assert client.get(url).json() == [] and client.get(f"{url}/report.json").status_code == 404
    assert not (tmp_path / run).exists() and storage.expired_artifacts() == []
    with storage._transaction() as db:
        kept = db.execute("select id::text, report::text from runs").fetchall()
    assert {r["id"] for r in kept if "seen on the page" in r["report"]} == {other}
    assert client.get(f"/v1/runs/{run}").json() == before  # The verdict stays
    assert len(client.get(f"/v1/runs/{other}/artifacts").json()) == 1 and (tmp_path / other).exists()
    body = {"case_keys": ["checkout.confirm.desktop"]}
    assert client.post(f"/v1/runs/{run}/retest", json=body).status_code == 202


def test_cleanup_drops_the_step_details_of_old_runs(client, storage, tmp_path, monkeypatch):
    case = REPORT["cases"][0]
    cases = [case | {"case": {"key": key}, "attempts": [{"alerts": ["seen on the page"]}]} for key in ("b", "a", "c")]
    monkeypatch.setitem(globals(), "REPORT", REPORT | {"cases": cases})
    old, recent = finished(client, storage, tmp_path), finished(client, storage, tmp_path)
    with storage._transaction() as db:
        db.execute("update runs set finished_at = now() - interval '7 days' where id = %s", [old])
        db.execute("update runs set finished_at = now() - interval '6 days 23 hours' where id = %s", [recent])
        db.execute("delete from artifacts where run_id = %s", [old])  # An earlier cleanup took its files
    before = client.get(f"/v1/runs/{old}").json()
    expected = {old: storage.get_run(old)["report"], recent: storage.get_run(recent)["report"]}
    for item in expected[old]["cases"]:
        item["attempts"] = []
    for _ in range(2):
        purge(storage, tmp_path)
        assert {run: storage.get_run(run)["report"] for run in (old, recent)} == expected  # Nothing else changed
    assert client.get(f"/v1/runs/{old}").json() == before


def test_evidence_of_an_active_run_cannot_be_deleted(client, storage):
    run = new_run(client)
    assert client.delete(f"/v1/runs/{run}/artifacts").status_code == 409
    storage.claim()
    assert client.delete(f"/v1/runs/{run}/artifacts").status_code == 409


def test_a_file_that_cannot_be_removed_is_hidden_and_retried(client, storage, tmp_path, monkeypatch):
    run = finished(client, storage, tmp_path)
    with monkeypatch.context() as locked:
        locked.setattr("argus_worker.jobs.shutil.rmtree", lambda *_a, **_k: None)
        locked.setattr("pathlib.Path.unlink", lambda *_a, **_k: (_ for _ in ()).throw(PermissionError()))
        delete_evidence(storage, tmp_path, run)
        assert client.get(f"/v1/runs/{run}/artifacts").json() == []
        purge(storage, tmp_path)
        assert len(storage.expired_artifacts()) == 1  # Still remembered
    purge(storage, tmp_path)
    assert not (tmp_path / run / "report.json").exists() and storage.expired_artifacts() == []


def test_retest_accepts_only_cases_of_the_run(client, storage, tmp_path):
    run = finished(client, storage, tmp_path)
    url = f"/v1/runs/{run}/retest"
    assert client.post(url, json={"case_keys": ["nope"]}).status_code == 422
    assert client.post(url, json={"case_keys": []}).status_code == 422
    child = client.post(url, json={"case_keys": ["checkout.confirm.desktop"], "demo": "repaired"}).json()
    assert (child["parent_id"], child["demo"], child["status"]) == (run, "repaired", "queued")


def test_changes_between_runs():
    def report(*outcomes):
        return {"cases": [{"case": {"key": str(i)}, "outcome": o} for i, o in enumerate(outcomes)]}

    before = report("fail", "fail", "pass", "pass", "fail", "blocked")
    after = report("pass", "fail", "fail", "pass", "error", "pass")
    assert [c["change"] for c in compare(before, after)] == [
        "resolved", "persistent", "new", "unchanged", "unverified", "unverified"]
    # A failure that was not checked again is never called resolved.
    assert compare(report("pass", "fail"), report("pass"), include_missing=True)[1] == {
        "case": "1", "before": "fail", "after": None, "change": "unverified"}
    assert compare(report(), report("fail"), include_missing=True)[0]["change"] == "unverified"


def test_only_equal_scopes_are_compared(client, storage, tmp_path):
    def get(run, earlier):
        return client.get(f"/v1/runs/{run}/comparison", params={"earlier": earlier})

    first, second = finished(client, storage, tmp_path), finished(client, storage, tmp_path)
    assert get(second, first).json() == [
        {"case": "checkout.confirm.desktop", "before": "fail", "after": "fail", "change": "persistent"}]
    assert get(first, second).status_code == get(first, first).status_code == 409  # Not earlier
    assert get(second, uuid4()).status_code == 404
    waiting = new_run(client)
    assert get(waiting, first).status_code == 409
    client.post(f"/v1/runs/{waiting}/cancel")
    with storage._transaction() as db:
        db.execute("update runs set page_targets = 4 where id = %s", [first])
    assert get(second, first).status_code == 409
    with storage._transaction() as db:
        db.execute("update runs set page_targets = 50, parent_id = %s where id = %s", [second, first])
    assert get(second, first).status_code == 409
    client.cookies.clear()
    client.post("/v1/session")
    own = finished(client, storage, tmp_path)
    assert get(own, second).status_code == 404  # Someone else's run


def test_retest_rebuilds_cases_from_the_parent_inventory():
    report = {"inventory": {"pages": [{"url": "/shipping", "status": "unreachable"}, {"url": "/", "status": "loaded"}]}}
    keys = ["loads:/shipping:mobile", "fits:/:mobile"]
    assert [c.key for c in select_cases(report, keys)] == keys


def test_migrations_run_once(storage, database):
    with Storage(database) as again, again._transaction() as db:
        applied = [r["name"] for r in db.execute("select name from migrations order by name")]
    assert applied == sorted(path.name for path in MIGRATIONS.glob("*.sql"))


def test_unknown_run_is_not_found(client):
    assert client.get(f"/v1/runs/{uuid4()}").status_code == 404
    assert client.get("/health").json() == {"status": "ok"}
    assert json.loads(client.get("/openapi.json").text)["info"]["title"] == "Argus"
