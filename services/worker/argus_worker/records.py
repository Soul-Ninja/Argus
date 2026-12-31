"""Run records. Attempts say what happened; outcomes say what it means."""

from dataclasses import dataclass, field
from enum import StrEnum


class Outcome(StrEnum):
    PASS = "pass"
    FAIL = "fail"
    INCONCLUSIVE = "inconclusive"
    BLOCKED = "blocked"
    ERROR = "error"


class AttemptResult(StrEnum):
    SATISFIED = "satisfied"
    CONTRADICTED = "contradicted"
    INTERACTION_FAILED = "interaction_failed"
    PREREQUISITE_MISSING = "prerequisite_missing"
    POLICY_BLOCKED = "policy_blocked"
    METRIC_UNAVAILABLE = "metric_unavailable"
    RUNNER_ERROR = "runner_error"


class Category(StrEnum):
    FUNCTIONALITY = "functionality"
    NAVIGATION = "navigation"
    VISUAL = "responsive_visual"
    PERFORMANCE = "performance"
    ACCESSIBILITY = "accessibility"


class Severity(StrEnum):
    CRITICAL = "critical"
    MAJOR = "major"
    MINOR = "minor"


@dataclass(frozen=True)
class Goto:
    path: str


@dataclass(frozen=True)
class Click:
    role: str
    name: str


@dataclass(frozen=True)
class Fill:
    label: str
    value: str  # Synthetic data only. Never written to records.


Action = Goto | Click | Fill


@dataclass(frozen=True)
class Visible:
    role: str
    name: str
    within_ms: int
    source: str

    def __str__(self) -> str:
        return f'{self.role} "{self.name}" within {self.within_ms} ms'


@dataclass(frozen=True)
class Responds:
    source: str

    def __str__(self) -> str:
        return "a successful response"


@dataclass(frozen=True)
class FitsViewport:
    source: str

    def __str__(self) -> str:
        return "no sideways scrolling"


@dataclass(frozen=True)
class ScrollsSmoothly:
    """Total long-task time during a fixed scroll, as a median of several runs."""

    budget_ms: int
    source: str
    runs: int = 3

    def __str__(self) -> str:
        return f"at most {self.budget_ms} ms of blocking while scrolling"


@dataclass(frozen=True)
class PageCheck:
    """Something that should hold on any page. `aspect` starts the case key."""

    aspect: str
    source: str

    def __str__(self) -> str:
        return {
            "names": "a name on every control and image",
            "keyboard": "every control reachable with the Tab key",
            "focus": "a visible change on the focused control",
            "images": "every image loaded",
            "covered": "no control hidden behind something else",
            "clipped": "no text cut off",
            "shift": "content that stays in place while loading",
            "speed": "a prompt answer from the server",
            "interaction": "menus that open without freezing the page",
        }[self.aspect]


Expectation = Visible | Responds | FitsViewport | ScrollsSmoothly | PageCheck


@dataclass(frozen=True)
class Case:
    key: str
    page: str
    viewport: str
    category: Category
    preconditions: tuple[str, ...]
    steps: tuple[Action, ...]
    expected: Expectation
    severity: Severity
    severity_reason: str
    critical: bool = False
    writes: bool = False  # Approved to submit synthetic data


@dataclass
class ActionRecord:
    id: str
    summary: str
    started_ms: float
    duration_ms: float
    ok: bool


@dataclass
class RequestRecord:
    method: str
    path: str
    status: int | None  # None when no response arrived


@dataclass
class Attempt:
    number: int
    result: AttemptResult
    reason: str
    actions: list[ActionRecord] = field(default_factory=list)
    requests: list[RequestRecord] = field(default_factory=list)
    page_errors: list[str] = field(default_factory=list)
    alerts: list[str] = field(default_factory=list)
    blocked_requests: list[str] = field(default_factory=list)
    measurements: list[dict] = field(default_factory=list)
    screenshot: str | None = None
    browser_version: str | None = None


@dataclass
class CaseResult:
    case: Case
    outcome: Outcome
    reason: str
    attempts: list[Attempt]


@dataclass
class Finding:
    symptom: str
    severity: Severity
    severity_reason: str
    case_keys: list[str]


def resolve(attempts: list[Attempt]) -> tuple[Outcome, str]:
    """Reduce every attempt of a case to one outcome. A failure needs a confirming replay."""
    if not attempts:
        return Outcome.BLOCKED, "The case was never attempted"
    first, last = attempts[0], attempts[-1]
    if first.result is AttemptResult.CONTRADICTED:
        if len(attempts) > 1 and all(a.result is AttemptResult.CONTRADICTED for a in attempts):
            return Outcome.FAIL, f"{first.reason}. A clean replay confirmed it"
        if len(attempts) == 1:
            return Outcome.INCONCLUSIVE, f"{first.reason}. It was not replayed"
        return Outcome.INCONCLUSIVE, f"Replay disagreed: {first.reason}; then {last.reason}"
    if any(a.result is not first.result for a in attempts):
        return Outcome.INCONCLUSIVE, f"Attempts disagreed: {first.reason}; then {last.reason}"
    outcome = {
        AttemptResult.SATISFIED: Outcome.PASS,
        AttemptResult.INTERACTION_FAILED: Outcome.INCONCLUSIVE,
        AttemptResult.METRIC_UNAVAILABLE: Outcome.INCONCLUSIVE,
        AttemptResult.PREREQUISITE_MISSING: Outcome.BLOCKED,
        AttemptResult.POLICY_BLOCKED: Outcome.BLOCKED,
        AttemptResult.RUNNER_ERROR: Outcome.ERROR,
    }[first.result]
    return outcome, first.reason


def group_findings(results: list[CaseResult]) -> list[Finding]:
    """Merge failed cases that show the same symptom, so one bug is reported once."""
    findings: dict[tuple, Finding] = {}
    rank = list(Severity)
    for result in results:
        if result.outcome is not Outcome.FAIL:
            continue
        case, evidence = result.case, result.attempts[0]
        failed = tuple(
            sorted(
                {
                    f"{r.method} {r.path} {r.status or 'no response'}"
                    for r in evidence.requests
                    if r.status is None or r.status >= 400
                }
            )
        )
        # A shared header or footer repeats its fault on every page, and names the same elements each time.
        place = evidence.reason if isinstance(case.expected, PageCheck | FitsViewport) else case.page
        signature = (place, str(case.expected), failed, tuple(evidence.alerts))
        finding = findings.get(signature)
        if finding is None:
            details = [evidence.reason]
            if evidence.alerts:
                details.append(f"The page showed: {' / '.join(evidence.alerts)}")
            if failed:
                details.append(f"Failed requests: {', '.join(failed)}")
            findings[signature] = Finding(
                ". ".join(d.rstrip(".") for d in details), case.severity, case.severity_reason, [case.key]
            )
            continue
        finding.case_keys.append(case.key)
        if rank.index(case.severity) < rank.index(finding.severity):
            finding.severity, finding.severity_reason = case.severity, case.severity_reason
    return list(findings.values())
