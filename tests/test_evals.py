"""The benchmark's own rules. The measurement itself is `uv run qa-eval`."""

import json
import urllib.error
import urllib.request

import pytest
from evals.run import HERE, declared, score, summarize
from evals.site import PAGES, Site

SEEDS = json.loads((HERE / "frontend-v1.json").read_text(encoding="utf-8"))["seeds"]
NOTHING = {"findings": [], "tested": list(PAGES)}


def finding(page, kind, symptom):
    return {"pages": [page], "kinds": [kind], "symptom": symptom}


def result(*findings):
    return NOTHING | {"findings": list(findings)}


def fetch(url):
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as error:
        return error.code, ""


def test_the_suite_has_the_promised_shape():
    groups = [s["group"] for s in SEEDS]
    assert {g: groups.count(g) for g in groups} == {"functional": 5, "performance": 5, "layout": 5}
    assert len({s["id"] for s in SEEDS}) == len(PAGES) == 15
    assert {s["page"].replace("/guides/caer", "/guides") for s in SEEDS} == set(PAGES)


def test_builds_differ_only_by_their_faults():
    with Site(seeded=True) as seeded, Site(seeded=False) as clean:
        for page, (title, *_bodies) in PAGES.items():
            (first, broken), (second, good) = fetch(seeded.url + page), fetch(clean.url + page)
            assert first == second == 200 and f"<h1>{title}</h1>" in broken and f"<h1>{title}</h1>" in good
            assert not any(word in broken.replace("preventDefault", "").lower() for word in ("seed", "fault", "broken", "bug"))
        assert fetch(clean.url + "/guides/care")[0] == 200 and fetch(seeded.url + "/guides/caer")[0] == 404


def test_the_agent_is_told_the_same_about_every_page():
    target = declared()
    assert set(target.scroll_budgets_ms.values()) == {300} and set(target.scroll_budgets_ms) == set(PAGES)
    assert not any(s["fault"] in repr(target) or s["id"] in repr(target) for s in SEEDS)


def test_nothing_found_is_zero_not_an_error():
    scored = score(SEEDS, NOTHING, NOTHING)
    assert scored["recall"] == scored["false_positive_rate"] == 0 and len(scored["missed"]) == 15
    untested = score(SEEDS, NOTHING, {"findings": [], "tested": []})
    assert untested["false_positive_rate"] is None and len(untested["controls_not_tested"]) == 15


@pytest.mark.parametrize("reported", [
    finding("/visit", "fits", "Open house"),
])
def test_a_match_needs_page_kind_and_symptom(reported):
    assert score(SEEDS, result(reported), NOTHING)["found"] == ["wide-banner"]
    for change in ({"pages": ["/sizes"]}, {"kinds": ["loads"]}, {"symptom": "Something else"}):
        scored = score(SEEDS, result(reported | change), NOTHING)
        assert scored["found"] == [] and len(scored["unsupported"]) == 1


def test_a_seed_counts_once_and_extras_are_unsupported():
    twice = finding("/visit", "fits", "Open house")
    scored = score(SEEDS, result(twice, dict(twice)), NOTHING)
    assert scored["found"] == ["wide-banner"] and len(scored["unsupported"]) == 1


def test_false_alarms_count_clean_pages_once():
    clean = result(finding("/visit", "fits", "a"), finding("/visit", "names", "b"), finding("/", "names", "c"))
    scored = score(SEEDS, NOTHING, clean)
    assert scored["controls_flagged"] == ["/visit"] and scored["false_positive_rate"] == 1 / 15
    assert scored["other_pages_flagged"] == ["/"]


def test_the_target_needs_every_run():
    good, bad = {"recall": 0.9}, {"recall": 0.8}
    shared = {"found": [], "false_positive_rate": 0, "unsupported": [], "seeded": {"seconds": 1}, "clean": {"seconds": 1}}
    assert summarize(SEEDS, [good | shared])["target_met"]
    assert not summarize(SEEDS, [good | shared, bad | shared])["target_met"]
