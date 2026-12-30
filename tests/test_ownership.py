"""Ownership checks against a local HTTPS site and DNS server. No request leaves this computer."""

import time

import pytest
from argus_api import ownership
from argus_api.main import app, checks
from argus_api.ownership import FILE_PATH, NotVerified, normalize, verify
from argus_worker import network
from argus_worker.network import is_public
from argus_worker.storage import MAX_ORIGINS_PER_SESSION
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from website import HOST, ORIGIN, serve

TOKEN = "the-token"
TAG = f'<meta name="argus-verification" content="{TOKEN}">'


@pytest.fixture
def site(monkeypatch):
    with serve(monkeypatch) as site:
        yield site


def refused(method, message):
    with pytest.raises(NotVerified, match=message):
        verify(ORIGIN, TOKEN, method)


@pytest.mark.parametrize("typed, origin", [
    ("https://shop.example.com", "https://shop.example.com"),
    (" Shop.Example.com/cart?x=1#top ", "https://shop.example.com"),
    ("https://shop.example.com:443/", "https://shop.example.com"),
    ("shop.example.com.", "https://shop.example.com"),
    ("https://münchen.de", "https://xn--mnchen-3ya.de"),
])
def test_addresses_become_origins(typed, origin):
    assert normalize(typed) == origin


@pytest.mark.parametrize("typed", [
    "", "https://", "http://shop.example.com", "ftp://shop.example.com", "javascript:alert(1)", "file:///c:/x",
    "https://a:b@shop.example.com", "https://@shop.example.com", "https://shop.example.com:8443", "https://shop.example.com:x",
    "localhost", "https://intranet", "127.0.0.1", "https://[::1]/", "https://2130706433", "https://0x7f.1", "https://0x7f000001",
    "https://1.2.3.0x4", "https://metadata.google.internal", "https://printer.local", "https://a.localhost",
    "https://a.com\\@b.com", "https://a.com\r\nHost: b.com", "https://a..com",
])
def test_other_addresses_are_refused(typed):
    with pytest.raises(ValueError):
        normalize(typed)


@pytest.mark.parametrize("address, public", [
    ("93.184.215.14", True), ("2606:4700::6810:84e5", True),
    ("127.0.0.1", False), ("10.0.0.1", False), ("172.16.0.1", False), ("192.168.1.1", False), ("169.254.169.254", False),
    ("100.64.0.1", False), ("0.0.0.0", False), ("224.0.0.1", False), ("255.255.255.255", False),
    ("::1", False), ("::", False), ("fe80::1", False), ("fd00:ec2::254", False), ("ff02::1", False),
    ("::ffff:127.0.0.1", False), ("64:ff9b::7f00:1", False), ("2002:7f00:1::", False), ("2001:0:7f00:1::", False),
])
def test_public_addresses(address, public):
    assert is_public(address) is public


def test_each_proof_is_accepted_and_sends_nothing_private(site):
    site.page("/", f"<!doctype html><html><head><title>Shop</title>{TAG}</head><body>Hi</body></html>")
    site.page(FILE_PATH, f"\ufeff{TOKEN}\r\n")
    site.records[f"_argus-challenge.{HOST}", "TXT"] = ['"v=other"', f'"argus-verification=" "{TOKEN}"']
    for method in ("meta", "file", "dns"):
        verify(ORIGIN, TOKEN, method)
    assert [path for path, _ in site.requests] == ["/", FILE_PATH]
    for _, headers in site.requests:
        assert headers.keys() == {"Host", "Accept-Encoding", "User-Agent", "Connection"}
        assert headers["Host"].split(":")[0] == HOST


def test_missing_and_wrong_proofs_say_what_to_fix(site):
    refused("meta", "status 404")
    refused("file", "status 404")
    refused("dns", "wasn't found")
    site.page("/", "<head></head>")
    refused("meta", "wasn't found in the head")
    site.page("/", TAG.replace(TOKEN, "other"))
    site.page(FILE_PATH, f"{TOKEN} and more")
    site.records[f"_argus-challenge.{HOST}", "TXT"] = [f'"{TOKEN}"']
    refused("meta", "different value")
    refused("file", "different content")
    refused("dns", "different value")


@pytest.mark.parametrize("page", [
    f"<head></head><body>{TAG}</body>",
    f"<head><title>x</title><p>A review</p>{TAG}</head>",
    f"<head>A review {TAG}</head>",
    f"</head>{TAG}",
    f"<head><!-- {TAG} --></head>",
    f"<head><title>{TAG}</title></head>",
    f"<head><script>'{TAG}'</script></head>",
    f"<head><template>{TAG}</template><noscript>{TAG}</noscript></head>",
])
def test_visitor_content_is_not_a_meta_tag(site, page):
    site.page("/", page)
    refused("meta", "wasn't found in the head")


def test_redirects_stay_on_the_origin(site):
    site.page("/", "", 302, Location="/en?x=1")
    site.page("/en?x=1", TAG)
    verify(ORIGIN, TOKEN, "meta")
    for elsewhere in ("https://example.com/", "http://127.0.0.1/", "//169.254.169.254/latest", "https://[", ""):
        site.requests.clear()
        site.page("/", "", 302, Location=elsewhere)
        with pytest.raises(NotVerified, match="redirects"):
            verify(ORIGIN, TOKEN, "meta")
        assert {path for path, _ in site.requests} == {"/"}
    site.page(FILE_PATH, "", 302, Location="/en")
    refused("file", "status 302")


@pytest.mark.parametrize("addresses", [["10.0.0.1"], ["169.254.169.254"], ["127.0.0.1", "192.168.0.1"], []])
@pytest.mark.parametrize("method", ["meta", "file", "dns"])
def test_private_destinations_are_never_contacted(site, addresses, method):
    site.records[HOST, "A"] = addresses
    refused(method, "No public website")
    assert site.requests == []


def test_the_checked_address_is_the_one_used(site):
    """A name that changes its answer between check and use gains nothing, because it is asked once."""
    site.page("/", TAG)
    asked, real = [], network.resolver

    class Rebinding:
        def resolve(self, name, kind, **options):
            asked.append(kind)
            answer = real().resolve(name, kind, **options)
            site.records[HOST, "A"] = ["10.0.0.1"]
            return answer

    network.resolver = Rebinding  # monkeypatch in the fixture restores the original
    verify(ORIGIN, TOKEN, "meta")
    assert asked == ["A", "AAAA"]


def test_certificate_must_match_the_site(monkeypatch):
    with serve(monkeypatch, certificate_for="other.argus-check.com") as site:
        refused("file", "certificate isn't valid")
        assert site.requests == []


def test_slow_and_huge_answers_are_cut_off(site, monkeypatch):
    site.page("/", "<head>" + " " * ownership.MAX_PAGE + TAG)
    refused("meta", "wasn't found")
    site.drip = True
    site.page(FILE_PATH, TOKEN)
    monkeypatch.setattr(ownership, "SECONDS", 1.5)
    start = time.monotonic()
    refused("file", "too long")
    assert time.monotonic() - start < 4


# The API


@pytest.fixture
def client(storage):
    with TestClient(app) as client:
        assert client.post("/v1/session").status_code == 204
        yield client


def add(client, address=ORIGIN):
    response = client.post("/v1/origins", json={"address": address})
    assert response.status_code == 200, response.text
    return response.json()


def change(storage, statement):
    with storage._transaction() as db:
        db.execute(statement)


def allow_another_check(storage):
    change(storage, "update sessions set origin_checked_at = null")


def test_a_site_is_verified(client, storage, site):
    origin = add(client)
    path = f"/v1/origins/{origin['id']}/verify"
    assert origin["status"] == "pending" and add(client) == origin
    assert client.post(path, json={"method": "file"}).status_code == 409
    assert client.post(path, json={"method": "file"}).status_code == 429  # Too soon, and no request was sent
    assert len(site.requests) == 1
    allow_another_check(storage)
    site.page(FILE_PATH, origin["proof"]["file_content"])
    verified = client.post(path, json={"method": "file"}).json()
    assert (verified["status"], verified["method"], verified["proof"]) == ("verified", "file", None)
    # Checking or adding it again changes nothing and contacts nobody.
    assert client.post(path, json={"method": "dns"}).json() == verified == add(client)
    assert client.get("/v1/origins").json() == [verified]
    assert len(site.requests) == 2
    for body in ({"demo": ORIGIN}, {"demo": "checkout", "origin": ORIGIN}, {"origin_id": origin["id"]}):
        assert client.post("/v1/runs", json=body).status_code == 422


def test_published_values_match_what_is_checked(client, storage, site):
    for method in ("meta", "dns", "file"):
        origin = add(client)
        proof = origin["proof"]
        site.page("/", f"<head>{proof['meta_tag']}</head>")
        site.page(proof["file_url"].removeprefix(ORIGIN), proof["file_content"])
        site.records[proof["dns_name"], "TXT"] = [f'"{proof["dns_value"]}"']
        allow_another_check(storage)
        assert client.post(f"/v1/origins/{origin['id']}/verify", json={"method": method}).json()["method"] == method
        assert client.delete(f"/v1/origins/{origin['id']}").status_code == 204
    assert client.get("/v1/origins").json() == []


def test_one_visitors_proof_is_useless_to_another(client, storage, site):
    origin = add(client)
    site.page(FILE_PATH, origin["proof"]["file_content"])
    client.cookies.clear()
    assert client.get("/v1/origins").status_code == 401
    client.post("/v1/session")
    path = f"/v1/origins/{origin['id']}"
    assert client.post(f"{path}/verify", json={"method": "file"}).status_code == 404
    assert client.delete(path).status_code == 404
    mine = add(client)
    assert mine["proof"]["file_content"] != origin["proof"]["file_content"]
    response = client.post(f"/v1/origins/{mine['id']}/verify", json={"method": "file"})
    assert response.status_code == 409 and "different content" in response.json()["detail"]


def test_an_expired_challenge_is_replaced(client, storage, site):
    origin = add(client)
    site.page(FILE_PATH, origin["proof"]["file_content"])
    change(storage, "update origins set expires_at = now()")
    assert client.get("/v1/origins").json()[0]["status"] == "expired"
    assert client.post(f"/v1/origins/{origin['id']}/verify", json={"method": "file"}).status_code == 409
    assert site.requests == []
    fresh = add(client)
    assert fresh["id"] == origin["id"] and fresh["proof"] != origin["proof"]


def test_a_challenge_removed_or_replaced_during_a_check_is_not_verified(client, storage, site, monkeypatch):
    for statement in ("update origins set token = 'new'", "update origins set expires_at = now()", "delete from origins"):
        origin = add(client)
        allow_another_check(storage)
        monkeypatch.setattr(ownership, "verify", lambda *_: change(storage, statement))
        assert client.post(f"/v1/origins/{origin['id']}/verify", json={"method": "file"}).status_code == 409
        assert all(o["status"] != "verified" for o in client.get("/v1/origins").json())


def test_limits(client, storage, site):
    for n in range(MAX_ORIGINS_PER_SESSION):
        origin = add(client, f"https://s{n}.argus-check.com")
    assert client.post("/v1/origins", json={"address": ORIGIN}).status_code == 429
    assert add(client, "https://s0.argus-check.com")["status"] == "pending"
    taken = [checks.acquire(blocking=False) for _ in range(4)]
    try:
        assert all(taken)
        assert client.post(f"/v1/origins/{origin['id']}/verify", json={"method": "dns"}).status_code == 429
    finally:
        for _ in taken:
            checks.release()
    response = client.post("/v1/origins", json={"address": "http://127.0.0.1"})
    assert response.status_code == 422 and "https://" in response.json()["detail"]


def test_only_a_verified_site_can_be_tested(client, storage):
    origin = add(client)
    path = f"/v1/origins/{origin['id']}/runs"
    assert client.post(path, json={}).status_code == 409
    change(storage, "update origins set verified_at = now(), method = 'dns'")
    for hosts in (["127.0.0.1"], ["http://cdn.argus-check.com"], ["a.argus-check.com"] * 11):
        assert client.post(path, json={"asset_hosts": hosts}).status_code == 422
    owner = dict(client.cookies)
    client.cookies.clear()
    client.post("/v1/session")
    assert client.post(path, json={}).status_code == 404
    client.cookies.clear()
    client.cookies.update(owner)

    first, second = (client.post(path, json={"asset_hosts": ["CDN.argus-check.com"]}).json() for _ in range(2))
    assert first["demo"] == ORIGIN
    assert storage.get_run(first["id"])["asset_hosts"] == ["cdn.argus-check.com"]
    case = {"case": {"key": "loads:/:desktop"}, "outcome": "fail"}
    for run in (first, second):
        with storage._transaction() as db:
            db.execute("update runs set status = 'completed', finished_at = now(), report = %s where id = %s",
                       [Jsonb({"cases": [case]}), run["id"]])
    compare = f"/v1/runs/{second['id']}/comparison?earlier={first['id']}"
    assert client.get(compare).json()[0]["change"] == "persistent"
    change(storage, "update runs set demo = 'checkout' where created_at = (select min(created_at) from runs)")
    assert client.get(compare).status_code == 409

    with storage._transaction() as db:  # A finished run needs a whole report to be shown
        db.execute("update runs set report = null where id = %s", [first["id"]])
    retest = f"/v1/runs/{second['id']}/retest"
    assert client.post(retest, json={"case_keys": ["loads:/:desktop"], "demo": "repaired"}).status_code == 422
    child = client.post(retest, json={"case_keys": ["loads:/:desktop"]}).json()
    assert child["demo"] == ORIGIN and storage.get_run(child["id"])["asset_hosts"] == ["cdn.argus-check.com"]
    client.delete(f"/v1/origins/{origin['id']}")
    assert client.post(retest, json={"case_keys": ["loads:/:desktop"]}).status_code == 409
