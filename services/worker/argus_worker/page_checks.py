"""Checks that hold for any page, whatever it is about. Limits come from published guidance."""

from playwright.sync_api import Page

from .accessibility import DESCRIBE

SHIFT_LIMIT = 0.1  # web.dev, a good Cumulative Layout Shift. It does not depend on the machine's speed
ANSWER_MS = 1800  # web.dev, a poor Time to First Byte. Lab timings vary, so only poor values count
FREEZE_MS = 500  # web.dev, a poor Interaction to Next Paint
SETTLE_MS = 2000
MAX_MENUS = 5

SHOWN = """const shown = (e) => {
  const box = e.getBoundingClientRect();
  return box.width > 1 && box.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true});
};"""
# Pictures still waiting to load, such as lazy ones further down, are not judged.
IMAGES = "async () => {" + DESCRIBE + SHOWN + """
  const failed = [];
  for (const image of document.images) {
    if (!image.complete || image.naturalWidth || !image.currentSrc || !shown(image)) continue;
    await image.decode().catch(() => failed.push((image.alt ? `img "${image.alt.slice(0, 60)}"` : describe(image))));
  }
  return {wrong: failed};
}"""
# A control counts as covered only when nothing of it, its label or its surroundings can be pressed.
COVERED = "() => {" + DESCRIBE + SHOWN + """
  const wrong = [], x = scrollX, y = scrollY;
  const dialog = [...document.querySelectorAll("dialog[open], [aria-modal=true]")].filter(shown).at(-1);
  const controls = (dialog || document).querySelectorAll("a[href], button, input, select, textarea, summary, [role=button]");
  // A floating bar with its own button, such as a cookie notice, can be put away.
  const dismissible = (hit) => {
    for (let n = hit; n && n !== document.body; n = n.parentElement) {
      if (getComputedStyle(n).position === "fixed") return !!n.querySelector("button, [role=button]");
    }
    return false;
  };
  for (const e of [...controls].slice(0, 500)) {
    if (!shown(e) || e.matches(":disabled") || e.closest("[inert], [aria-hidden=true]")) continue;
    e.scrollIntoView({block: "center", inline: "center", behavior: "instant"});
    const box = e.getBoundingClientRect();
    const mine = (hit) => !hit || e.contains(hit) || dismissible(hit) || hit.contains(e) || [...(e.labels || [])].some((l) => l.contains(hit))
      || (e.href && hit.closest("a")?.href === e.href);
    const points = [[0.5, 0.5], [0.2, 0.25], [0.8, 0.25], [0.2, 0.75], [0.8, 0.75]];
    if (points.every(([h, v]) => !mine(document.elementFromPoint(box.left + box.width * h, box.top + box.height * v)))) {
      wrong.push(describe(e));
    }
  }
  scrollTo({left: x, top: y, behavior: "instant"});
  return {wrong};
}"""
# Whole lines of text below the edge of a box that cannot be scrolled. Deliberate previews are left alone.
CLIPPED = "() => {" + DESCRIBE + SHOWN + """
  const wrong = [];
  for (const e of document.body.querySelectorAll("*")) {
    if (e.scrollHeight <= e.clientHeight + 4 || e.clientHeight < 16 || e.clientWidth < 16) continue;
    const style = getComputedStyle(e);
    if (!["hidden", "clip"].includes(style.overflowY) || style.webkitLineClamp !== "none" || !shown(e)) continue;
    if (e.closest("[aria-hidden=true]") || e.parentElement?.querySelector("[aria-expanded], summary")) continue;
    const bottom = e.getBoundingClientRect().top + e.clientTop + e.clientHeight;
    const walker = document.createTreeWalker(e, NodeFilter.SHOW_TEXT);
    const range = document.createRange();
    let hidden = false;
    while (!hidden && walker.nextNode()) {
      const node = walker.currentNode;
      if (!node.data.trim() || !shown(node.parentElement) || node.parentElement.closest("[aria-hidden=true]")) continue;
      range.selectNodeContents(node);
      hidden = [...range.getClientRects()].some((r) => r.height > 1 && r.top >= bottom - 2);
    }
    if (hidden && !wrong.some((w) => w.contains(e))) wrong.push(e);
  }
  return {wrong: wrong.map(describe)};
}"""
SHIFT = """(settle) => {
  const load = performance.getEntriesByType("navigation")[0]?.loadEventEnd;
  if (!load || performance.now() < load + settle) return null;
  if (!window.__argusShift) {
    window.__argusShift = {total: 0};
    new PerformanceObserver((list) => {
      for (const entry of list.getEntries()) if (!entry.hadRecentInput) window.__argusShift.total += entry.value;
      window.__argusShift.ready = true;
    }).observe({type: "layout-shift", buffered: true});
    setTimeout(() => { window.__argusShift.ready = true; }, 200);
  }
  return window.__argusShift.ready ? {total: window.__argusShift.total} : null;
}"""
ANSWER = """() => {
  const entry = performance.getEntriesByType("navigation")[0];
  return entry && entry.responseStart ? {ms: entry.responseStart - entry.requestStart} : null;
}"""
WATCH = """() => {
  window.__argusSlow = 0;
  new PerformanceObserver((list) => {
    for (const entry of list.getEntries()) window.__argusSlow = Math.max(window.__argusSlow, entry.duration);
  }).observe({type: "event", durationThreshold: 104});
  return true;
}"""
# Two frames after the press, its event entry has been delivered.
SLOWEST = """() => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(
  () => setTimeout(() => done({ms: window.__argusSlow}), 100))))"""


def slow_menus(page: Page, read, observe) -> list[tuple[str, float]]:
    """Open each closed menu or disclosure, the only controls that policy lets a check press."""
    from .planner import RulePlanner
    from .policy import check_press

    read(page, WATCH)
    slow, pressed = [], []
    for revision in range(MAX_MENUS):
        seen = observe(page, revision)
        action = RulePlanner().propose(seen, pressed)
        if action is None:
            break
        control = check_press(action, seen)
        pressed.append(control)
        page.locator("button, [role=button], summary").nth(control.index).click(timeout=5000)
        taken = read(page, SLOWEST)["ms"]
        if taken > FREEZE_MS:
            slow.append((control.name, taken))
        read(page, "() => { window.__argusSlow = 0; return true; }")
    return slow
