"""What the container may do, and what the worker accepts from it. The last part needs Docker."""

import base64
import json
import socket
import subprocess
import threading
import time

import pytest
from argus_worker import container, gate, job, runner
from argus_worker.container import ContainerError, _Inbox
from argus_worker.monitor import Monitor
from argus_worker.runner import Runner

from website import HOST, ORIGIN, serve

CDN = "cdn.argus-check.com"

PNG = b"\x89PNG\r\n\x1a\n"
REPORT = {
    "score": {"verdict": "Incomplete", "overall": None,
              **{k: {"count": 0, "total": 0, "percent": None} for k in ("page_coverage", "case_coverage", "pass_rate")}},
    "interrupted": None, "findings": [], "inventory": {"pages": []}, "cases": [], "specs": [],
}


class Recorder(Monitor):
    def __init__(self, reason=None, after=0):
        self.events, self.reason, self.after = [], reason, after

    def phase(self, status, payload):
        self.events.append((status, payload))

    def emit(self, kind, payload):
        self.events.append((kind, payload))

    def stop_reason(self):
        if sum(kind == "case.finished" for kind, _ in self.events) < self.after:
            return None
        if isinstance(self.reason, Exception):
            raise self.reason
        return self.reason


def say(inbox, **message):
    return inbox.accept(json.dumps(message).encode())


def file(name, content=PNG):
    return {"type": "file", "name": name, "content": base64.b64encode(content).decode()}


# Messages from the container


def test_good_messages_are_relayed(tmp_path):
    monitor = Recorder()
    inbox = _Inbox(tmp_path, monitor)
    say(inbox, type="phase", status="testing", payload={"cases": 1})
    say(inbox, **file("a-1.png"))
    say(inbox, **file("specs/a.spec.ts", b"code"))
    say(inbox, type="emit", kind="case.finished", payload={"evidence": ["a-1.png"]})
    case = {"case": {"key": "k"}, "outcome": "fail", "attempts": [{"screenshot": "a-1.png"}]}
    report = REPORT | {"cases": [case], "specs": [{"file": "a.spec.ts"}]}
    assert say(inbox, type="done", report=report) == report
    assert monitor.events == [("testing", {"cases": 1}), ("case.finished", {"evidence": ["a-1.png"]})]
    assert (tmp_path / "a-1.png").read_bytes() == PNG and (tmp_path / "specs/a.spec.ts").read_bytes() == b"code"


@pytest.mark.parametrize("message", [
    file("../a.png"), file("/a.png"), file("C:/a.png"), file("c:a.png"), file("specs\\a.spec.ts"), file("a.png\n"),
    file("specs/../../a.spec.ts"), file("report.json"), file("report.html"), file("a.png", b"<html>"), file("A.png"),
    {"type": "file", "name": "a.png", "content": "not base64!"},
    {"type": "phase", "status": "completed", "payload": {}},
    {"type": "emit", "kind": "run.finished", "payload": {}},
    {"type": "emit", "kind": "case.finished", "payload": {"evidence": ["missing.png"]}},
    {"type": "done", "report": {}}, {"type": "done"}, {"type": "exec"}, {}, [], None, "text",
    {"type": "done", "report": REPORT | {"score": REPORT["score"] | {"verdict": "Perfect"}}},
    {"type": "done", "report": REPORT | {"specs": [{"file": "../../secret"}]}},
    {"type": "checkpoint", "report": REPORT | {
        "cases": [{"case": {"key": "k"}, "outcome": "fail", "attempts": [{"screenshot": "../../.data/database-url"}]}]}},
])
def test_bad_messages_end_the_run(tmp_path, message):
    folder = tmp_path / "run"
    folder.mkdir()
    monitor = Recorder()
    with pytest.raises(ContainerError, match="unexpected"):
        _Inbox(folder, monitor).accept(json.dumps(message).encode())
    assert monitor.events == [] and [p for p in tmp_path.rglob("*") if p.is_file()] == []


def test_evidence_is_limited(tmp_path, monkeypatch):
    with pytest.raises(ContainerError):
        _Inbox(tmp_path, Monitor()).accept(b"{" * 100_000)
    monkeypatch.setattr(container, "MAX_EVIDENCE", 20)
    inbox = _Inbox(tmp_path, Monitor())
    say(inbox, **file("a.png"))
    with pytest.raises(ContainerError):
        say(inbox, **file("a.png"))  # Evidence cannot be replaced
    with pytest.raises(ContainerError):
        say(inbox, **file("b.png", PNG + b"x" * 20))


def test_a_job_carries_nothing_private():
    run = {"demo": "checkout", "page_targets": 4, "case_keys": ["k"], "id": "id", "session_id": "s", "lease_token": "t"}
    parent = {"report": {"inventory": {"pages": [{"url": "/", "status": "loaded", "reason": "r"}]}, "cases": ["c"]}}
    assert job.describe(run, parent) == {
        "demo": "checkout", "page_targets": 4, "case_keys": ["k"],
        "parent": {"inventory": {"pages": [{"url": "/", "status": "loaded"}]}},
    }
    repository = {"name": "me/shop", "commit": "c", "routes": [{"route": "/a", "file": "app/a/page.tsx"}]}
    site = {"demo": ORIGIN, "asset_hosts": [CDN], "page_targets": 4, "session_id": "s", "repository": repository}
    assert job.describe(site, None) == {
        "origin": ORIGIN, "asset_hosts": [CDN], "page_targets": 4, "routes": ["/a"]}


# The gate, against a local website


@pytest.fixture
def through_gate(monkeypatch):
    with serve(monkeypatch) as site:
        # The fixture listens on a free port, while the browser and the gate only ever talk about 443.
        connect, port = socket.create_connection, site.port
        dialled = []

        def redirect(address, *rest):
            dialled.append(address)
            return connect((address[0], port), *rest)

        monkeypatch.setattr(gate.socket, "create_connection", redirect)
        with gate.Gate(("127.0.0.1", 0), [HOST, CDN]) as server:
            threading.Thread(target=server.serve_forever, daemon=True).start()

            def ask(text):
                with socket.socket() as client:
                    client.settimeout(5)
                    client.connect(server.server_address)
                    client.sendall(text.encode())
                    return client.recv(100).split(b"\r\n")[0].decode()

            yield site, server, ask, dialled
            server.shutdown()


@pytest.mark.parametrize("request_line", [
    "CONNECT other.argus-check.com:443", f"CONNECT {HOST}:22", f"CONNECT {HOST}:80", "CONNECT 127.0.0.1:443",
    "CONNECT 169.254.169.254:443", f"CONNECT x.{HOST}:443", f"CONNECT {HOST}.:443", "CONNECT [::1]:443",
    f"GET http://{HOST}/", "GET http://169.254.169.254/", f"CONNECT  {HOST}:443", f"CONNECT {HOST}@127.0.0.1:443",
])
def test_the_gate_refuses_everything_else(through_gate, request_line):
    _site, _server, ask, dialled = through_gate
    assert ask(f"{request_line} HTTP/1.1\r\n\r\n") == "HTTP/1.1 403 Forbidden"
    assert dialled == []


def test_the_gate_checks_the_address_on_every_connection(through_gate):
    site, _server, ask, dialled = through_gate
    good = f"CONNECT {HOST.upper()}:443 HTTP/1.1\r\nHost: x\r\n\r\n"
    assert ask(good) == "HTTP/1.1 200 Connected"
    assert dialled == [("127.0.0.1", 443)]
    for addresses in (["10.0.0.1"], ["169.254.169.254"], ["127.0.0.1", "192.168.0.1"], []):
        site.records[HOST, "A"] = addresses  # The name now points somewhere private
        assert ask(good) == "HTTP/1.1 502 Bad Gateway"
    assert len(dialled) == 1
    assert ask("CONNECT " + "x" * 9000) == "HTTP/1.1 400 Bad Request"


def test_the_gate_stops_after_its_data_limit(through_gate, monkeypatch):
    _site, server, _ask, _dialled = through_gate
    server._left = 10
    assert server.spend(10) and not server.spend(1)


@pytest.mark.parametrize("hosts", [[CDN], []])
def test_a_website_is_explored_and_retested_through_the_gate(through_gate, monkeypatch, tmp_path, hosts):
    site, server, _ask, _dialled = through_gate
    site.records[CDN, "A"] = ["127.0.0.1"]
    site.page("/", f"""<meta name=viewport content="width=device-width"><a href="/about">About</a>
        <img src="https://{CDN}/a.png"><img src="https://other.argus-check.com/b.png">
        <script>fetch("/save", {{method: "POST"}}).catch(() => 0); navigator.sendBeacon("/beacon", "x")</script>""")
    site.page("/about", '<meta name=viewport content="width=device-width"><div style="width: 3000px">wide</div>')
    monkeypatch.setattr(runner, "SITE_PAUSE_SECONDS", 0)
    for settings in runner.VIEWPORTS.values():  # The browser doesn't know the fixture's certificate authority
        monkeypatch.setitem(settings, "ignore_https_errors", True)
    plan = {"origin": ORIGIN, "asset_hosts": hosts, "page_targets": 50, "routes": [],
            "proxy": f"http://127.0.0.1:{server.server_address[1]}"}
    report = job.perform(plan, tmp_path, Monitor())
    assert {p["url"]: p["status"] for p in report["inventory"]["pages"]} == {"/": "loaded", "/about": "loaded"}
    outcomes = {c["case"]["key"]: c["outcome"] for c in report["cases"]}
    failed = {key for key, outcome in outcomes.items() if outcome == "fail"}
    assert failed == {"fits:/about:desktop", "fits:/about:mobile"}, outcomes
    asked = {path for path, _ in site.requests}
    assert ("/a.png" in asked) is bool(hosts) and not asked & {"/b.png", "/save", "/beacon"}

    parent = {"inventory": report["inventory"]}
    again = job.perform(plan | {"parent": parent, "case_keys": sorted(failed)}, tmp_path, Monitor())
    assert [c["outcome"] for c in again["cases"]] == ["fail", "fail"]


def test_repository_routes_guide_a_run_but_never_fail_it(through_gate, monkeypatch, tmp_path):
    site, server, _ask, _dialled = through_gate
    meta = '<meta name=viewport content="width=device-width">'
    site.page("/", f'{meta}<a href="/blog/hi">Blog</a>')
    for path in ("/blog/hi", "/hidden"):
        site.page(path, f'{meta}<a href="/linked">Next</a>' if path == "/hidden" else meta)
    site.page("/broken", meta, 500)
    monkeypatch.setattr(runner, "SITE_PAUSE_SECONDS", 0)
    for settings in runner.VIEWPORTS.values():
        monkeypatch.setitem(settings, "ignore_https_errors", True)
    report = job.perform({
        "origin": ORIGIN, "asset_hosts": [], "page_targets": 50, "proxy": f"http://127.0.0.1:{server.server_address[1]}",
        "routes": ["/", "/old", "/linked", "/hidden", "/broken", "/blog/[slug]", "/shop/[id]"],
    }, tmp_path, Monitor())
    pages = {p["url"]: (p["status"], p["source"]) for p in report["inventory"]["pages"]}
    assert pages == {
        "/": ("loaded", "start"), "/blog/hi": ("loaded", "link"), "/hidden": ("loaded", "repository"),
        "/old": ("not_deployed", "repository"),  # Only the repository knows it, so it may be another version
        "/linked": ("unreachable", "link"),  # The site itself links to it, so it is a broken link
        "/broken": ("unreachable", "repository"),
    }
    failed = {c["case"]["page"] for c in report["cases"] if c["outcome"] == "fail"}
    assert failed == {"/linked", "/broken"}
    assert report["inventory"]["templates"] == ["/shop/[id]"]


def test_only_https_sites_pass_the_gate(tmp_path):
    with pytest.raises(ValueError, match="HTTPS"):
        Runner("http://shop.argus-check.com", lambda: None, tmp_path, "http://gate:8080")


# Real containers


def running():
    try:
        container._docker("version", timeout=20)
        return True
    except ContainerError:
        return False


@pytest.fixture(scope="module")
def image():
    if not running():
        pytest.skip("Docker is not running")
    container.ensure_image()


def leftovers():
    return (container._docker("ps", "--all", "--quiet", "--filter", "label=argus=run")
            + container._docker("network", "ls", "--quiet", "--filter", "label=argus=run"))


def test_a_contained_run_finds_the_bug(image, tmp_path):
    monitor = Recorder()
    report = container.perform({"demo": "checkout", "page_targets": 4}, tmp_path, monitor)
    failed = {c["case"]["key"] for c in report["cases"] if c["outcome"] == "fail"}
    assert failed == {"checkout.confirm.desktop", "checkout.confirm.mobile"}
    assert [s["status"] for s in report["specs"]] == ["validated"] * 2, report["specs"]
    for case in report["cases"]:
        assert all((tmp_path / a["screenshot"]).is_file() for a in case["attempts"])
    assert len(list((tmp_path / "specs").iterdir())) == 2
    assert "shopper@example.test" not in json.dumps([report, monitor.events])


def test_the_repaired_store_passes_when_contained(image, tmp_path):
    report = container.perform({"demo": "repaired", "page_targets": 50}, tmp_path, Monitor())
    assert {c["outcome"] for c in report["cases"]} == {"pass"}, [
        c["reason"] for c in report["cases"] if c["outcome"] != "pass"]


def test_cancelling_and_losing_the_lease_stop_the_container(image, tmp_path):
    class Lost(Exception):
        pass

    (tmp_path / "a").mkdir(), (tmp_path / "b").mkdir()
    report = container.perform({"demo": "repaired", "page_targets": 4}, tmp_path / "a", Recorder("Cancelled", 1))
    outcomes = [c["outcome"] for c in report["cases"]]
    assert "Cancelled" in report["interrupted"] and outcomes[0] == "pass" and outcomes[-1] == "blocked"
    with pytest.raises(Lost):
        container.perform({"demo": "repaired", "page_targets": 4}, tmp_path / "b", Recorder(Lost(), 1))


PROBE = r"""
import json, os, socket, subprocess, sys
def can(f):
    try:
        f(); return True
    except Exception:
        return False
def dial(host, port):
    return lambda: socket.create_connection((host, port), 3).close()
print(json.dumps({
    "uid": os.getuid(),
    "root": can(lambda: open("/app/x", "w")), "code": can(lambda: open("/app/services/worker/x", "w")),
    "tmp": can(lambda: open("/tmp/x", "w")),
    "mounts": [l.split()[1] for l in open("/proc/mounts") if l.split()[2] in ("9p", "drvfs", "virtiofs", "fuse")],
    "socket": os.path.exists("/var/run/docker.sock"),
    "caps": [l.split()[1] for l in open("/proc/self/status") if l.startswith(("CapEff", "CapPrm", "CapBnd"))],
    "privs": next(l.split()[1] for l in open("/proc/self/status") if l.startswith("NoNewPrivs")),
    "seccomp": next(l.split()[1] for l in open("/proc/self/status") if l.startswith("Seccomp:")),
    "env": sorted(os.environ),
    "interfaces": sorted(n for _, n in socket.if_nameindex() if n == "lo" or n.startswith("eth")),
    "memory": open("/sys/fs/cgroup/memory.max").read().strip(), "pids": open("/sys/fs/cgroup/pids.max").read().strip(),
    "reached": [t for t in sys.argv[1:] if can(dial(*t.split("/")[0:1], int(t.split("/")[1])))],
    "resolved": [n for n in ("example.com", "host.docker.internal", "gateway.docker.internal") if can(lambda: socket.gethostbyname(n))],
}))
"""


def probe(network_name, *targets):
    name = f"argus-probe-{time.monotonic_ns()}"
    process = container._start(name, network_name, "argus_worker.gate", "unused.argus-check.com")
    try:
        assert process.stdout.readline().strip() == b"ready", process.stderr.read(2000)
        return json.loads(container._docker("exec", name, "python", "-c", PROBE, *targets))
    finally:
        container._remove(name, process)


def test_a_demo_container_is_sealed(image):
    with socket.create_server(("0.0.0.0", 0)) as listener:
        here = listener.getsockname()[1]
        seen = probe("none", "1.1.1.1/443", "169.254.169.254/80", f"host.docker.internal/{here}", f"192.168.65.254/{here}")
    assert seen["uid"] == 10001 and set(seen["caps"]) == {"0" * 16}
    assert (seen["privs"], seen["seccomp"]) == ("1", "2")
    assert (seen["root"], seen["code"], seen["tmp"], seen["socket"]) == (False, False, True, False)
    assert seen["mounts"] == [] and seen["interfaces"] == ["lo"]
    assert (seen["memory"], seen["pids"]) == (str(2 * 1024**3), "512")
    # Only what the images set themselves. GPG_KEY names the public key that signed Python.
    assert set(seen["env"]) <= {"GPG_KEY", "HOME", "HOSTNAME", "LANG", "LC_CTYPE", "PATH", "PLAYWRIGHT_BROWSERS_PATH",
                                "PYTHONDONTWRITEBYTECODE", "PYTHONPATH", "PYTHONUNBUFFERED", "PYTHON_SHA256",
                                "PYTHON_VERSION"}
    assert seen["reached"] == seen["resolved"] == []


def test_a_website_container_reaches_only_its_gate(image):
    with socket.create_server(("0.0.0.0", 0)) as listener:
        here = listener.getsockname()[1]
        with container._way_out({"origin": "https://example.com", "asset_hosts": []}) as (net, job_for_site):
            assert job_for_site["proxy"] == "http://gate:8080"
            gateway = container._docker("network", "inspect", net, "--format", "{{range .IPAM.Config}}{{.Gateway}}{{end}}")
            targets = [f"{gateway}/{here}", f"{gateway}/2375"] if gateway else []
            seen = probe(net, "gate/8080", "gate/443", "1.1.1.1/443", "169.254.169.254/80", "172.17.0.1/80",
                         f"host.docker.internal/{here}", f"192.168.65.254/{here}", *targets)
    assert seen["reached"] == ["gate/8080"]
    assert seen["resolved"] == []


def test_the_container_ends_when_its_worker_is_gone(image):
    name = f"argus-run-orphan-{time.monotonic_ns()}"
    process = container._start(name, "none", "argus_worker.inside")
    process.stdin.write(b'{"demo": "repaired", "page_targets": 50}\n')
    process.stdin.flush()
    assert process.stdout.readline()
    process.stdin.close()  # What Windows and Linux do to a killed worker's pipes
    try:
        process.wait(20)
    except subprocess.TimeoutExpired:
        pytest.fail("The container outlived its worker")
    finally:
        process.stdout.close(), process.stderr.close()


def test_a_misbehaving_container_is_an_error(image, tmp_path, monkeypatch):
    with pytest.raises(ContainerError, match="ended early"):
        container.perform({"demo": "no such store", "page_targets": 4}, tmp_path, Monitor())
    monkeypatch.setattr(container, "SECONDS", 1)
    with pytest.raises(ContainerError, match="in time"):
        container.perform({"demo": "repaired", "page_targets": 50}, tmp_path, Monitor())


def test_nothing_is_left_behind(image):
    assert leftovers() == ""
