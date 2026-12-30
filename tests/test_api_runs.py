"""Real runs through a live server, the job queue and a browser."""

import hashlib
import json
import subprocess
import sys
import time

import httpx2
import pytest
from argus_worker import container
from argus_worker.jobs import work_once


@pytest.fixture
def client(api_url):
    with httpx2.Client(base_url=api_url, timeout=60) as client:
        client.post("/v1/session")
        yield client


def new_run(client, demo, targets=4):
    return client.post("/v1/runs", json={"demo": demo, "page_targets": targets}).json()["id"]


def html_report(client, run):
    response = client.get(f"/v1/runs/{run}/artifacts/report.html")
    assert response.headers["content-disposition"].startswith("attachment")
    return response.text


def follow(client, run, after=0):
    with client.stream("GET", f"/v1/runs/{run}/events", headers={"Last-Event-ID": str(after)}) as response:
        for line in response.iter_lines():
            if line.startswith("data: "):
                yield json.loads(line[6:])


def test_run_reconnect_download_and_retest(client, worker):
    run = new_run(client, "checkout")
    worker()
    seen = []
    for event in follow(client, run):  # Watch live, then drop the connection mid-run
        seen.append(event)
        if event["kind"] == "case.finished":
            break
    assert client.get(f"/v1/runs/{run}").json()["status"] == "testing"
    shot = seen[-1]["payload"]["evidence"][0]
    assert client.get(f"/v1/runs/{run}/artifacts/{shot}").content.startswith(b"\x89PNG")
    seen += follow(client, run, after=seen[-1]["sequence"])
    assert [e["sequence"] for e in seen] == list(range(1, len(seen) + 1))
    assert seen[-1]["kind"] == "run.finished" and seen[-1]["payload"]["verdict"] == "Release blocked"
    assert "shopper@" not in json.dumps(seen)

    body = client.get(f"/v1/runs/{run}").json()
    assert (body["status"], body["completion_reason"]) == ("completed", "limit_reached")
    [finding] = body["summary"]["findings"]
    artifacts = {a["name"]: a for a in client.get(f"/v1/runs/{run}/artifacts").json()}
    assert sum(name.startswith("specs/") for name in artifacts) == 2
    for name, artifact in artifacts.items():
        content = client.get(f"/v1/runs/{run}/artifacts/{name}").content
        assert hashlib.sha256(content).hexdigest() == artifact["sha256"]

    before = client.get(f"/v1/runs/{run}/artifacts/report.json").content
    child = client.post(
        f"/v1/runs/{run}/retest", json={"case_keys": finding["case_keys"], "demo": "repaired"}).json()["id"]
    worker()
    assert list(follow(client, child))[-1]["kind"] == "run.finished"
    summary = client.get(f"/v1/runs/{child}").json()["summary"]
    assert {c["change"] for c in summary["comparison"]} == {"resolved"} and len(summary["comparison"]) == 2
    assert summary["verdict"] == "Incomplete"  # Two passing cases cannot certify the site
    assert client.get(f"/v1/runs/{run}/artifacts/report.json").content == before
    assert "Release blocked" in html_report(client, run) and "shopper@" not in html_report(client, run)
    assert "Resolved" in html_report(client, child)


def test_cancel_keeps_partial_results(client, worker):
    run = new_run(client, "repaired")
    worker()
    for event in follow(client, run):
        if event["kind"] == "case.finished":
            client.post(f"/v1/runs/{run}/cancel")
            break
    assert list(follow(client, run))[-1]["kind"] == "run.finished"
    body = client.get(f"/v1/runs/{run}").json()
    assert (body["status"], body["completion_reason"]) == ("completed", "cancelled")
    outcomes = body["summary"]["outcomes"]
    assert outcomes["pass"] >= 1 and outcomes["blocked"] >= 1 and outcomes["fail"] == outcomes["error"] == 0
    assert body["summary"]["verdict"] == "Incomplete"
    assert "The run was cancelled" in html_report(client, run)


def test_killed_worker_leaves_a_partial_report(client, storage, tmp_path):
    run = new_run(client, "repaired")
    process = subprocess.Popen([sys.executable, "-m", "argus_worker.jobs", "--no-container"], stderr=subprocess.DEVNULL)
    try:
        for event in follow(client, run):
            if event["kind"] == "case.finished":
                break
    finally:
        process.kill()
        process.wait()
    assert not work_once(storage, tmp_path)  # The lease still protects it
    with storage._transaction() as db:
        db.execute("update runs set lease_until = now() - interval '1 second'")
    assert work_once(storage, tmp_path)
    body = client.get(f"/v1/runs/{run}").json()
    assert (body["status"], body["completion_reason"]) == ("completed", "worker_lost")
    outcomes = body["summary"]["outcomes"]
    assert outcomes["pass"] >= 1 and outcomes["error"] == 1 and outcomes["blocked"] >= 1
    assert body["summary"]["verdict"] == "Incomplete" and body["summary"]["findings"] == []
    assert "The test worker stopped partway" in html_report(client, run)


def test_a_contained_worker_reports_and_leaves_no_container(client, storage, tmp_path):
    """The default worker, through the real queue. Killing it must also end its container."""
    try:
        container.ensure_image()
    except container.ContainerError:
        pytest.skip("Docker is not running")

    def start():
        return subprocess.Popen([sys.executable, "-m", "argus_worker.jobs"], stderr=subprocess.DEVNULL)

    def containers():
        return container._docker("ps", "--all", "--quiet", "--filter", "label=argus=run")

    run = new_run(client, "checkout")
    process = start()
    try:
        assert list(follow(client, run))[-1]["payload"]["verdict"] == "Release blocked"
        names = {a["name"] for a in client.get(f"/v1/runs/{run}/artifacts").json()}
        assert {"report.json", "report.html"} <= names and sum(n.startswith("specs/") for n in names) == 2
        second = new_run(client, "repaired")
        next(e for e in follow(client, second) if e["kind"] == "case.finished")
        assert containers()
    finally:
        process.kill()
        process.wait()
    deadline = time.monotonic() + 20
    while containers() and time.monotonic() < deadline:
        time.sleep(0.5)
    assert containers() == ""
