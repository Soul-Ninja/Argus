"""Find the pages of a site through links, its sitemap and menus."""

import re
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field

from playwright.sync_api import Error, Page, TimeoutError

from .monitor import Monitor
from .planner import Planner
from .policy import Control, Observation, PolicyError, canonical, check_press, is_template
from .routes import unvisited_patterns
from .runner import ACTION_TIMEOUT_MS, Runner, read

MAX_VARIANTS = 5  # Query variants of one path, so filters and pagination cannot run forever
CONTROLS = "button, [role=button], summary"
OBSERVE = """(selector) => ({
  links: [...document.querySelectorAll("a[href]")].map((a) => a.href),
  controls: [...document.querySelectorAll(selector)].map((element, index) => ({
    index,
    name: (element.getAttribute("aria-label") || element.innerText || "").trim().slice(0, 80),
    expanded: element.matches("summary") ? element.parentElement.open
      : element.hasAttribute("aria-expanded") ? element.getAttribute("aria-expanded") === "true" : null,
    visible: element.checkVisibility() && !element.disabled,
  })).filter((control) => control.visible),
})"""


@dataclass
class PageEntry:
    url: str
    source: str  # start, declared, sitemap, link, menu or repository
    found_on: str | None
    status: str = "queued"  # then loaded, unreachable, redirected, not_visited or not_deployed
    reason: str | None = None
    aliases: list[str] = field(default_factory=list)
    menus: list[str] = field(default_factory=list)  # Viewports in which something could be opened


@dataclass
class Inventory:
    pages: dict[str, PageEntry] = field(default_factory=dict)
    skipped: dict[str, str] = field(default_factory=dict)
    templates: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    truncated: list[str] = field(default_factory=list)

    def add(self, href: str, base_url: str, source: str, found_on: str | None = None) -> str | None:
        """Record a link. Returns its page name if this is a new page."""
        try:
            page = canonical(href, base_url)
        except ValueError as error:
            self.skipped.setdefault(re.split(r"[?#]", href)[0], str(error))
            return None
        if is_template(page):
            if page not in self.templates:
                self.templates.append(page)
            return None
        seen_as = href.removeprefix(base_url) or "/"
        if entry := self.pages.get(page):
            # Tracking values may be personal, so only the address before them is kept.
            alias = re.sub(r"\?.*", "?…", seen_as)
            if seen_as != page and alias not in entry.aliases:
                entry.aliases.append(alias)
            if entry.status == "not_deployed" and source in ("link", "menu"):
                entry.status, entry.source, entry.found_on = "unreachable", source, found_on  # A broken link after all
            return None
        path = page.split("?")[0]
        if "?" in page and sum(p.startswith(f"{path}?") for p in self.pages) >= MAX_VARIANTS:
            self.skipped.setdefault(page, f"Only {MAX_VARIANTS} variants of {path} are tested")
            return None
        self.pages[page] = PageEntry(page, source, found_on)
        return page

    def with_status(self, *statuses: str) -> tuple[str, ...]:
        return tuple(p.url for p in self.pages.values() if p.status in statuses)

    @property
    def in_scope(self) -> tuple[str, ...]:
        return self.with_status("queued", "loaded", "unreachable", "not_visited")


def discover(
    runner: Runner,
    viewports: tuple[str, ...],
    declared: tuple[str, ...],
    planner: Planner,
    *,
    page_targets: int,
    actions_per_page: int,
    deadline: float,
    monitor: Monitor,
    routes: Sequence[str] = (),
) -> Inventory:
    inventory = Inventory()
    inventory.add("/", runner.base_url, "start")
    for page in declared:
        inventory.add(page, runner.base_url, "declared")
    for location in runner.sitemap():
        inventory.add(location, runner.base_url, "sitemap")

    queue = deque(inventory.pages)
    visited = 0
    unlinked = [r for r in routes if not is_template(r)]
    while queue or unlinked:
        if not queue:  # The site itself comes first, so its links keep their own source
            queue.extend(p for r in unlinked if (p := inventory.add(r, runner.base_url, "repository")))
            unlinked = []
            continue
        entry = inventory.pages[queue.popleft()]
        if stop := monitor.stop_reason():
            entry.status, entry.reason = "not_visited", stop
        elif (visited + 1) * len(viewports) > page_targets:
            entry.status, entry.reason = "not_visited", "The page limit was reached"
        elif time.monotonic() > deadline:
            entry.status, entry.reason = "not_visited", "The time limit was reached"
        if entry.status == "not_visited":
            if entry.reason not in inventory.truncated:
                inventory.truncated.append(entry.reason)
            continue
        visited += 1
        for viewport in viewports:
            queue.extend(_visit(runner, inventory, entry, viewport, planner, actions_per_page))
            if entry.status != "loaded":
                break
        monitor.emit("page.visited", {"page": entry.url, "status": entry.status, "source": entry.source})
    inventory.templates += [r for r in unvisited_patterns(routes, inventory.pages) if r not in inventory.templates]
    return inventory


def _visit(
    runner: Runner, inventory: Inventory, entry: PageEntry, viewport: str, planner: Planner, limit: int
) -> list[str]:
    context, blocked = runner.new_context(viewport, writes=False)
    try:
        page = context.new_page()
        try:
            response = page.goto(runner.base_url + entry.url, timeout=ACTION_TIMEOUT_MS)
        except Error as error:
            entry.status = "unreachable"
            if blocked:
                entry.reason = f"Refused by policy: {blocked[0]}"
            elif isinstance(error, TimeoutError):
                entry.reason = "It did not load in time"
            else:
                entry.reason = "The connection failed"
            return []
        if response and response.status >= 400:
            entry.status, entry.reason = "unreachable", f"HTTP {response.status}"
            if entry.source == "repository" and response.status in (404, 410):
                entry.status = "not_deployed"  # Nothing on the site leads here, so it may run another version
            return []
        landed = canonical(page.url, runner.base_url)
        if landed != entry.url:
            entry.status, entry.reason = "redirected", f"Redirects to {landed}"
            new = inventory.add(landed, runner.base_url, entry.source, entry.url)
            return [new] if new else []
        entry.status = "loaded"
        try:
            return _explore(page, runner.base_url, inventory, entry, viewport, planner, limit)
        except Error:
            inventory.truncated.append(f"Exploring {entry.url} on {viewport} stopped early")
            return []
    finally:
        runner.close(context)


def _explore(
    page: Page, base_url: str, inventory: Inventory, entry: PageEntry, viewport: str, planner: Planner, limit: int
) -> list[str]:
    found: list[str] = []
    pressed: list[Control] = []
    taken: set[tuple] = set()
    for revision in range(limit + 1):
        observation = _observe(page, base_url, revision)
        for link in observation.links:
            if new := inventory.add(link, base_url, "menu" if pressed else "link", entry.url):
                found.append(new)
        if observation.page != entry.url:
            break  # The control navigated; that page is explored in its own turn
        action = planner.propose(observation, pressed)
        if action is None:
            break
        try:
            control = check_press(action, observation)
        except PolicyError as error:
            inventory.notes.append(f"Refused on {entry.url}: {error}")
            break
        state = tuple((c.name, c.expanded) for c in observation.controls), observation.links
        if (state, control.name) in taken:
            inventory.notes.append(f'Stopped a loop on {entry.url} at "{control.name}"')
            break
        if revision == limit:
            inventory.truncated.append(f"The action limit was reached on {entry.url}")
            break
        taken.add((state, control.name))
        pressed.append(control)
        try:
            page.locator(CONTROLS).nth(control.index).click(timeout=ACTION_TIMEOUT_MS)
            if viewport not in entry.menus:
                entry.menus.append(viewport)
        except TimeoutError:
            inventory.notes.append(f'Could not press "{control.name}" on {entry.url}')
    return found


def _observe(page: Page, base_url: str, revision: int) -> Observation:
    seen = read(page, OBSERVE, CONTROLS)
    try:
        here = canonical(page.url, base_url)
    except ValueError:
        here = "(outside)"
    controls = tuple(
        Control(f"{revision}.{c['index']}", c["index"], c["name"], c["expanded"]) for c in seen["controls"]
    )
    return Observation(revision, here, controls, tuple(seen["links"]))
