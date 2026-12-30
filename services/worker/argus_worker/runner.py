"""Run cases in a real browser and record what happened.

A loopback fixture is opened directly. A website is opened only through the network gate,
which exists only inside the containers described in docs/ARCHITECTURE.md.
"""

import hashlib
import re
import statistics
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Error, Page, Response, TimeoutError, sync_playwright

from . import accessibility
from .policy import request_violation
from .records import (
    Accessible,
    Action,
    ActionRecord,
    Attempt,
    AttemptResult,
    Case,
    CaseResult,
    Click,
    Fill,
    FitsViewport,
    Goto,
    RequestRecord,
    Responds,
    ScrollsSmoothly,
    Visible,
    resolve,
)

VIEWPORTS = {
    "desktop": {"viewport": {"width": 1440, "height": 900}},
    "mobile": {"viewport": {"width": 375, "height": 812}, "is_mobile": True, "has_touch": True},
}
ACTION_TIMEOUT_MS = 5000
ALERT_TIMEOUT_MS = 500
PROBE_TIMEOUT_MS = 10000
SITE_PAUSE_SECONDS = 1  # Between page visits to a real website
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
QUERY = re.compile(r"(https?://[^\s?#]+)[?#]\S*")

OVERFLOW = """() => {
  const root = document.documentElement;
  const extra = root.scrollWidth - root.clientWidth;
  let widest = null;
  for (const element of extra > 1 ? document.body.querySelectorAll("*") : []) {
    const right = element.getBoundingClientRect().right;
    if (!widest || right > widest.right) widest = {right, tag: element.tagName.toLowerCase(),
      text: (element.innerText || "").trim().slice(0, 60)};
  }
  return {extra, width: root.clientWidth, widest};
}"""
# Runs on the page's own clock. Python only waits for the result, so a frozen page times out.
START_SCROLL = """() => {
  const result = {blocking_ms: 0, worst_frame_ms: 0, layout_shift: 0, scrolled_px: 0};
  const observer = new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) {
      if (entry.entryType === "longtask") result.blocking_ms += entry.duration;
      else if (!entry.hadRecentInput) result.layout_shift += entry.value;
    }
  });
  observer.observe({entryTypes: ["longtask", "layout-shift"]});
  const start = window.scrollY;
  let last = performance.now(), frames = 0;
  const step = (now) => {
    result.worst_frame_ms = Math.max(result.worst_frame_ms, now - last);
    last = now;
    if (frames++ < 40) {
      if (frames % 5 === 0) window.scrollBy({top: 400, behavior: "instant"});
      requestAnimationFrame(step);
      return;
    }
    result.scrolled_px = window.scrollY - start;
    setTimeout(() => { observer.disconnect(); window.__argusScroll = result; }, 100);
  };
  requestAnimationFrame(step);
  return true;
}"""


def read(page: Page, script: str, arg: object = None, timeout: int = ACTION_TIMEOUT_MS):
    """Evaluate one of our own scripts. Unlike page.evaluate, this times out on a frozen page."""
    return page.wait_for_function(script, arg=arg, timeout=timeout, polling=50).json_value()


def file_stem(key: str) -> str:
    """A safe file name for a case. The hash keeps similar keys apart."""
    slug = re.sub(r"[^a-z0-9.]+", "-", key.lower()).strip("-")
    return f"{slug[:80]}-{hashlib.sha256(key.encode()).hexdigest()[:6]}"


class Runner:
    """Owns one browser. Every attempt gets a fresh context, and a crashed browser is replaced."""

    def __init__(self, base_url: str, reset: Callable[[], None], evidence_dir: Path,
                 proxy: str | None = None, asset_hosts: Sequence[str] = ()):
        if proxy is None and urlsplit(base_url).hostname != "127.0.0.1":
            raise ValueError("Only loopback fixtures can be tested without the network gate")
        if proxy and not base_url.startswith("https://"):
            raise ValueError("Only HTTPS websites can be tested through the network gate")
        self._proxy, self._asset_hosts = proxy, asset_hosts
        self.base_url = base_url
        self.reset = reset
        self.evidence_dir = evidence_dir
        self._browser = None

    def __enter__(self) -> "Runner":
        self._playwright = sync_playwright().start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop_browser()
        self._playwright.stop()

    def _stop_browser(self) -> None:
        browser, self._browser = self._browser, None
        if browser and browser.is_connected():
            browser.close()

    def _start_browser(self):
        if self._browser is None or not self._browser.is_connected():
            reachable = urlsplit(self._proxy or self.base_url).hostname
            self._browser = self._playwright.chromium.launch(
                chromium_sandbox=True,
                # Also covers redirects, which request interception does not see.
                args=[f"--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE {reachable}"],
                # Without the bypass rule Chromium would open loopback addresses directly.
                proxy={"server": self._proxy, "bypass": "<-loopback>"} if self._proxy else None,
            )
        return self._browser

    def new_context(self, viewport: str, *, writes: bool) -> tuple[BrowserContext, list[str]]:
        """Returns the context and a live list of requests that policy refused."""
        if self._proxy:
            time.sleep(SITE_PAUSE_SECONDS)
        context = self._start_browser().new_context(
            **VIEWPORTS[viewport], service_workers="block", accept_downloads=False
        )
        blocked: list[str] = []

        def note(request) -> str | None:
            kind = request.resource_type
            reason = request_violation(request.url, request.method, self.base_url, writes, kind, self._asset_hosts)
            if reason and kind != "ping":  # A page never sees whether its beacon arrived, so results still count
                url = urlsplit(request.url)
                blocked.append(f"{request.method} {url.hostname}{url.path} ({reason})")
            return reason

        def gate(route) -> None:
            if note(route.request):
                route.abort("blockedbyclient")
            else:
                route.continue_()

        context.route("**/*", gate)
        context.on("request", lambda request: note(request) if request.redirected_from else None)
        return context, blocked

    def close(self, context: BrowserContext) -> None:
        try:
            context.close()
        except Error:
            self._stop_browser()

    def sitemap(self) -> list[str]:
        request = self._playwright.request.new_context(
            proxy={"server": self._proxy} if self._proxy else None
        )
        try:
            response = request.get(f"{self.base_url}/sitemap.xml", max_redirects=0, timeout=ACTION_TIMEOUT_MS)
            return re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", response.text()) if response.ok else []
        except Error:
            return []
        finally:
            request.dispose()

    def run_case(self, case: Case) -> CaseResult:
        """Attempt a case, replaying a contradicted expectation once from a clean state."""
        attempts = [self._attempt(1, case)]
        if attempts[0].result is AttemptResult.CONTRADICTED:
            attempts.append(self._attempt(2, case))
        outcome, reason = resolve(attempts)
        return CaseResult(case, outcome, reason, attempts)

    def _attempt(self, number: int, case: Case) -> Attempt:
        attempt = Attempt(number, AttemptResult.RUNNER_ERROR, "The attempt did not finish")
        try:
            self.reset()
        except Exception as error:
            attempt.result = AttemptResult.PREREQUISITE_MISSING
            attempt.reason = f"The fixture could not be reset ({type(error).__name__})"
            return attempt
        try:
            attempt.browser_version = self._start_browser().version
            context, attempt.blocked_requests = self.new_context(case.viewport, writes=case.writes)
            try:
                self._observe(context, attempt, case)
            finally:
                self.close(context)
        except Exception as error:
            # Anything unexpected here is our failure, never evidence about the site.
            attempt.result = AttemptResult.RUNNER_ERROR
            attempt.reason = f"The browser runner failed: {_first_line(error, case)}"
        if attempt.result is AttemptResult.RUNNER_ERROR:
            self._stop_browser()
        return attempt

    def _observe(self, context: BrowserContext, attempt: Attempt, case: Case) -> None:
        page = context.new_page()
        crashed: list[bool] = []

        def record(request, status: int | None) -> None:
            attempt.requests.append(RequestRecord(request.method, urlsplit(request.url).path, status))

        page.on("crash", lambda _: crashed.append(True))
        page.on("pageerror", lambda error: attempt.page_errors.append(_sanitize(error.message, case)))
        page.on("response", lambda response: record(response.request, response.status))
        page.on("requestfailed", lambda request: record(request, None))

        attempt.result, attempt.reason = _judge(page, attempt, case, self.base_url)
        if crashed or not context.browser.is_connected():
            attempt.result, attempt.reason = AttemptResult.RUNNER_ERROR, "The browser crashed"
            return
        if attempt.blocked_requests and attempt.result is not AttemptResult.SATISFIED:
            attempt.result = AttemptResult.POLICY_BLOCKED
            attempt.reason = f"Policy refused {attempt.blocked_requests[0]}, so the result cannot be trusted"
        if attempt.result is AttemptResult.PREREQUISITE_MISSING:
            return  # Only the browser's own error page is showing

        if attempt.result is not AttemptResult.SATISFIED:
            attempt.alerts = _alerts(page, case)
        name = f"{file_stem(case.key)}-{attempt.number}.png"
        self.evidence_dir.mkdir(parents=True, exist_ok=True)
        try:
            page.screenshot(
                path=self.evidence_dir / name,
                mask=[page.locator("input, textarea, select")],
                timeout=ACTION_TIMEOUT_MS,
            )
            attempt.screenshot = name
        except Error:
            pass  # The record shows screenshot as null. The observed result still stands.


def _alerts(page: Page, case: Case) -> list[str]:
    """Read visible alerts one at a time, because bulk reads never time out on a frozen page."""
    alerts = page.get_by_role("alert").filter(has_text=re.compile(r"\S"))
    texts: list[str] = []
    try:
        while len(texts) < 5:
            texts.append(_sanitize(alerts.nth(len(texts)).inner_text(timeout=ALERT_TIMEOUT_MS), case))
    except Error:
        pass  # No more alerts, or the page stopped responding
    return texts


def _judge(page: Page, attempt: Attempt, case: Case, base_url: str) -> tuple[AttemptResult, str]:
    start = time.monotonic()
    response: Response | None = None
    for index, action in enumerate(case.steps, 1):
        began = time.monotonic()
        failure = None
        try:
            response = _perform(page, action, base_url) or response
        except TimeoutError:
            failure = AttemptResult.INTERACTION_FAILED, f"Could not complete: {_describe(action)}"
        except Error as error:
            if not isinstance(action, Goto) or "net::ERR_" not in error.message:
                raise
            failure = AttemptResult.PREREQUISITE_MISSING, f"The target is unreachable at {action.path}"
        attempt.actions.append(
            ActionRecord(
                id=f"a{index}",
                summary=_describe(action),
                started_ms=round(1000 * (began - start), 1),
                duration_ms=round(1000 * (time.monotonic() - began), 1),
                ok=failure is None,
            )
        )
        if failure:
            return failure

    match case.expected:
        case Visible(role, name, within_ms):
            try:
                page.get_by_role(role, name=name, exact=True).wait_for(timeout=within_ms)
            except TimeoutError:
                return AttemptResult.CONTRADICTED, f"Expected {case.expected}, but it did not appear"
            return AttemptResult.SATISFIED, f'Found {role} "{name}"'
        case Responds():
            if response is None:
                return AttemptResult.METRIC_UNAVAILABLE, "The page reported no response"
            contradicted = response.status >= 400
            return _result(contradicted), f"The page responded with HTTP {response.status}"
        case FitsViewport():
            return _judge_width(page, case)
        case ScrollsSmoothly():
            return _judge_scroll(page, attempt, case.expected)
        case Accessible(aspect):
            return _judge_accessibility(page, case, aspect)
    raise TypeError(f"Unsupported expectation {type(case.expected).__name__}")


def _result(contradicted: bool) -> AttemptResult:
    return AttemptResult.CONTRADICTED if contradicted else AttemptResult.SATISFIED


def _judge_width(page: Page, case: Case) -> tuple[AttemptResult, str]:
    try:
        seen = read(page, OVERFLOW)
    except TimeoutError:
        return AttemptResult.METRIC_UNAVAILABLE, "The page layout could not be measured"
    if seen["extra"] <= 1:
        return AttemptResult.SATISFIED, f"The page fits its {seen['width']} px viewport"
    widest = seen["widest"]
    cause = f' The widest element is {widest["tag"]} "{_sanitize(widest["text"], case)}"' if widest else ""
    return (
        AttemptResult.CONTRADICTED,
        f"The page is {seen['extra']} px wider than its {seen['width']} px viewport.{cause}",
    )


def _judge_accessibility(page: Page, case: Case, aspect: str) -> tuple[AttemptResult, str]:
    try:
        if aspect == "names":
            wrong, problem = accessibility.unnamed(page), "Without a name"
            read(page, "() => true")
        else:
            seen = accessibility.walk(page, read)
            if seen is None:
                return AttemptResult.METRIC_UNAVAILABLE, "The page has too many controls to walk through with Tab"
            wrong, problem = {
                "keyboard": (seen["missed"], "Not reachable with Tab"), "focus": (seen["plain"], "No visible focus on"),
            }[aspect]
    except TimeoutError:
        return AttemptResult.METRIC_UNAVAILABLE, "The page stopped responding while its controls were checked"
    if not wrong:
        return AttemptResult.SATISFIED, f"The page has {case.expected}"
    shown = ", ".join(_sanitize(name, case) for name in wrong[: accessibility.MAX_NAMED])
    more = f" and {len(wrong) - accessibility.MAX_NAMED} more" if len(wrong) > accessibility.MAX_NAMED else ""
    return AttemptResult.CONTRADICTED, f"{problem}: {shown}{more}"


def _judge_scroll(page: Page, attempt: Attempt, expected: ScrollsSmoothly) -> tuple[AttemptResult, str]:
    url = page.url
    try:
        for index in range(expected.runs):
            if index:
                # A plain reload restores the scroll position, leaving less page to scroll.
                page.goto("about:blank", timeout=ACTION_TIMEOUT_MS)
                page.goto(url, timeout=ACTION_TIMEOUT_MS)
            read(page, START_SCROLL)
            sample = read(page, "() => window.__argusScroll", timeout=PROBE_TIMEOUT_MS)
            attempt.measurements.append({name: round(value, 3) for name, value in sample.items()})
    except TimeoutError:
        return AttemptResult.METRIC_UNAVAILABLE, "Scrolling could not be measured"
    distances = {m["scrolled_px"] for m in attempt.measurements}
    if len(distances) != 1 or 0 in distances:
        return AttemptResult.METRIC_UNAVAILABLE, "The page did not scroll the same distance in every sample"
    median = statistics.median(m["blocking_ms"] for m in attempt.measurements)
    compared = "over" if median > expected.budget_ms else "within"
    return (
        _result(median > expected.budget_ms),
        f"Scrolling blocked the page for {median:.0f} ms, {compared} the {expected.budget_ms} ms budget "
        f"(lab median of {expected.runs})",
    )


def _perform(page: Page, action: Action, base_url: str) -> Response | None:
    match action:
        case Goto(path):
            if not path.startswith("/") or path.startswith("//"):
                raise ValueError("Navigation must stay on the target origin")
            return page.goto(base_url + path, timeout=ACTION_TIMEOUT_MS)
        case Click(role, name):
            page.get_by_role(role, name=name, exact=True).click(timeout=ACTION_TIMEOUT_MS)
        case Fill(label, value):
            page.get_by_label(label, exact=True).fill(value, timeout=ACTION_TIMEOUT_MS)
        case _:
            raise TypeError(f"Unsupported action {type(action).__name__}")


def _describe(action: Action) -> str:
    match action:
        case Goto(path):
            return f"Open {path}"
        case Click(role, name):
            return f'Click {role} "{name}"'
        case Fill(label, _):
            return f'Fill "{label}" with [redacted]'
    return type(action).__name__


def _sanitize(text: str, case: Case) -> str:
    for step in case.steps:
        if isinstance(step, Fill) and step.value:
            text = text.replace(step.value, "[redacted]")
    return EMAIL.sub("[redacted]", QUERY.sub(r"\1?[redacted]", text)).strip()


def _first_line(error: Exception, case: Case) -> str:
    lines = _sanitize(str(error), case).splitlines()
    return lines[0] if lines else type(error).__name__
