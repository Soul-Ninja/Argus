"""Decide what to explore and which cases to run. No model is involved."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Protocol

from .policy import Control, Observation, Press
from .records import Case, Category, FitsViewport, Goto, PageCheck, Responds, ScrollsSmoothly, Severity


BOTH, DESKTOP = ("desktop", "mobile"), ("desktop",)
WCAG, VITALS, LAYOUT = "WCAG 2.2 criteria 1.1.1, 2.1.1, 2.4.7 and 4.1.2", "web.dev metric limits", "Content should be usable"
# Checks that only look at a page come first, so they can share one load of it.
PAGE_CHECKS = {
    "speed": (Category.PERFORMANCE, Severity.MINOR, "Visitors wait before anything appears", DESKTOP, VITALS),
    "shift": (Category.PERFORMANCE, Severity.MINOR, "Content moves while visitors read or aim", BOTH, VITALS),
    "images": (Category.VISUAL, Severity.MINOR, "Pictures are missing", DESKTOP, LAYOUT),
    "names": (Category.ACCESSIBILITY, Severity.MINOR, "Screen reader users are not told what these are", BOTH, WCAG),
    "clipped": (Category.VISUAL, Severity.MINOR, "Visitors cannot read all of the text", BOTH, LAYOUT),
    "covered": (Category.VISUAL, Severity.MAJOR, "Visitors cannot press these controls", BOTH, LAYOUT),
    "keyboard": (Category.ACCESSIBILITY, Severity.MAJOR, "Keyboard users cannot use these controls", DESKTOP, WCAG),
    "focus": (Category.ACCESSIBILITY, Severity.MINOR, "Keyboard users cannot see where they are", DESKTOP, WCAG),
    "interaction": (Category.PERFORMANCE, Severity.MINOR, "The page freezes when a menu opens", BOTH, VITALS),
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


def plan_cases(
    target: Target, loaded: Sequence[str], unreachable: Sequence[str], menus: Mapping[str, Sequence[str]] = {}
) -> list[Case]:
    """Journeys first, then checks whose meaning does not depend on the site. `menus` maps pages to viewports."""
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
            for aspect, (category, severity, why, viewports, source) in PAGE_CHECKS.items():
                if viewport not in viewports or (aspect == "interaction" and viewport not in menus.get(page, ())):
                    continue
                cases.append(
                    Case(
                        key=f"{aspect}:{page}:{viewport}",
                        page=page,
                        viewport=viewport,
                        category=category,
                        preconditions=(),
                        steps=(Goto(page),),
                        expected=PageCheck(aspect, source),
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
