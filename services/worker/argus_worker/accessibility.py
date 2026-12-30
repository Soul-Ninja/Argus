"""Three checks a browser can settle: names, keyboard reach and visible focus. Not a compliance audit."""

import re

from playwright.sync_api import Page, TimeoutError

CONTROLS = ("button", "link", "textbox", "searchbox", "checkbox", "radio", "combobox", "switch", "slider")
UNNAMED = re.compile(r"^\s*$")
MAX_NAMED = 5
MAX_STOPS = 300  # Tab presses per page
SEARCH_MS = 500
STEP_MS = 2000

DESCRIBE = """const describe = (e) => {
  const cut = (s) => (s || "").trim().replace(/\\s+/g, " ").slice(0, 60);
  const what = cut(e.getAttribute("aria-label") || e.innerText) || cut(e.id && "#" + e.id) || cut(e.name)
    || cut((e.getAttribute("href") || "").split(/[?#]/)[0]) || cut(typeof e.className === "string" && "." + e.className.split(" ")[0]);
  return e.tagName.toLowerCase() + (what && what !== "." ? ` "${what}"` : "");
};"""
# Finds what a keyboard should reach, then notes how each control looks before anything has focus.
PREPARE = "() => {" + DESCRIBE + """
  const still = new CSSStyleSheet();  // Otherwise a focus style can still be fading in when it is read
  still.replaceSync("*, ::before, ::after { transition: none !important; animation: none !important; }");
  document.adoptedStyleSheets = [...document.adoptedStyleSheets, still];
  document.querySelectorAll("iframe").forEach((f) => { f.tabIndex = -1; });  // Frames are not tested
  document.activeElement?.blur?.();
  const shown = (e) => {
    const box = e.getBoundingClientRect();
    return e.isConnected && box.width > 1 && box.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true});
  };
  const dialog = [...document.querySelectorAll("dialog[open], [aria-modal=true]")].filter(shown).at(-1);
  const all = [...(dialog || document).querySelectorAll("a[href], button, input, select, textarea, summary, "
    + "[role=button], [role=link], [role=checkbox], [role=switch], [role=combobox], [role=textbox]")];
  // Arrow keys move inside these, so only one of their parts takes Tab.
  const grouped = "[role=tablist], [role=menu], [role=menubar], [role=listbox], [role=radiogroup], [role=tree], [role=grid], [role=toolbar]";
  const items = all.filter((e) => shown(e) && !e.matches(":disabled, [aria-disabled=true], input[type=radio]")
    && !e.closest(`[inert], [aria-hidden=true], ${grouped}`) && !all.includes(e.parentElement?.closest("a, button, [role=button], [role=link]"))
    // A second link to the same place may be left out on purpose.
    && !(e.tabIndex < 0 && e.href && all.some((o) => o.href === e.href && o.tabIndex >= 0)));
  const look = (e) => {
    const near = [e, e.parentElement, e.parentElement?.parentElement, ...[...e.children].slice(0, 5)].filter(Boolean);
    return near.flatMap((n) => [null, "::before", "::after"].map((part) => {
      const s = getComputedStyle(n, part);
      return [s.outlineStyle === "none" || s.outlineWidth === "0px" ? "" : s.outlineStyle + s.outlineWidth + s.outlineColor,
        s.boxShadow, s.border, s.backgroundColor, s.backgroundImage, s.color, s.textDecoration, s.opacity, s.transform,
        s.display, s.content, s.fontWeight].join("|");
    })).join("~");
  };
  window.__argusKeys = {items, before: items.map(look), look, shown, describe, seen: new Set(), stops: new Set(), plain: new Set()};
  return items.length + 1;
}"""
STOP = """() => {
  const k = window.__argusKeys, e = document.activeElement;
  if (!e || e === document.body || e === document.documentElement) return "outside";
  if (k.stops.has(e)) return "again";
  k.stops.add(e);
  const i = k.items.indexOf(e);
  if (i >= 0) {
    k.seen.add(i);
    if (k.look(e) === k.before[i]) k.plain.add(i);
  }
  return "new";
}"""
RESULT = """() => {
  const k = window.__argusKeys, names = (list) => list.map((i) => k.describe(k.items[i]));
  // Controls the page removed or hid during the walk cannot be judged.
  return {total: k.items.length, plain: names([...k.plain]),
    missed: names(k.items.map((_, i) => i).filter((i) => !k.seen.has(i) && k.shown(k.items[i])))};
}"""


def unnamed(page: Page) -> list[str]:
    """Visible controls and images that a screen reader could not name."""
    found = page.locator("img").and_(page.get_by_role("img", name=UNNAMED))
    for role in CONTROLS:
        found = found.or_(page.get_by_role(role, name=UNNAMED))
    names: list[str] = []
    try:
        while len(names) < MAX_NAMED:
            names.append(found.nth(len(names)).evaluate("(e) => {" + DESCRIBE + "return describe(e); }", timeout=SEARCH_MS))
    except TimeoutError:
        pass  # No more of them. The caller checks that the page still answers
    return names


def walk(page: Page, read) -> dict | None:
    """Press Tab through the page. None when it has too many stops to finish."""
    if read(page, PREPARE) > MAX_STOPS:
        return None
    outside, stop = 0, "outside"
    for _ in range(MAX_STOPS + 1):
        page.locator("body" if stop == "outside" else ":focus").last.press("Tab", timeout=STEP_MS)
        stop = read(page, STOP)
        outside += stop == "outside"
        if stop == "again" or outside > 1:
            return read(page, RESULT)
    return None
