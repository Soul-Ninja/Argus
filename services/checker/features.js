/** Uses the features of a website, one test in one browser window, a step at a time. See agent.js for what may be done. */
import { MAX_STEPS, NoMind, allow, decide, describe, doubt, keyOf, review } from "./agent.js";
import { sameSite } from "./rules.js";
import { LOAD_MS, click, openTab, pathOf, pause, settle } from "./tab.js";

const BUDGET_MS = 150_000; // Of browser time for all tests together
const AT_ONCE = 8; // Mostly they wait for the AI, so many fit into one browser
const PROBLEM = /\b(error|went wrong|failed|couldn.?t|could not|can.?t be|unable to|try again|not found|unavailable|not supported)\b/i;
const NEEDS_ACCOUNT = /to \w+,? (sign|log) ?in|needs? an account|(sign|log) ?in (to|before|first)|(create|make) an account to|must be (signed|logged) in|please (sign|log) ?in/i;

/** What a person would notice on the page, and every control with a number. The controls are kept for the next step. */
export const STATE = `(() => {
  const tidy = (s) => (s || "").replace(/\\s+/g, " ").trim(), inside = (s, e) => e.matches(s) ? e : e.closest(s);
  const shown = (e) => { const b = e.getBoundingClientRect(); return b.width > 1 && b.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && !e.closest("[inert], [aria-hidden=true]"); };
  const modal = [...document.querySelectorAll("dialog[open], [aria-modal=true], [role=dialog], [role=alertdialog]")].filter(shown).at(-1);
  const area = modal || document;
  const label = (e) => tidy(e.getAttribute("aria-label") || (e.getAttribute("aria-labelledby") || "").split(/\\s+/).map((id) => id && document.getElementById(id)?.innerText).filter(Boolean).join(" ")
    || [...(e.labels || [])].map((l) => l.innerText).join(" ") || (e.matches("input, textarea, select") ? "" : e.innerText) || e.placeholder || e.title
    || [...e.querySelectorAll("img[alt], svg title")].map((n) => n.alt || n.textContent).join(" ") || (e.matches("[type=submit], [type=button]") && e.value) || e.name || e.id).slice(0, 80);
  const main = modal || [...document.querySelectorAll("main, [role=main]")].find(shown) || document.body;
  const found = [], controls = [], all = [...area.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, summary, [contenteditable=true], [role=button], [role=link], [role=tab], [role=switch], [role=checkbox], [role=radio], [role=option], [role=menuitem], [role=menuitemradio], [role=menuitemcheckbox]")];
  // What is open on top or in the main part comes first, and a long menu of the website last.
  const late = (e) => !main.contains(e) && !e.closest("[role=menu], [role=listbox], [popover], [role=status], [role=alert]");
  for (const e of [...all.filter((e) => !late(e)), ...all.filter(late)]) {
    if (controls.length === 60) break;
    // A styled checkbox is often hidden, and its label is what people press.
    const hit = shown(e) ? e : e.matches("[type=checkbox], [type=radio]") ? [...(e.labels || [])].find(shown) : null;
    if (!hit) continue;
    const kind = e.type?.toLowerCase(), field = e.matches("textarea, [contenteditable=true]") || (e.matches("input") && !["checkbox", "radio", "button", "submit", "reset", "file", "image", "range", "color"].includes(kind));
    const on = (name) => e.getAttribute("aria-" + name) === "true" && name;
    const state = [on("pressed"), on("expanded"), on("selected"), (on("checked") || e.checked) && "checked", e.matches(":disabled, [aria-disabled=true]") && "off",
      field && kind !== "password" && (e.value || e.isContentEditable && e.innerText) && "holds " + JSON.stringify(tidy(e.value || e.innerText).slice(0, 60)), kind === "password" && e.value && "filled", e.required && "required",
      e.matches("select") && "chosen " + JSON.stringify(tidy(e.selectedOptions[0]?.text)) + ", other choices: " + [...e.options].slice(0, 12).map((o) => tidy(o.text)).join(" | ").slice(0, 200)].filter(Boolean).join(", ");
    // Something a test made carries its name, either around the control or as the title of the page or window.
    const around = inside("li, tr, article, form, [role=dialog], dialog", e);
    const mine = /argus test/i.test((around?.innerText || "").slice(0, 2000) + " " + [...(around ? around.querySelectorAll("input, textarea") : [])].map((f) => f.value).join(" ") + " " + [...document.querySelectorAll("h1")].map((h) => h.innerText).join(" "));
    let to = null;
    if (e.href) { const url = new URL(e.href, location.href); to = url.origin === location.origin ? url.pathname + url.search : url.protocol.startsWith("http") ? url.hostname : url.protocol; }
    controls.push({role: e.getAttribute("role") || ({A: "link", SUMMARY: "button", INPUT: kind || "text"}[e.tagName] || e.tagName.toLowerCase()), name: label(e) || "no name", to, state, off: e.matches(":disabled, [aria-disabled=true]"), types: field && !e.readOnly ? (kind === "password" ? "password" : "text") : null, mine});
    found.push([e, hit]);
  }
  window.__argusControls = found;
  const split = (text) => [...new Set((text || "").split("\\n").map(tidy).filter(Boolean))];
  // Short messages and menus often live outside the main part, so changes are looked for everywhere.
  const lines = split(document.body.innerText), own = split(main.innerText);
  const [r, g, b] = (getComputedStyle(document.body).backgroundColor.match(/[\\d.]+/g) || [255, 255, 255]).map(Number);
  return {url: location.href, path: location.pathname + location.search, lines, text: ((modal ? "A window is open on top of the page.\\n" : "") + own.join("\\n")).slice(0, 2000), controls, size: parseFloat(getComputedStyle(main.querySelector("p, li, span") || main).fontSize),
    dark: (r * 299 + g * 587 + b * 114) / 1000 < 100};
})()`;
const REACH = (i) => `(() => {
  const [, e] = window.__argusControls?.[${i}] ?? [];
  if (!e?.isConnected) return {gone: true};
  e.scrollIntoView({block: "center", behavior: "instant"});
  const box = e.getBoundingClientRect(), x = box.x + Math.min(box.width / 2, box.width - 1), y = box.y + box.height / 2, top = document.elementFromPoint(x, y);
  return {x, y, over: top && !e.contains(top) && !top.contains(e) ? (top.getAttribute("aria-label") || top.innerText || top.tagName.toLowerCase()).trim().slice(0, 40) : null};
})()`;
const CHOOSE = (i, value) => `(() => {
  const [e] = window.__argusControls[${i}], wanted = ${JSON.stringify(value)}.toLowerCase().trim();
  const option = [...(e.options || [])].find((o) => o.text.toLowerCase().trim() === wanted) || [...(e.options || [])].find((o) => o.text.toLowerCase().includes(wanted));
  if (!option) return false;
  e.value = option.value;
  e.dispatchEvent(new Event("input", {bubbles: true}));
  e.dispatchEvent(new Event("change", {bubbles: true}));
  return true;
})()`;

const NOTHING = "nothing on the page changed";
const now_ = (state, old) => (!state ? `is no longer ${old.split(",")[0].replace(/^(holds|chosen)/, "set to")}` : `is now ${state.replace(/^holds/, "filled with").replace(/^chosen (".*?").*/, "set to $1")}`);

/**
 * What a person could point at when a step went wrong, or nothing. Without one, a verdict of a model is only worth a look.
 * It is a control that did nothing, an error, or something made in this test that a reload lost.
 */
export function proof(step, before, after, news) {
  if (step.kind === "click" && news === NOTHING && !step.control.types && step.control.to !== before.path && !/radio|option|tab$/.test(step.control.role)) return `“${step.control.name}” did nothing.`;
  const errors = after.lines.filter((line) => !before.lines.includes(line) && line.length < 200 && PROBLEM.test(line));
  if (step.kind !== "open" && errors.length) return `The website said “${errors[0].slice(0, 120)}”.`;
  const lost = step.kind === "reload" && before.lines.find((line) => /argus test/i.test(line) && !after.lines.some((now) => now.toLowerCase().includes("argus test")));
  return lost ? `“${lost.slice(0, 80)}” was gone after a reload.` : null;
}

/** What is different, in words for the model and for the report. */
export function compare(before, after) {
  const old = new Set(before.lines), now = new Set(after.lines), parts = [];
  const named = (page) => new Map(page.controls.map((c) => [`${c.role} ${c.name}`, c.state]));
  const was = named(before), is = named(after);
  const fresh = after.lines.filter((line) => !old.has(line)), gone = before.lines.filter((line) => !now.has(line));
  const quote = (lines) => lines.slice(0, 6).map((line) => `“${line.slice(0, 90)}”`).join(", ");
  if (before.path !== after.path) parts.push(`went to ${after.path}`);
  if (before.dark !== after.dark) parts.push(`the page turned ${after.dark ? "dark" : "light"}`);
  if (before.size !== after.size && before.path === after.path) parts.push(`the text got ${after.size > before.size ? "bigger" : "smaller"}`);
  for (const [name, state] of is) if (was.has(name) && was.get(name) !== state && parts.length < 5) parts.push(`${name} ${now_(state, was.get(name))}`);
  const more = [...is.keys()].filter((name) => !was.has(name) && !fresh.some((line) => name.includes(line))).slice(0, 6);
  if (more.length && before.path === after.path) parts.push(`new controls: ${more.join(", ")}`);
  if (fresh.length) parts.push(`new: ${quote(fresh)}`);
  if (gone.length && before.path === after.path) parts.push(`gone: ${quote(gone)}`);
  return parts.join("; ") || NOTHING;
}

/** Tries one feature once, in a window of its own. */
async function attempt(run, test) {
  const { browser, ai, home, allowed, notes, account, until } = run;
  const where = { page: test.start };
  const tell = (event) => browser.tell({ ...event, test: test.id, page: where.page });
  const said = [];
  const tab = await openTab(browser, home, "desktop", { context: run.context, accepts: true, frame: (frame) => tell({ frame }), dialog: (message) => said.push(message) });
  const { send, read } = tab, done = [], seen = [];
  const hide = (value) => (account ? value.replaceAll(account.email, "{{email}}") : value);
  const look = async () => {
    for (let n = 0; ; n++) {
      try {
        await read(settle(500, 7000));
        const page = await read(STATE);
        // The account's name must not reach a model or the report.
        page.text = hide(page.text);
        page.lines = page.lines.map(hide);
        page.controls.forEach((c) => { c.name = hide(c.name); c.state = hide(c.state); });
        return page;
      } catch (error) {
        if (n === 3 || !/navigated|context|closed/i.test(String(error))) throw error;
        await pause(400);
      }
    }
  };
  const act = async (step) => {
    const at = { x: null, y: null };
    if (step.control) {
      const spot = await read(REACH(step.index));
      if (spot.gone) return { then: "it was no longer there" };
      Object.assign(at, { x: spot.x / 1280, y: spot.y / 800 });
      if (spot.over && step.kind !== "select") return { ...at, then: `“${spot.over}” covers it, so it cannot be pressed` };
      if (step.kind === "select") return { ...at, then: (await read(CHOOSE(step.index, step.value))) ? null : "it has no such choice" };
      await click(send, spot);
      if (step.kind === "fill") {
        await read("document.activeElement?.select ? document.activeElement.select() : getSelection().selectAllChildren(document.activeElement)");
        if (step.value) await send("Input.insertText", { text: step.value });
        else for (const type of ["rawKeyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Delete", code: "Delete", windowsVirtualKeyCode: 46 });
      }
    }
    if (step.kind === "press") for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, ...(type === "keyDown" ? keyOf(step.value) : { ...keyOf(step.value), text: undefined }) });
    if (step.kind === "open") await send("Page.navigate", { url: step.value }, LOAD_MS).catch(() => {});
    if (step.kind === "reload") await send("Page.reload").catch(() => {});
    if (step.kind === "wait") await pause(1500);
    return at;
  };
  const end = async (verdict, saw, evidence = "") => {
    const y = await read("scrollY").catch(() => 0);
    const shot = await send("Page.captureScreenshot", { format: "webp", quality: 55, clip: { x: 0, y, width: 1280, height: 800, scale: 0.5 } }).catch(() => null);
    const last = await look().catch(() => null);
    const found = { verdict, saw, evidence, done, page: where.page, picture: shot?.data };
    if (verdict !== "passed" && verdict !== "failed") return found;
    // Another model checks the reasoning, since the first one sometimes blames the website for its own mistakes.
    const second = await review(ai, test, found, last ? `${last.dark ? "The page is dark." : "The page is light."}\n${last.text.slice(0, 1500)}\nCONTROLS\n${last.controls.slice(0, 45).map(describe).join("\n")}` : "");
    // The website's own words decide this, not a model.
    if (second.verdict === "failed" && done.slice(-3).some((d) => NEEDS_ACCOUNT.test(d.then))) second.verdict = "blocked";
    // So does what really happened: without a sign of it, a failure is only worth a look.
    const sign = done.findLast((d) => d.proof)?.proof;
    if (second.verdict === "failed") return sign ? { ...found, ...second, sign } : { ...found, ...second, verdict: "unsure", look: true };
    return { ...found, ...second };
  };
  try {
    await send("Page.navigate", { url: new URL(test.start, home).href }, LOAD_MS);
    await Promise.race([tab.drawn, pause(LOAD_MS)]);
    let page = await look(), news = "", doubts = 0, sentBack = false;
    const idle = new Map(); // How often a step was taken that led nowhere new
    for (;;) {
      if (!sameSite(new URL(page.url), home)) return await end("blocked", "The website led to another address, where Argus may not go.");
      where.page = page.path;
      seen.push(`${page.lines.join("\n")}\n${page.controls.map((c) => `${c.name} ${c.state}`).join("\n")}\n${news}\n${page.dark ? "The page is dark" : "The page is light"}`);
      if (done.length >= MAX_STEPS && NEEDS_ACCOUNT.test(page.text)) return await end("blocked", "The website asks for an account here.");
      if (done.length >= MAX_STEPS) return await end("unsure", `After ${MAX_STEPS} steps it was still not clear whether this works.`);
      if (Date.now() > until) return await end("unsure", "There was no time to finish this test.");
      const step = await decide(ai, test, page, done, news, { notes, account, tired: Math.max(0, ...idle.values()) > 2 });
      if (step.action === "finish") {
        const why = doubt(step, done, seen);
        if (!why) {
          const result = await end(step.verdict, String(step.saw).slice(0, 400), String(step.evidence).slice(0, 200));
          if (result.verdict !== "unsure" || result.look || sentBack || Date.now() > until) return result;
          sentBack = true;
          idle.clear();
          done.push({ kind: "doubt", say: "Look again", then: `that proves too little. ${result.saw}` });
          continue;
        }
        if (++doubts === 3) return await end("unsure", "Argus could not prove what it thought it saw.");
        done.push({ kind: "doubt", say: `Say that it ${step.verdict}`, then: `not accepted, because ${why}` });
        continue;
      }
      const may = allow(step, page, home, allowed, account, done.findLast((d) => d.kind !== "doubt"));
      if (may.no) {
        if (++doubts === 6) return await end("blocked", `Argus may not go on here: ${may.no}.`);
        done.push({ kind: "no", say: `${step.action} ${page.controls[step.target]?.name ?? step.value}`.slice(0, 120), then: `not allowed, because ${may.no}` });
        continue;
      }
      const before = `${may.say} ${page.path}`;
      if (["reload", "wait"].includes(may.kind) ? idle.get(before) > 1 : idle.get(before) > 0) {
        idle.set(before, idle.get(before) + 1);
        done.push({ kind: "no", say: may.say, then: "not done again, because it was already tried here" });
        continue;
      }
      tell({ doing: may.say });
      const result = await act({ ...may, index: step.target });
      await pause(300);
      const after = await look();
      news = result.then ?? compare(page, after);
      const shows = result.then ?? proof(may, page, after, news), wrong = tab.errors.splice(0);
      if (wrong.length) news += `; the page reported an error: ${wrong[0]}`;
      if (may.kind === "reload" && news === NOTHING) news = "after the reload everything on the page is as it was before it";
      if (said.length) news = `a message popped up: “${said.splice(0).join("”, “").slice(0, 200)}”; ${news}`;
      news = hide(news);
      if (/^nothing on the page/.test(news) || may.kind === "open" || may.kind === "wait" || may.kind === "reload") idle.set(before, (idle.get(before) ?? 0) + 1);
      done.push({ kind: may.kind, say: may.say, then: news, proof: shows ? hide(shows) : wrong.length ? `The page reported an error: ${wrong[0]}` : null });
      tell({ did: may.say, then: news, x: result.x, y: result.y, to: after.path });
      if (after.path !== page.path) {
        const shot = await send("Page.captureScreenshot", { format: "webp", quality: 50, clip: { x: 0, y: 0, width: 1280, height: 800, scale: 0.3 } }).catch(() => null);
        if (shot) browser.tell({ picture: shot.data, test: test.id, page: after.path });
      }
      page = after;
    }
  } catch (error) {
    if (error instanceof NoMind) throw error;
    console.error(error.stack ?? String(error));
    return { verdict: "unsure", saw: "Argus lost the page during this test. This says nothing about the website.", evidence: "", done, page: where.page };
  } finally {
    await tab.close(!!run.context);
  }
}

/** Runs the chosen tests side by side. A failure only counts when a second, fresh try fails too. */
export async function useFeatures(browser, { ai, home, allowed, tests, notes, account, ms = BUDGET_MS }) {
  const run = { browser, ai, home, allowed, notes, account, until: Date.now() + Math.min(BUDGET_MS, ms) }, { tell } = browser;
  const verdicts = [];
  let mindless = null;
  const settleOn = (test, { verdict, saw, evidence = "", done = [], page = test.start, picture }, more = {}) => {
    verdicts.push(verdict);
    if (picture) tell({ picture, test: test.id, page });
    tell({ verdict: { id: test.id, verdict, saw, evidence, page, steps: done.map(({ say, then }) => ({ say, then })), ...more } });
  };
  async function one(test) {
    if (mindless) return settleOn(test, { verdict: "skipped", saw: mindless });
    if (Date.now() > run.until - 15_000) return settleOn(test, { verdict: "skipped", saw: "There was no time left for this test." });
    try {
      tell({ trying: test.id });
      let result = await attempt(run, test), more = {};
      if (result.verdict === "failed") {
        if (Date.now() > run.until - 15_000) result = { ...result, verdict: "unsure", saw: `${result.saw} There was no time to try it again.` };
        else {
          tell({ trying: test.id, again: true });
          const second = await attempt(run, test);
          if (second.verdict === "blocked") result = second;
          else if (second.verdict === "failed") {
            result = second;
            more = { cause: second.cause, fix: second.fix, sign: second.sign };
          } else result = second.verdict === "passed" ? { ...result, verdict: "unsure", look: true, saw: `${result.saw} It worked on a second try, so it may only happen sometimes.` } : second;
        }
      }
      if (result.look) more = { look: true }; // Its cause would be a guess about a guess
      settleOn(test, result, more);
      return result.verdict;
    } catch (error) {
      if (!(error instanceof NoMind)) throw error;
      mindless = error.message;
      settleOn(test, { verdict: "skipped", saw: mindless });
    }
  }
  if (account) {
    const { browserContextId } = await browser.send("Target.createBrowserContext");
    run.context = browserContextId;
    const test = { id: "in", feature: "Sign in", title: "Sign in with the test account", start: pathOf(home), goal: "Find the sign-in page, type the test account's {{email}} and {{password}}, and sign in.", expected: "The website shows that someone is signed in", impact: "High" };
    tell({ tests: [test] });
    if ((await one(test)) !== "passed") run.context = null;
  }
  const waiting = [...tests];
  await Promise.all(Array.from({ length: AT_ONCE }, async () => { for (let test; (test = waiting.shift());) await one(test); }));
  const count = (...kinds) => verdicts.filter((v) => kinds.includes(v)).length;
  const tried = { passed: count("passed"), failed: count("failed"), unsure: count("unsure", "blocked", "skipped") };
  tell({ tried });
  return tried;
}
