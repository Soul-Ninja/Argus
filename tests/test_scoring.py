from argus_worker.records import (
    Attempt, AttemptResult as A, Case, CaseResult, Category as C,
    Outcome as O, RequestRecord, Severity, Visible, group_findings, resolve,
)
from argus_worker.scoring import Scope, Verdict, score_run, show
import pytest


def result(key, outcome, page="/", category=C.FUNCTIONALITY, viewport="desktop", severity=Severity.MINOR,
           critical=False, alerts=()):
    case = Case(key, page, viewport, category, (), (), Visible("heading", "Done", 100, "fixture"),
                severity, "test", critical)
    attempt = Attempt(1, A.CONTRADICTED, "No heading", alerts=list(alerts),
                      requests=[RequestRecord("POST", "/api", 500)])
    return CaseResult(case, outcome, "", [attempt])


def score(results, scope=None, **kwargs):
    scope = scope or Scope(("/",), ("desktop",), (C.FUNCTIONALITY,))
    return score_run(scope, results, group_findings(results), **kwargs)


def worked_fixture(severity):
    outcomes = (
        [(C.FUNCTIONALITY, O.PASS)] * 8 + [(C.FUNCTIONALITY, O.FAIL)] * 2
        + [(C.NAVIGATION, O.PASS)] * 5 + [(C.VISUAL, O.PASS)] * 5
    )
    results = [result(f"c{i}", o, f"/p{i % 9}", c, severity=severity) for i, (c, o) in enumerate(outcomes)]
    results += [result(f"b{i}", O.BLOCKED, "/p9", C.PERFORMANCE) for i in range(4)]
    return score(results, Scope(tuple(f"/p{i}" for i in range(10)), ("desktop",)))


def test_worked_fixture_from_testing_doc():
    s = worked_fixture(Severity.MINOR)
    assert (str(s.page_coverage), str(s.case_coverage), str(s.pass_rate)) == (
        "90.0% (9/10)", "83.3% (20/24)", "90.0% (18/20)")
    assert show(s.overall) == "89.3" and s.provisional
    assert s.missing_categories == (C.PERFORMANCE, C.ACCESSIBILITY)
    assert s.verdict is Verdict.INCOMPLETE
    assert worked_fixture(Severity.CRITICAL).verdict is Verdict.RELEASE_BLOCKED


def test_empty_run_has_no_score():
    s = score([])
    assert s.overall is None and show(s.overall) == "N/A"
    assert str(s.case_coverage) == str(s.pass_rate) == "N/A (0/0)"
    assert s.verdict is Verdict.INCOMPLETE and s.unplanned_pages == ("/",)
    assert s.as_dict()["pass_rate"]["percent"] is None


def test_zero_percent_is_not_na():
    s = score([result("a", O.FAIL)])
    assert str(s.pass_rate) == "0.0% (0/1)" and show(s.overall) == "0.0"


@pytest.mark.parametrize("outcome", [O.INCONCLUSIVE, O.BLOCKED, O.ERROR])
def test_unresolved_cases_reduce_coverage_not_pass_rate(outcome):
    s = score([result("a", O.PASS), result("b", outcome)])
    assert str(s.case_coverage) == "50.0% (1/2)" and str(s.pass_rate) == "100.0% (1/1)"
    assert s.outcomes[outcome] == 1 and s.outcomes[O.FAIL] == 0
    assert s.verdict is Verdict.INCOMPLETE


def test_verdict_precedence():
    ok, minor = result("a", O.PASS), result("b", O.FAIL)
    assert score([ok]).verdict is Verdict.PASSED and not score([ok]).provisional
    assert score([ok, minor]).verdict is Verdict.NEEDS_FIXES
    assert score([ok, minor], interrupted="cancelled").verdict is Verdict.INCOMPLETE
    for bad in (result("b", O.FAIL, severity=Severity.MAJOR), result("b", O.FAIL, critical=True)):
        assert score([ok, bad], interrupted="cancelled").verdict is Verdict.RELEASE_BLOCKED


@pytest.mark.parametrize("extra", [
    {"required_journeys": ("checkout",)}, {"unresolved_routes": ("/p/[id]",)},
    {"viewports": ("desktop", "mobile")}, {"required_categories": tuple(C)}, {"pages": ("/", "/x")},
])
def test_scope_gaps_are_incomplete(extra):
    base = {"pages": ("/",), "viewports": ("desktop",), "required_categories": (C.FUNCTIONALITY,)}
    assert score([result("a", O.PASS)], Scope(**base | extra)).verdict is Verdict.INCOMPLETE


def test_invalid_inventory_is_rejected():
    with pytest.raises(ValueError, match="counted once"):
        score([result("a", O.PASS), result("a", O.PASS)])
    with pytest.raises(ValueError, match="outside the inventory"):
        score([result("a", O.PASS, "/other")])


def test_duplicate_symptoms_become_one_finding_with_worst_severity():
    findings = group_findings([
        result("desktop", O.FAIL, alerts=["Oops"]),
        result("mobile", O.FAIL, viewport="mobile", severity=Severity.CRITICAL, alerts=["Oops"]),
        result("other", O.FAIL, alerts=["Different"]),
        result("runner", O.ERROR, alerts=["Oops"]),
    ])
    assert [f.case_keys for f in findings] == [["desktop", "mobile"], ["other"]]
    assert findings[0].severity is Severity.CRITICAL


@pytest.mark.parametrize("attempts, outcome", [
    ([], O.BLOCKED),
    ([A.SATISFIED], O.PASS),
    ([A.CONTRADICTED], O.INCONCLUSIVE),
    ([A.CONTRADICTED, A.CONTRADICTED], O.FAIL),
    ([A.CONTRADICTED, A.SATISFIED], O.INCONCLUSIVE),
    ([A.CONTRADICTED, A.RUNNER_ERROR], O.INCONCLUSIVE),
    ([A.SATISFIED, A.CONTRADICTED], O.INCONCLUSIVE),
    ([A.INTERACTION_FAILED], O.INCONCLUSIVE),
    ([A.PREREQUISITE_MISSING], O.BLOCKED),
    ([A.POLICY_BLOCKED], O.BLOCKED),
    ([A.METRIC_UNAVAILABLE], O.INCONCLUSIVE),
    ([A.RUNNER_ERROR], O.ERROR),
])
def test_attempts_resolve_to_one_outcome(attempts, outcome):
    assert resolve([Attempt(i, r, r) for i, r in enumerate(attempts, 1)])[0] is outcome
