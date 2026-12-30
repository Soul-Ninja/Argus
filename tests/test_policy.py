import pytest
from argus_worker.discovery import MAX_VARIANTS, Inventory
from argus_worker.planner import RulePlanner
from argus_worker.policy import (
    Control, Observation, PolicyError, Press, canonical, check_press, is_template, request_violation,
)

BASE = "http://127.0.0.1:8000"


@pytest.mark.parametrize("href, page", [
    ("/", "/"), ("", "/"), (BASE, "/"), ("/catalog/", "/catalog"), ("catalog", "/catalog"),
    ("/catalog#top", "/catalog"), ("/catalog?utm_source=x&gclid=1", "/catalog"),
    ("/catalog?sort=price&utm_source=x", "/catalog?sort=price"), ("/catalog?q=", "/catalog?q="),
    ("/app#/orders", "/app#/orders"), ("/app#!/orders", "/app#!/orders"),
])
def test_canonical_urls(href, page):
    assert canonical(href, BASE) == page


@pytest.mark.parametrize("href", [
    "mailto:a@b.test", "javascript:void(0)", "https://example.com/", "http://127.0.0.1:9000/",
    "https://127.0.0.1:8000/", "//example.com/x", "http://127.0.0.1:8000@example.com/",
])
def test_out_of_scope_urls(href):
    with pytest.raises(ValueError):
        canonical(href, BASE)


def test_route_templates():
    assert all(map(is_template, ["/p/:id", "/p/%7Bid%7D", "/p/[id]", "/p/[...rest]", "/p/<id>"]))
    assert not any(map(is_template, ["/", "/p/12", "/a:b"]))


def test_requests_stay_on_the_origin_and_read_only():
    assert request_violation(f"{BASE}/x", "GET", BASE, False) is None
    assert request_violation("data:image/png,x", "GET", BASE, False) is None
    assert "writes" in request_violation(f"{BASE}/x", "POST", BASE, False)
    assert request_violation(f"{BASE}/x", "POST", BASE, True) is None
    assert "origin" in request_violation("http://169.254.169.254/", "GET", BASE, True)


@pytest.mark.parametrize("url, method, kind, allowed", [
    ("https://cdn.x.com/a.png", "GET", "image", True), ("https://cdn.x.com/api", "GET", "fetch", True),
    ("https://cdn.x.com/api", "POST", "fetch", False), ("https://cdn.x.com/", "GET", "document", False),
    ("http://cdn.x.com/a.png", "GET", "image", False), ("https://cdn.x.com:8443/a.png", "GET", "image", False),
    ("https://x.com/a.png", "GET", "image", False), ("https://a.cdn.x.com/a.png", "GET", "image", False),
])
def test_asset_hosts_serve_files_only(url, method, kind, allowed):
    assert (request_violation(url, method, "https://shop.x.com", True, kind, ["cdn.x.com"]) is None) is allowed


def test_only_current_closed_disclosures_can_be_pressed():
    menu, delete, opened = (
        Control("4.0", 0, "Menu", False), Control("4.1", 1, "Delete account", None), Control("4.2", 2, "Help", True))
    seen = Observation(4, "/", (menu, delete, opened), ())
    assert check_press(Press("4.0"), seen) is menu
    for action in (Press("3.0"), Press("4.1"), Press("4.2"), Press("4.9"), "document.body.remove()"):
        with pytest.raises(PolicyError):
            check_press(action, seen)
    assert RulePlanner().propose(seen, []) == Press("4.0")
    assert RulePlanner().propose(seen, [menu]) is None


def test_inventory_groups_duplicates_and_caps_lists():
    inventory = Inventory()
    assert inventory.add("/list", BASE, "link") == "/list"
    for href in ("/list/", "/list#a", f"{BASE}/list?utm_source=mail&utm_term=a@b.test"):
        assert inventory.add(href, BASE, "link") is None
    assert inventory.pages["/list"].aliases == ["/list/", "/list#a", "/list?…"]
    for n in range(MAX_VARIANTS + 3):
        inventory.add(f"/list?page={n}", BASE, "link")
    inventory.add("/item/{id}", BASE, "link")
    inventory.add("https://example.com/?token=secret", BASE, "link")
    assert len(inventory.pages) == 1 + MAX_VARIANTS
    assert inventory.templates == ["/item/%7Bid%7D"] or inventory.templates == ["/item/{id}"]
    assert "secret" not in str(inventory.skipped) and "/list?page=7" in inventory.skipped
