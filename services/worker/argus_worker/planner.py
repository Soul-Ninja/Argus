"""Decide what to explore and which cases to run. No model is involved."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .policy import Control, Observation, Press
from .records import Accessible, Case, Category, FitsViewport, Goto, Responds, ScrollsSmoothly, Severity


ACCESSIBILITY = {
    "names": (Severity.MINOR, "Screen reader users are not told what these are", ("desktop", "mobile")),
    "keyboard": (Severity.MAJOR, "Keyboard users cannot use these controls", ("desktop",)),
    "focus": (Severity.MINOR, "Keyboard users cannot see where they are", ("desktop",)),
}


class Planner(Protocol):
    """A model can implement this later. Its proposals pass through the same policy."""

    def propose(self, observation: Observation, pressed: Sequence[Control]) -> Press | None: ...


class RulePlanner:
    """Open each closed menu or disclosure once."""

    def propose(self, observation: Observation, pressed: Sequence[Control]) -> Press | None:
        done = {c.name for c in pressed}
        for control in observation.controls:
            if control.expanded is False and control.name not in done:
                return Press(control.id)
        return None


@dataclass(frozen=True)
class Target:
    """What the owner declares before a run."""

    viewports: tuple[str, ...] = ("desktop", "mobile")
    journeys: tuple[Case, ...] = ()
    scroll_budgets_ms: dict[str, int] = field(default_factory=dict)


def plan_cases(target: Target, loaded: Sequence[str], unreachable: Sequence[str]) -> list[Case]:
    """Journeys first, then checks whose meaning does not depend on the site."""
    cases = list(target.journeys)
    for page in (*loaded, *unreachable):
        for viewport in target.viewports:
            cases.append(
                Case(
                    key=f"loads:{page}:{viewport}",
                    page=page,
                    viewport=viewport,
                    category=Category.NAVIGATION,
                    preconditions=(),
                    steps=(Goto(page),),
                    expected=Responds("An in-site destination should load"),
                    severity=Severity.MINOR,
                    severity_reason="One destination is broken and the rest of the site still works",
                )
            )
            if page in unreachable:
                continue
            cases.append(
                Case(
                    key=f"fits:{page}:{viewport}",
                    page=page,
                    viewport=viewport,
                    category=Category.VISUAL,
                    preconditions=(),
                    steps=(Goto(page),),
                    expected=FitsViewport("A page should not scroll sideways"),
                    severity=Severity.MAJOR,
                    severity_reason="Content is cut off until the visitor scrolls sideways",
                )
            )
            for aspect, (severity, why, viewports) in ACCESSIBILITY.items():
                if viewport in viewports:
                    cases.append(
                        Case(
                            key=f"{aspect}:{page}:{viewport}",
                            page=page,
                            viewport=viewport,
                            category=Category.ACCESSIBILITY,
                            preconditions=(),
                            steps=(Goto(page),),
                            expected=Accessible(aspect, "WCAG 2.2 criteria 1.1.1, 2.1.1, 2.4.7 and 4.1.2"),
                            severity=severity,
                            severity_reason=why,
                        )
                    )
            if page in target.scroll_budgets_ms:
                cases.append(
                    Case(
                        key=f"scroll:{page}:{viewport}",
                        page=page,
                        viewport=viewport,
                        category=Category.PERFORMANCE,
                        preconditions=(),
                        steps=(Goto(page),),
                        expected=ScrollsSmoothly(target.scroll_budgets_ms[page], "Declared scroll budget"),
                        severity=Severity.MAJOR,
                        severity_reason="Scrolling visibly stalls, though the page stays usable",
                    )
                )
    return cases
