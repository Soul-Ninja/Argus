"""Explore a site, test what was found and score the result."""

import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .discovery import Inventory, PageEntry, discover
from .monitor import Monitor
from .planner import Planner, RulePlanner, Target, plan_cases
from .records import Case, CaseResult, Fill, Finding, Outcome, group_findings
from .runner import Runner
from .scoring import Scope, Score, score_run


@dataclass(frozen=True)
class Limits:
    page_targets: int = 50  # One page in one viewport
    actions_per_page: int = 15
    seconds: float = 600


@dataclass
class Run:
    limits: Limits
    scope: Scope
    inventory: Inventory
    results: list[CaseResult]
    findings: list[Finding]
    score: Score
    interrupted: str | None

    def as_dict(self) -> dict:
        cases = [asdict(r) for r in self.results]
        for case, result in zip(cases, self.results):
            case["case"]["expected"]["check"] = str(result.case.expected)
            for step, action in zip(case["case"]["steps"], result.case.steps):
                step["action"] = type(action).__name__.lower()
                if isinstance(action, Fill):
                    step["value"] = "[redacted]"
        return {
            "limits": asdict(self.limits),
            "scope": asdict(self.scope),
            "interrupted": self.interrupted,
            "score": self.score.as_dict(),
            "findings": [asdict(f) for f in self.findings],
            "inventory": asdict(self.inventory) | {"pages": [asdict(p) for p in self.inventory.pages.values()]},
            "cases": cases,
        }


def explore(
    base_url: str,
    reset: Callable[[], None],
    target: Target,
    evidence_dir: Path,
    *,
    limits: Limits = Limits(),
    planner: Planner | None = None,
    routes: Sequence[str] = (),
    monitor: Monitor = Monitor(),
    proxy: str | None = None,
    asset_hosts: Sequence[str] = (),
    apis: Sequence[str] = (),
    page_writes: bool = False,
    ignore_hosts: Sequence[str] = (),
) -> Run:
    deadline = time.monotonic() + limits.seconds
    declared = tuple(dict.fromkeys([*(c.page for c in target.journeys), *target.scroll_budgets_ms]))
    with Runner(base_url, reset, evidence_dir, proxy, asset_hosts, apis, page_writes, ignore_hosts) as runner:
        reset()
        inventory = discover(
            runner,
            target.viewports,
            declared,
            planner or RulePlanner(),
            page_targets=limits.page_targets,
            actions_per_page=limits.actions_per_page,
            deadline=deadline,
            monitor=monitor,
            routes=routes,
        )
        # Scope and cases are fixed here, before the first case runs.
        scope = Scope(
            # A journey may open an address that redirects, which is not a page of its own.
            pages=tuple(dict.fromkeys([*inventory.in_scope, *(c.page for c in target.journeys)])),
            viewports=target.viewports,
            required_journeys=tuple(c.key for c in target.journeys),
            unresolved_routes=tuple(inventory.templates),
        )
        menus = {page.url: page.menus for page in inventory.pages.values()}
        cases = plan_cases(target, inventory.with_status("loaded"), inventory.with_status("unreachable"), menus)
        return _test(runner, cases, scope, inventory, limits, deadline, list(inventory.truncated), monitor)


def retest(
    base_url: str,
    reset: Callable[[], None],
    cases: Sequence[Case],
    evidence_dir: Path,
    *,
    limits: Limits = Limits(),
    monitor: Monitor = Monitor(),
    proxy: str | None = None,
    asset_hosts: Sequence[str] = (),
) -> Run:
    """Run chosen cases again. The result never certifies the whole site."""
    pages = tuple(dict.fromkeys(c.page for c in cases))
    viewports = tuple(dict.fromkeys(c.viewport for c in cases))
    inventory = Inventory(pages={p: PageEntry(p, "retest", None, "selected") for p in pages})
    deadline = time.monotonic() + limits.seconds
    with Runner(base_url, reset, evidence_dir, proxy, asset_hosts) as runner:
        return _test(
            runner, cases, Scope(pages, viewports), inventory, limits, deadline,
            [f"This retest covers only {len(cases)} selected case(s)"], monitor,
        )


def _test(
    runner: Runner,
    cases: Sequence[Case],
    scope: Scope,
    inventory: Inventory,
    limits: Limits,
    deadline: float,
    stopped: list[str],
    monitor: Monitor,
) -> Run:
    def build(results: list[CaseResult], reasons: list[str]) -> Run:
        interrupted = "; ".join(reasons) or None
        findings = group_findings(results)
        score = score_run(scope, results, findings, interrupted=interrupted)
        return Run(limits, scope, inventory, results, findings, score, interrupted)

    def blocked(remaining: Sequence[Case], reason: str) -> list[CaseResult]:
        return [CaseResult(c, Outcome.BLOCKED, reason, []) for c in remaining]

    monitor.phase("testing", {"cases": len(cases), "pages": len(scope.pages)})
    results: list[CaseResult] = []
    for index, case in enumerate(cases):
        reason = monitor.stop_reason()
        if reason is None and time.monotonic() > deadline:
            reason = "The time limit was reached"
        if reason:
            results += blocked(cases[index:], reason)
            if reason not in stopped:
                stopped.append(reason)
            break
        # What the report should say if this process dies during the next case.
        lost = CaseResult(case, Outcome.ERROR, "The worker stopped during this case", [])
        rest = blocked(cases[index + 1 :], "The worker stopped before this case")
        monitor.checkpoint(lambda: build([*results, lost, *rest], [*stopped, "The worker stopped"]).as_dict())
        result = runner.run_case(case)
        results.append(result)
        monitor.emit(
            "case.finished",
            {
                "case": case.key,
                "outcome": result.outcome,
                "reason": result.reason,
                "evidence": [a.screenshot for a in result.attempts if a.screenshot],
            },
        )
    return build(results, stopped)
