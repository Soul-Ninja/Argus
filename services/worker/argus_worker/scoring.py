"""Scoring v1. docs/TESTING.md owns these rules."""

from collections import Counter
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction

from .records import CaseResult, Category, Finding, Outcome, Severity

VERSION = "v1"
WEIGHTS = {
    Category.FUNCTIONALITY: 40,
    Category.NAVIGATION: 15,
    Category.VISUAL: 20,
    Category.PERFORMANCE: 15,
    Category.ACCESSIBILITY: 10,
}
CONCLUSIVE = {Outcome.PASS, Outcome.FAIL}


class Verdict(StrEnum):
    RELEASE_BLOCKED = "Release blocked"
    INCOMPLETE = "Incomplete"
    NEEDS_FIXES = "Needs fixes"
    PASSED = "Passed within scope"


@dataclass(frozen=True)
class Scope:
    """Frozen before the run starts."""

    pages: tuple[str, ...]
    viewports: tuple[str, ...]
    required_categories: tuple[Category, ...] = tuple(Category)
    required_journeys: tuple[str, ...] = ()
    unresolved_routes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Ratio:
    count: int
    total: int

    @property
    def value(self) -> Fraction | None:
        return Fraction(self.count, self.total) if self.total else None

    @property
    def complete(self) -> bool:
        return self.total > 0 and self.count == self.total

    def as_dict(self) -> dict:
        percent = None if self.value is None else float(100 * self.value)
        return {"count": self.count, "total": self.total, "percent": percent}

    def __str__(self) -> str:
        return f"{show(self.value and 100 * self.value)}{'%' if self.total else ''} ({self.count}/{self.total})"


@dataclass(frozen=True)
class Score:
    outcomes: dict[Outcome, int]
    page_coverage: Ratio
    case_coverage: Ratio
    pass_rate: Ratio
    categories: dict[Category, Ratio]
    missing_categories: tuple[Category, ...]
    unplanned_pages: tuple[str, ...]
    overall: Fraction | None
    provisional: bool
    verdict: Verdict
    incomplete_reasons: tuple[str, ...]

    def as_dict(self) -> dict:
        return {
            "version": VERSION,
            "verdict": self.verdict,
            "overall": None if self.overall is None else float(self.overall),
            "provisional": self.provisional,
            "incomplete_reasons": list(self.incomplete_reasons),
            "outcomes": self.outcomes,
            "page_coverage": self.page_coverage.as_dict(),
            "case_coverage": self.case_coverage.as_dict(),
            "pass_rate": self.pass_rate.as_dict(),
            "categories": {c: r.as_dict() for c, r in self.categories.items()},
            "missing_categories": list(self.missing_categories),
            "unplanned_pages": list(self.unplanned_pages),
        }


def show(value: Fraction | None) -> str:
    return "N/A" if value is None else f"{float(value):.1f}"


def score_run(
    scope: Scope,
    results: list[CaseResult],
    findings: list[Finding],
    *,
    interrupted: str | None = None,
) -> Score:
    """`interrupted` is why the run stopped early, or None if it finished."""
    keys = [r.case.key for r in results]
    if len(set(keys)) != len(keys):
        raise ValueError("Each case must be counted once")
    if outside := {r.case.page for r in results} - set(scope.pages):
        raise ValueError(f"Cases target pages outside the inventory: {sorted(outside)}")

    counts = Counter(r.outcome for r in results)
    outcomes = {o: counts[o] for o in Outcome}
    conclusive = [r for r in results if r.outcome in CONCLUSIVE]

    checked = {(r.case.page, r.case.viewport) for r in conclusive}
    pages = set(scope.pages)
    covered = sum(all((page, v) in checked for v in scope.viewports) for page in pages)
    page_coverage = Ratio(covered, len(pages))
    case_coverage = Ratio(len(conclusive), len(results))
    pass_rate = Ratio(outcomes[Outcome.PASS], len(conclusive))

    categories = {}
    for category in Category:
        scored = [r for r in conclusive if r.case.category is category]
        if scored:
            categories[category] = Ratio(sum(r.outcome is Outcome.PASS for r in scored), len(scored))
    missing = tuple(c for c in scope.required_categories if c not in categories)

    overall = None
    if categories:
        weight = sum(WEIGHTS[c] for c in categories)
        overall = sum(100 * WEIGHTS[c] * r.value for c, r in categories.items()) / weight

    reasons = []
    if interrupted:
        reasons.append(f"Run stopped early: {interrupted}")
    if overall is None:
        reasons.append("No conclusive cases")
    if untested := [j for j in scope.required_journeys if j not in {r.case.key for r in conclusive}]:
        reasons.append(f"Required journeys without a conclusive result: {', '.join(untested)}")
    if missing:
        reasons.append(f"Untested categories: {', '.join(missing)}")
    if scope.unresolved_routes:
        reasons.append(f"Unresolved routes: {', '.join(scope.unresolved_routes)}")
    if not page_coverage.complete:
        reasons.append(f"Page coverage is {page_coverage}")
    if not case_coverage.complete:
        reasons.append(f"Case coverage is {case_coverage}")

    blocking = any(f.severity in (Severity.CRITICAL, Severity.MAJOR) for f in findings) or any(
        r.outcome is Outcome.FAIL and (r.case.critical or r.case.key in scope.required_journeys)
        for r in results
    )
    if blocking:
        verdict = Verdict.RELEASE_BLOCKED
    elif reasons:
        verdict = Verdict.INCOMPLETE
    elif outcomes[Outcome.FAIL]:
        verdict = Verdict.NEEDS_FIXES
    else:
        verdict = Verdict.PASSED

    return Score(
        outcomes=outcomes,
        page_coverage=page_coverage,
        case_coverage=case_coverage,
        pass_rate=pass_rate,
        categories=categories,
        missing_categories=missing,
        unplanned_pages=tuple(p for p in scope.pages if p not in {r.case.page for r in results}),
        overall=overall,
        provisional=bool(reasons),
        verdict=verdict,
        incomplete_reasons=tuple(reasons),
    )
