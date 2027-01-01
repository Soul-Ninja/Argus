/**
 * The workspace behind the public website: sign-in, the websites of each account, and their tests.
 * A test opens a website in Cloudflare's browser and streams back what Argus sees, one JSON object per line.
 * It looks at pages, presses Tab, opens closed menus and tries a search box. It never submits any other form.
 */
import { DurableObject } from "cloudflare:workers";
import probes from "./probes.json";
import { Blocked, RISKY, Refused, choose, isPublic, readAddress, refuse, robots, sameSite } from "./rules.js";

const PAGES = 3; // Home and two more
const TESTS_A_DAY = 5; // For one account
const MAX_SITES = 10;
const KEPT_RUNS = 10; // For each website
const SESSION_DAYS = 30;
const BUDGET_MS = 65_000; // Of browser time for one test. The free plan has ten minutes a day for everyone
const LOAD_MS = 12_000;
const PASS = "x-argus-pass"; // The owner's firewall lets requests with the right value through
const MAX_STOPS = 200; // Tab presses on a page
const VIEWS = {
  desktop: { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false },
  phone: { width: 375, height: 812, deviceScaleFactor: 1, mobile: true },
};
const LOOKS = {
  loads: ["Page loads", ["desktop", "phone"]], speed: ["Server answers promptly", ["desktop"]],
  shift: ["Content stays in place", ["desktop", "phone"]], fits: ["Page fits the screen", ["desktop", "phone"]],
  images: ["Images load", ["desktop"]], names: ["Controls and images have names", ["desktop", "phone"]],
  clipped: ["Text isn't cut off", ["desktop", "phone"]], covered: ["Nothing covers a control", ["desktop", "phone"]],
  keyboard: ["Works with the keyboard", ["desktop"]], focus: ["Keyboard focus is visible", ["desktop"]],
  interaction: ["Menus open without freezing", ["desktop"]], search: ["Search answers", ["desktop"]],
};
// The site is not wrong to answer a robot like this, so nothing about it can be said.
const TURNED_AWAY = [401, 403, 407, 429, 503];

// Controls and pictures with nothing a screen reader could say. Only clear cases count.
const UNNAMED = `() => {${probes.describe}
  const text = (e) => (e.innerText || e.textContent || "").trim() || [...e.querySelectorAll("img[alt], [aria-label], svg title, [title]")]
    .map((n) => n.getAttribute("alt") || n.getAttribute("aria-label") || n.getAttribute("title") || n.textContent).join("").trim();
  const named = (e) => e.getAttribute("aria-label")?.trim() || e.getAttribute("title")?.trim() || e.placeholder?.trim()
    || (e.getAttribute("aria-labelledby") || "").split(/\\s+/).some((id) => id && document.getElementById(id)?.textContent.trim())
    || [...(e.labels || [])].some((l) => text(l)) || (e.matches("input[type=submit], input[type=reset], input[type=button]") && (e.value || e.type !== "button"))
    || (e.matches("input[type=image]") && e.alt) || (!e.matches("input, select, textarea") && text(e));
  const shown = (e) => { const b = e.getBoundingClientRect(); return b.width > 1 && b.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true}); };
  const out = (e) => e.closest("[aria-hidden=true], [inert]") || ["presentation", "none"].includes(e.getAttribute("role"));
  const controls = [...document.querySelectorAll("a[href], button, input:not([type=hidden]), select, textarea, [role=button], [role=link]")];
  const pictures = [...document.images].filter((e) => !e.hasAttribute("alt") && !e.getAttribute("aria-label") && !e.title && !e.closest("a, button"));
  return {wrong: [...controls.filter((e) => !named(e)), ...pictures].filter((e) => shown(e) && !out(e)).slice(0, 20).map(describe)};
}`;

// Apps often show a loading screen first. Waits until the page stops changing, and longer while it is almost empty.
const SETTLE = `(async () => {
  const size = () => [document.body?.innerText.trim().length ?? 0, document.querySelectorAll("*").length, document.querySelectorAll("a[href], button").length];
  const start = performance.now();
  let last = "", since = start, bare = true;
  for (;;) {
    const [text, , controls] = size(), now = performance.now();
    if (size().join() !== last) { last = size().join(); since = now; }
    bare = text < 200 && controls < 2;
    if (now - start > 9000 || (now - since > 1200 && (!bare || now - start > 7000))) return {bare};
    await new Promise((done) => setTimeout(done, 200));
  }
})()`;

// Everything that only looks, in one trip. A check that breaks says so without stopping the others.
const LOOK = `(async () => {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const safely = async (f) => { try { return await f(); } catch (e) { return {error: String(e).slice(0, 100)}; } };
  const seen = {status: performance.getEntriesByType("navigation")[0]?.responseStatus || 0, url: location.href, title: document.title.slice(0, 100)};
  if (seen.status >= 400) return seen;
  seen.speed = await safely(${probes.answer});
  for (let i = 0; i < 20 && !(seen.shift = await safely(() => (${probes.shift})(${probes.settle_ms}))); i++) await wait(200);
  seen.images = await safely(${probes.images});
  seen.names = await safely(${UNNAMED});
  seen.clipped = await safely(${probes.clipped});
  seen.fits = await safely(${probes.overflow});
  seen.covered = await safely(${probes.covered});
  seen.links = [...document.querySelectorAll("a[href]")].slice(0, 300).map((a) => a.href);
  return seen;
})()`;
const START_KEYS = `(() => {
  const count = (${probes.prepare})();
  window.__argusStop = ${probes.stop};
  window.__argusRound = false;
  document.addEventListener("focusin", () => { if (window.__argusStop() === "again") window.__argusRound = true; });
  return count;
})()`;

export default {
  // Only the public website reaches this worker, through its service binding. See functions/api.
  fetch: (request, env) => env.EYES.get(env.EYES.idFromName("eyes")).fetch(request),
};

const hash = async (text) => btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text)))));
const random = () => crypto.randomUUID() + crypto.randomUUID();
const today = () => new Date().toISOString().slice(0, 10);
const cookie = (request, name) => request.headers.get("Cookie")?.match(new RegExp(`(?:^|; )${name}=([^;]+)`))?.[1];
const PRIVATE = { "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff" };
const say = (status, problem) => Response.json({ problem }, { status, headers: PRIVATE });

/** One object holds the accounts and runs every test, so the limits hold for everyone. */
export class Eyes extends DurableObject {
  busy = false;

  constructor(ctx, env) {
    super(ctx, env);
    this.sql = (query, ...values) => ctx.storage.sql.exec(query, ...values).toArray();
    this.sql(`create table if not exists accounts (id integer primary key, login text not null);
      create table if not exists sessions (key text primary key, account integer not null, ends integer not null);
      create table if not exists sites (id text primary key, account integer not null, address text not null, unique (account, address));
      create table if not exists runs (id text primary key, site text not null, at integer not null, passed integer, failed integer, unsure integer, events text not null);
      create table if not exists passes (site text primary key, pass text not null, by text not null);
      create table if not exists used (day text not null, account integer not null, tests integer not null, primary key (day, account));`);
  }

  async fetch(request) {
    const url = new URL(request.url), [what, id, part] = url.pathname.replace(/^\/api\//, "").split("/");
    const route = `${request.method} ${what}${id ? "/:id" : ""}${part ? `/${part}` : ""}`;
    try {
      if (route === "GET sign-in") return this.signIn(url);
      if (route === "GET signed-in") return await this.signedIn(request, url);
      // Browsers send Origin with every write, so another website cannot make one in a visitor's name.
      if (request.method !== "GET" && request.headers.get("Origin") !== url.origin) return say(403, "Use the Argus website for this.");
      const account = await this.account(request);
      if (!account) return say(401, "Sign in first.");
      if (route === "GET me") return Response.json(this.home(account), { headers: PRIVATE });
      if (route === "DELETE me") return this.forget(account);
      if (route === "DELETE session") return await this.signOut(request);
      if (route === "POST sites") return await this.addSite(account, request);
      const [site] = id ? this.sql("select id, address from sites where id = ? and account = ?", id, account.id) : [];
      if (what === "sites" && !site) return say(404, "That website isn't in your workspace.");
      if (route === "GET sites/:id") return Response.json({ ...site, pass: this.sql("select pass, by from passes where site = ?", site.id)[0], runs: this.sql("select id, at, passed, failed, unsure from runs where site = ? order by at desc", site.id) }, { headers: PRIVATE });
      if (route === "DELETE sites/:id") return this.removeSite(site);
      if (route === "POST sites/:id/runs") return this.start(account, site);
      if (route === "GET runs/:id") {
        const [run] = this.sql("select runs.events from runs join sites on sites.id = runs.site where runs.id = ? and sites.account = ?", id, account.id);
        return run ? new Response(run.events, { headers: { ...PRIVATE, "Content-Type": "application/x-ndjson" } }) : say(404, "That test isn't in your workspace.");
      }
      return say(404, "There is nothing here.");
    } catch (error) {
      if (error instanceof Refused) return say(422, error.message);
      console.error(error.stack ?? String(error));
      return say(500, "Something went wrong inside Argus. Try again in a minute.");
    }
  }

  signIn(url) {
    const state = random();
    const there = new URL("https://github.com/login/oauth/authorize");
    there.search = new URLSearchParams({ client_id: this.env.GITHUB_CLIENT_ID, state, redirect_uri: `${url.origin}/api/signed-in` });
    return new Response(null, { status: 302, headers: { ...PRIVATE, Location: there.href, "Set-Cookie": `__Host-state=${state}; Path=/; Max-Age=600; HttpOnly; Secure; SameSite=Lax` } });
  }

  async signedIn(request, url) {
    const back = (where, ...cookies) => {
      const headers = new Headers({ ...PRIVATE, Location: where });
      for (const value of ["__Host-state=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax", ...cookies]) headers.append("Set-Cookie", value);
      return new Response(null, { status: 302, headers });
    };
    const state = cookie(request, "__Host-state"), code = url.searchParams.get("code");
    if (!code || !state || state !== url.searchParams.get("state")) return back("/app?sign-in=failed");
    let person;
    try {
      const json = { Accept: "application/json", "User-Agent": "Argus" }, signal = AbortSignal.timeout(10_000);
      const given = await fetch("https://github.com/login/oauth/access_token", {
        method: "POST", signal, headers: { ...json, "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: this.env.GITHUB_CLIENT_ID, client_secret: this.env.GITHUB_CLIENT_SECRET, code, redirect_uri: `${url.origin}/api/signed-in` }),
      });
      // The token is used once, to learn who this is, and never stored.
      person = await (await fetch("https://api.github.com/user", { signal, headers: { ...json, Authorization: `Bearer ${(await given.json()).access_token}` } })).json();
    } catch { /* Handled below */ }
    if (!Number.isInteger(person?.id)) return back("/app?sign-in=failed");
    const session = random(), now = Date.now();
    this.sql("insert into accounts values (?, ?) on conflict (id) do update set login = excluded.login", person.id, String(person.login));
    this.sql("delete from sessions where ends < ?", now);
    this.sql("insert into sessions values (?, ?, ?)", await hash(session), person.id, now + SESSION_DAYS * 864e5);
    return back("/app", `__Host-session=${session}; Path=/; Max-Age=${SESSION_DAYS * 86400}; HttpOnly; Secure; SameSite=Lax`);
  }

  async account(request) {
    const session = cookie(request, "__Host-session");
    return session && this.sql("select accounts.* from sessions join accounts on accounts.id = sessions.account where key = ? and ends > ?", await hash(session), Date.now())[0];
  }

  async signOut(request) {
    this.sql("delete from sessions where key = ?", await hash(cookie(request, "__Host-session")));
    return new Response(null, { status: 204, headers: { ...PRIVATE, "Set-Cookie": "__Host-session=; Path=/; Max-Age=0; HttpOnly; Secure; SameSite=Lax" } });
  }

  /** Today's count stays until midnight, or deleting an account would reset it. */
  forget({ id }) {
    for (const site of this.sql("select id from sites where account = ?", id)) this.removeSite(site);
    this.sql("delete from sessions where account = ?", id);
    this.sql("delete from accounts where id = ?", id);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  used(id) {
    return this.sql("select tests from used where day = ? and account = ?", today(), id)[0]?.tests ?? 0;
  }

  home({ id, login }) {
    return { login, left: TESTS_A_DAY - this.used(id), sites: this.sql(`select sites.id, address, at, passed, failed, unsure from sites
      left join runs on runs.id = (select id from runs where site = sites.id order by at desc limit 1)
      where account = ? order by at is null desc, at desc`, id) };
  }

  async addSite({ id }, request) {
    const body = (await request.text()).slice(0, 2000);
    let asked;
    try { asked = JSON.parse(body); } catch { throw new Refused("Send the address as JSON."); }
    if (asked?.permission !== true) throw new Refused("Tick the box to say that the site is yours or that you have permission.");
    const address = readAddress(asked.url).href;
    const [known] = this.sql("select id from sites where account = ? and address = ?", id, address);
    if (known) return Response.json(known, { headers: PRIVATE });
    if (this.sql("select id from sites where account = ?", id).length >= MAX_SITES) throw new Refused(`A workspace holds ${MAX_SITES} websites. Remove one first.`);
    const site = { id: crypto.randomUUID() };
    this.sql("insert into sites values (?, ?, ?)", site.id, id, address);
    return Response.json(site, { status: 201, headers: PRIVATE });
  }

  removeSite({ id }) {
    this.sql("delete from runs where site = ?", id);
    this.sql("delete from passes where site = ?", id);
    this.sql("delete from sites where id = ?", id);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  start({ id: account }, site) {
    if (this.busy) return say(429, "Argus is looking at another website. Try again in a minute.");
    if (this.used(account) >= TESTS_A_DAY) return say(429, `You have used your ${TESTS_A_DAY} tests for today. They come back at midnight UTC. The GitHub Action has no such limit.`);
    this.busy = true;
    this.sql("delete from used where day <> ?", today());
    this.sql("insert into used values (?, ?, 1) on conflict do update set tests = tests + 1", today(), account);
    const { readable, writable } = new TransformStream();
    const writer = writable.getWriter(), encoder = new TextEncoder(), lines = [];
    // Not awaited, so a visitor who closes the page does not stop the test.
    const tell = (event) => {
      const line = JSON.stringify(event) + "\n";
      if (!event.step && !event.frame) lines.push(line);
      writer.write(encoder.encode(line)).catch(() => {});
    };
    this.ctx.waitUntil((async () => {
      try {
        const [known] = this.sql("select pass from passes where site = ?", site.id);
        const { passed, failed, unsure } = await test(new URL(site.address), this.env, tell, known?.pass);
        // The website may have been removed in the meantime.
        this.sql("insert into runs select ?, id, ?, ?, ?, ?, ? from sites where id = ?", crypto.randomUUID(), Date.now(), passed, failed, unsure, lines.join(""), site.id);
        this.sql("delete from runs where site = ? and id not in (select id from runs where site = ? order by at desc limit ?)", site.id, site.id, KEPT_RUNS);
        tell({ saved: true });
      } catch (error) {
        const known = error instanceof Refused;
        if (!known) console.error(error.stack ?? String(error));
        if (error instanceof Blocked) {
          this.sql("insert into passes select id, ?, ? from sites where id = ? on conflict (site) do update set by = excluded.by", random(), error.by, site.id);
          // Nothing was tested, so it does not count towards the day.
          if (error.early) this.sql("update used set tests = tests - 1 where day = ? and account = ?", today(), account);
          tell({ pass: this.sql("select pass, by from passes where site = ?", site.id)[0] });
        }
        tell({ problem: known ? error.message : "Something went wrong inside Argus. This says nothing about the website." });
      } finally {
        this.busy = false;
        writer.close().catch(() => {});
      }
    })());
    return new Response(readable, { headers: { ...PRIVATE, "Content-Type": "application/x-ndjson" } });
  }
}

/** Names can point anywhere, so every host is looked up before the browser goes there. */
async function mustBePublic(url) {
  const found = await Promise.all(["A", "AAAA"].map(async (type) => {
    const answer = await fetch(`https://cloudflare-dns.com/dns-query?name=${encodeURIComponent(url.hostname)}&type=${type}`, { headers: { Accept: "application/dns-json" }, signal: AbortSignal.timeout(5000) });
    return ((await answer.json()).Answer ?? []).filter((a) => a.type === 1 || a.type === 28).map((a) => a.data);
  }));
  const addresses = found.flat();
  if (!addresses.length) throw new Refused(`No website was found at ${url.hostname}. Check the spelling.`);
  if (!addresses.every(isPublic)) throw new Refused("That address isn't on the public internet.");
}

/** Asks for the page once without a browser, so that a closed door costs no browser time. */
async function mustBeWelcome(url, pass) {
  const answer = await fetch(url, { redirect: "manual", headers: { "User-Agent": "Argus (+https://argus-web.pages.dev)", ...(pass && { [PASS]: pass }) }, signal: AbortSignal.timeout(10_000) }).catch(() => null);
  const by = answer?.headers.get("x-vercel-mitigated") ? "Vercel" : answer?.headers.get("cf-mitigated") ? "Cloudflare" : null;
  await answer?.body?.cancel();
  if (by) throw Object.assign(new Blocked(pass ? `${by} still turned Argus away. Check that the rule is published and that the pass is the same.` : `This website's firewall at ${by} is set to turn robots away.`, by), { early: true });
}

async function rulesOf(url, pass) {
  try {
    const answer = await fetch(new URL("/robots.txt", url), { redirect: "manual", headers: { "User-Agent": "Argus (+https://argus-web.pages.dev)", ...(pass && { [PASS]: pass }) }, signal: AbortSignal.timeout(5000) });
    if (answer.ok) return robots(await answer.text());
  } catch { /* A site without the file has no rules */ }
  return () => true;
}

async function test(asked, env, tell, pass) {
  tell({ step: `Looking up ${asked.hostname}` });
  await mustBePublic(asked);
  const allowed = await rulesOf(asked, pass);
  if (!allowed(asked.pathname + asked.search)) throw new Refused("This website's robots.txt asks robots to stay away from that page, so Argus did too.");
  await mustBeWelcome(asked, pass);
  tell({ step: "Opening a browser" });
  const browser = await openBrowser(env.BROWSER, tell);
  Object.assign(browser, { tell, pass });
  const until = Date.now() + BUDGET_MS;
  const results = [];
  const failed = [];
  let stopped = false, bare = false;
  try {
    let pages = [asked];
    for (let i = 0; i < pages.length; i++) {
      if (Date.now() > until - LOAD_MS) { stopped = true; break; }
      tell({ step: `Looking at ${pathOf(pages[i])} on a desktop and a phone` });
      const [desktop, phone] = await Promise.all(["desktop", "phone"].map((view) => visit(browser, pages[i], view, i === 0)));
      if (i === 0) {
        const { ok, why } = desktop.judged.loads;
        if (desktop.blocked) throw new Blocked(`${why}. Its protection against robots is probably on.`, "");
        if (ok === null) throw new Refused(`${why}, so Argus can't judge it.`);
        if (ok) {
          const home = new URL(desktop.url);
          pages = [home, ...choose(desktop.links, home, allowed, PAGES - 1)];
          tell({ title: desktop.title, address: home.href, pages: pages.map(pathOf) });
          tell({ note: `Found ${desktop.links.length} links. ${pages.length > 1 ? `Going on to ${pages.slice(1).map(pathOf).join(" and ")}` : "None of them lead to another page to look at"}` });
        }
      }
      for (const [view, seen] of [["desktop", desktop], ["phone", phone]]) {
        bare ||= !!seen.bare;
        if (seen.picture) tell({ picture: seen.picture, view, page: pathOf(pages[i]) });
        for (const [kind, { ok, why }] of Object.entries(seen.judged)) {
          const result = { kind, check: LOOKS[kind][0], page: pathOf(pages[i]), view, ok, why };
          results.push(result);
          if (ok === false) failed.push(result);
          else tell({ result });
        }
      }
    }
    // A failure only counts when a second, fresh visit sees it too.
    for (const key of new Set(failed.map((r) => `${r.view} ${r.page}`))) {
      const mine = failed.filter((r) => `${r.view} ${r.page}` === key);
      let again = null;
      if (Date.now() < until - LOAD_MS / 2) {
        tell({ step: `Trying ${mine[0].page} again in a fresh browser window` });
        again = await visit(browser, pages.find((p) => pathOf(p) === mine[0].page), mine[0].view, mine.some((r) => r.kind === "interaction" || r.kind === "search"));
      } else stopped = true;
      for (const result of mine) {
        const second = again?.judged[result.kind];
        if (second?.ok !== false) Object.assign(result, { ok: null, why: again ? `${result.why}. A second try did not see it, so this is not certain` : `${result.why}. There was no time to try it again` });
        tell({ result });
      }
    }
  } finally {
    browser.close();
  }
  const count = (ok) => results.filter((r) => r.ok === ok).length;
  const done = { passed: count(true), failed: count(false), unsure: count(null), stopped, bare };
  tell({ done });
  return done;
}

const pathOf = (url) => url.pathname + url.search;

/** One page in a window of its own, with no cookies from the one before. */
async function visit(browser, url, view, first) {
  const { browserContextId } = await browser.send("Target.createBrowserContext");
  const { targetId } = await browser.send("Target.createTarget", { url: "about:blank", browserContextId });
  const { sessionId } = await browser.send("Target.attachToTarget", { targetId, flatten: true });
  const send = (method, params, ms) => browser.send(method, params, sessionId, ms);
  const read = async (expression, ms = 15_000) => {
    const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, ms);
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  const gone = (why, ok = false, blocked = false) => ({ judged: { loads: { ok, why } }, links: [], blocked });
  const where = pathOf(url), note = (text) => browser.tell({ note: text, view, page: where });
  // A moving picture of the page. Each frame is only asked for after the last, so there are about two a second.
  let latest, painted = false;
  const stopWatching = browser.on("Page.screencastFrame", sessionId, ({ data, sessionId: frame }) => {
    latest = data;
    if (painted) browser.tell({ frame: data, view, page: where });
    setTimeout(() => send("Page.screencastFrameAck", { sessionId: frame }).catch(() => {}), 400);
  });
  try {
    await send("Page.enable");
    await send("Emulation.setDeviceMetricsOverride", VIEWS[view]);
    await send("Emulation.setFocusEmulationEnabled", { enabled: true });
    if (browser.pass) {
      // Only the website itself may see its pass, never the other hosts that its pages load from.
      browser.on("Fetch.requestPaused", sessionId, ({ requestId, request }) => {
        const headers = Object.entries({ ...request.headers, [PASS]: browser.pass }).map(([name, value]) => ({ name, value: String(value) }));
        send("Fetch.continueRequest", { requestId, headers }).catch(() => {});
      });
      await send("Fetch.enable", { patterns: [{ urlPattern: `${url.origin}/*` }] });
    }
    await send("Page.startScreencast", { format: "jpeg", quality: 45, maxWidth: view === "desktop" ? 720 : 300, maxHeight: 600 });
    // Until the page has painted something, there is only an empty tab to see.
    const stopListening = browser.on("Page.lifecycleEvent", sessionId, ({ name }) => {
      if (name !== "firstContentfulPaint") return;
      stopListening();
      setTimeout(() => { painted = true; if (latest) browser.tell({ frame: latest, view, page: where }); }, 500);
    });
    await send("Page.setLifecycleEventsEnabled", { enabled: true });
    note("Opening the page");
    await send("Browser.setDownloadBehavior", { behavior: "deny", browserContextId }).catch(() => {});
    const loaded = browser.once("Page.loadEventFired", sessionId, LOAD_MS);
    const { errorText } = await send("Page.navigate", { url: url.href }, LOAD_MS).catch(() => ({ errorText: "no answer in time" }));
    if (errorText === "net::ERR_BLOCKED_BY_CLIENT") return gone("The browser refuses pages without https", null);
    if (errorText) return gone(`The page did not open (${errorText.replace("net::", "")})`);
    const whole = await loaded;
    // Checked before waiting for anything else. Some protections would let a patient browser in, but the answer was no.
    const answer = await read("performance.getEntriesByType('navigation')[0]?.responseStatus ?? 0").catch(() => 0);
    if (TURNED_AWAY.includes(answer)) return gone(`The website turned Argus away with HTTP ${answer}`, null, true);
    note("Waiting for it to settle");
    let seen, settled;
    for (let attempt = 0; !seen; attempt++) {
      try {
        settled = await read(SETTLE);
        seen = await read(LOOK);
      } catch (error) {
        // Some pages reload themselves once after they open, which ends whatever was being read.
        if (attempt === 2 || !/navigated|context/i.test(String(error))) return gone("The page stopped responding while it was checked", null);
      }
    }
    const now = new URL(seen.url);
    if (refuse(now) || !sameSite(now, url)) {
      if (!refuse(now)) throw new Refused(`That address leads to another website, ${now.hostname}. Paste that address if you have permission to test it.`);
      throw new Refused("That address leads somewhere Argus may not go.");
    }
    const loads = { ok: seen.status < 400, why: `The page responded with HTTP ${seen.status || 200}` };
    const judged = { loads };
    let picture;
    if (loads.ok) {
      Object.assign(judged, judge(seen));
      if (first) picture = await photograph(send, read, view);
      note("Scrolling through it");
      await read(SCROLL);
      if (!whole) judged.images = { ok: null, why: "The page was still loading after 12 seconds" };
      if (view === "desktop") Object.assign(judged, await keys(send, read, note));
      if (view === "desktop" && first) Object.assign(judged, await menus(send, read, note), await search(browser, sessionId, send, read, note));
      for (const kind of Object.keys(judged)) if (!LOOKS[kind][1].includes(view)) delete judged[kind];
    }
    return { judged, picture, bare: settled.bare, url: seen.url, title: seen.title, links: seen.links ?? [] };
  } finally {
    stopWatching();
    browser.send("Target.disposeBrowserContext", { browserContextId }).catch(() => {});
  }
}

/** Turns what was seen into the same sentences as the GitHub Action's report. */
function judge(seen) {
  const unsure = { ok: null, why: "This could not be measured" };
  const list = (found, problem, fine) => {
    if (!found || found.error) return unsure;
    const { wrong } = found, more = wrong.length - probes.max_named;
    if (!wrong.length) return { ok: true, why: `The page has ${fine}` };
    return { ok: false, why: `${problem}: ${wrong.slice(0, probes.max_named).join(", ")}${more > 0 ? ` and ${more} more` : ""}` };
  };
  const { fits, shift, speed } = seen;
  return {
    speed: speed?.ms >= 0 ? { ok: speed.ms <= probes.answer_ms, why: `The server took ${(speed.ms / 1000).toFixed(1)} s to answer (limit ${probes.answer_ms / 1000} s, lab reading)` } : unsure,
    shift: shift?.total >= 0 ? { ok: shift.total <= probes.shift_limit, why: `Content moved by a shift score of ${shift.total.toFixed(2)}, ${shift.total > probes.shift_limit ? "over" : "within"} the limit of ${probes.shift_limit}` } : unsure,
    fits: !fits || fits.error ? unsure : fits.extra <= 1 ? { ok: true, why: `The page fits its ${fits.width} px viewport` }
      : { ok: false, why: `The page is ${fits.extra} px wider than its ${fits.width} px viewport.${fits.widest ? ` The widest element is ${fits.widest.tag} "${fits.widest.text}"` : ""}` },
    images: list(seen.images, "Did not load", "every image loaded"),
    names: list(seen.names, "Without a name", "a name on every control and image"),
    clipped: list(seen.clipped, "Text is cut off in", "no text cut off"),
    covered: list(seen.covered, "Covered by something else", "no control hidden behind something else"),
  };
}

const SCROLL = `(async () => {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms)), end = document.documentElement.scrollHeight - innerHeight;
  const step = Math.max(innerHeight * 0.8, end / 6);
  for (let at = step; at < end + step; at += step) { scrollTo({top: at, behavior: "smooth"}); await wait(380); }
  scrollTo({top: 0, behavior: "smooth"});
  await wait(400);
})()`;

async function photograph(send, read, view) {
  const { width, height } = VIEWS[view];
  await read("scrollTo({top: 0, left: 0, behavior: 'instant'})");
  const shot = await send("Page.captureScreenshot", { format: "webp", quality: 60, clip: { x: 0, y: 0, width, height, scale: view === "desktop" ? 0.6 : 0.8 } }).catch(() => null);
  return shot?.data;
}

const point = (e) => `const box = ${e}.getBoundingClientRect(); return {x: box.x + box.width / 2, y: box.y + box.height / 2, name};`;
// The next closed menu that has not been tried. Nothing in a form, and nothing that sounds like it ends or removes something.
const MENU = (tried) => `(() => {${probes.describe}
  const risky = ${RISKY}, tried = ${JSON.stringify(tried)};
  const label = (e) => (e.getAttribute("aria-label") || e.innerText || "").trim().replace(/\\s+/g, " ").slice(0, 60);
  const menu = [...document.querySelectorAll("button[aria-expanded=false], [role=button][aria-expanded=false], summary")].find((e) => {
    const box = e.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && !e.closest("form, details[open], [aria-hidden=true], [inert]")
      && label(e) && !tried.includes(label(e)) && !risky.test(label(e));
  });
  if (!menu) return null;
  menu.scrollIntoView({block: "center", behavior: "instant"});
  const name = label(menu);
  ${point("menu")}
})()`;
const SEARCH = `(() => {
  const field = [...document.querySelectorAll("input")].find((e) => {
    const box = e.getBoundingClientRect(), says = [e.type, e.name, e.id, e.placeholder, e.getAttribute("aria-label"), e.getAttribute("role")].join(" ");
    return ["text", "search", ""].includes(e.type) && /search|\\bq\\b/i.test(says) && box.width > 30 && box.height > 5 && !e.disabled && !e.readOnly && !e.value
      && e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && (!e.form || e.form.method === "get");
  });
  if (!field) return null;
  // A word from the page itself, since the website should know about it.
  const words = [...document.querySelectorAll("main h1, main h2, main h3, h1, h2, h3")].flatMap((h) => h.innerText.match(/[\\p{L}]{4,}/gu) || []);
  const name = (words.find((w) => !/^(search|home|menu|welcome|with|your|from|this|that|what|trending)$/i.test(w)) || "test").toLowerCase();
  field.scrollIntoView({block: "center", behavior: "instant"});
  ${point("field")}
})()`;

async function click(send, { x, y }) {
  for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x, y, button: type === "mouseMoved" ? "none" : "left", clickCount: type === "mouseMoved" ? 0 : 1 });
}
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

/** Opens up to three closed menus, as a visitor would, and closes each again. */
async function menus(send, read, note) {
  const tried = [], slow = [];
  try {
    await read(`(${probes.watch})()`);
    for (let menu; tried.length < 3 && (menu = await read(MENU(tried)));) {
      tried.push(menu.name);
      note(`Opening the menu “${menu.name}”`);
      await click(send, menu);
      const { ms } = await read(`(${probes.slowest})()`);
      if (ms > probes.freeze_ms) slow.push(menu.name);
      await pause(700);
      for (const type of ["rawKeyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
      await read("window.__argusSlow = 0");
      await pause(200);
    }
  } catch { return tried.length ? { interaction: { ok: null, why: `The page changed while “${tried.at(-1)}” was opened` } } : {}; }
  if (!tried.length) return {};
  const names = (list) => list.map((name) => `"${name}"`).join(", ");
  return { interaction: slow.length ? { ok: false, why: `Froze for over ${probes.freeze_ms} ms when opened: ${names(slow)}` } : { ok: true, why: `Opened without freezing: ${names(tried)}` } };
}

/** Types a word from the page into its search box and presses Enter. */
async function search(browser, sessionId, send, read, note) {
  try {
    const field = await read(SEARCH);
    if (!field) return {};
    note(`Searching for “${field.name}”`);
    const words = "document.body.innerText.trim()", before = await read(words), address = await read("location.href");
    await click(send, field);
    for (const letter of field.name) { await send("Input.insertText", { text: letter }); await pause(60); }
    await pause(900);
    const arrived = browser.once("Page.loadEventFired", sessionId, 5000);
    for (const type of ["keyDown", "keyUp"]) await send("Input.dispatchKeyEvent", { type, key: "Enter", code: "Enter", windowsVirtualKeyCode: 13, ...(type === "keyDown" && { text: "\r" }) });
    await Promise.race([arrived, pause(2500)]);
    await pause(800);
    const now = await read(`({address: location.href, text: ${words}, status: performance.getEntriesByType("navigation")[0]?.responseStatus || 0})`);
    if (now.status >= 400) return { search: TURNED_AWAY.includes(now.status) ? { ok: null, why: `Searching for "${field.name}" was turned away with HTTP ${now.status}` } : { ok: false, why: `Searching for "${field.name}" led to HTTP ${now.status}` } };
    return { search: now.address !== address || now.text !== before ? { ok: true, why: `Searching for "${field.name}" brought something up` } : { ok: null, why: `Searching for "${field.name}" changed nothing that Argus could see` } };
  } catch { return { search: { ok: null, why: "The search could not be tried to the end" } }; }
}

/** Presses Tab through the page. */
async function keys(send, read, note) {
  note("Walking through it with the Tab key");
  const unsure = (why) => ({ keyboard: { ok: null, why }, focus: { ok: null, why } });
  try {
    const stops = await read(START_KEYS);
    if (stops > MAX_STOPS) return unsure("The page has too many controls to walk through with Tab here");
    const key = { key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 };
    // Other things can take Tab too, so the walk only ends once it has come round to where it began.
    let round = false;
    for (let i = 1; i <= MAX_STOPS && !round; i++) {
      await send("Input.dispatchKeyEvent", { type: "rawKeyDown", ...key }, 3000);
      await send("Input.dispatchKeyEvent", { type: "keyUp", ...key }, 3000);
      if (i >= stops && i % 5 === 0) round = await read("window.__argusRound");
    }
    if (!round) return unsure("The Tab key did not come round to where it began, so this could not be judged");
    const { total, missed, plain } = await read(`(${probes.result})()`);
    if (total && missed.length === total) return unsure("The Tab key did not reach anything, so this could not be judged");
    const shown = (names) => names.slice(0, probes.max_named).join(", ") + (names.length > probes.max_named ? ` and ${names.length - probes.max_named} more` : "");
    return {
      keyboard: missed.length ? { ok: false, why: `Not reachable with Tab: ${shown(missed)}` } : { ok: true, why: "The page has every control reachable with the Tab key" },
      focus: plain.length ? { ok: false, why: `No visible focus on: ${shown(plain)}` } : { ok: true, why: "The page has a visible change on the focused control" },
    };
  } catch {
    return unsure("The page stopped responding while its controls were checked");
  }
}

/** A small Chrome DevTools client. The browser does the work, so little of the free processing time is used here. */
async function openBrowser(binding, tell) {
  const api = "https://browser/v1/devtools/browser";
  let answer;
  for (let attempt = 0; ; attempt++) {
    answer = await binding.fetch(api, { method: "POST" });
    if (answer.ok) break;
    const why = await answer.text();
    if (answer.status !== 429) throw new Error(`No browser: ${answer.status} ${why.slice(0, 200)}`);
    if (/today|daily/i.test(why)) throw new Refused("Today's free browser time is used up. It comes back at midnight UTC. The GitHub Action still works, and has no such limit.");
    if (attempt === 2) throw new Refused("All of Argus's eyes are busy. Try again in a minute.");
    tell({ step: "Waiting for a free browser" });
    await new Promise((done) => setTimeout(done, 11_000));
  }
  const { sessionId } = await answer.json();
  const { webSocket } = await binding.fetch(`${api}/${sessionId}`, { headers: { Upgrade: "websocket" } });
  if (!webSocket) throw new Error("The browser did not accept a connection");
  webSocket.accept();
  const waiting = new Map(), listening = new Set();
  let last = 0;
  webSocket.addEventListener("message", ({ data }) => {
    const message = JSON.parse(data);
    if (message.id) {
      const call = waiting.get(message.id);
      waiting.delete(message.id);
      if (message.error) call?.reject(new Error(message.error.message));
      else call?.resolve(message.result);
    } else for (const ear of listening) if (ear.method === message.method && ear.sessionId === message.sessionId) ear.heard(message.params);
  });
  webSocket.addEventListener("close", () => { for (const call of waiting.values()) call.reject(new Error("The browser closed")); });
  return {
    send(method, params = {}, sessionId, ms = 10_000) {
      return new Promise((resolve, reject) => {
        const id = ++last, timer = setTimeout(() => { waiting.delete(id); reject(new Error(`${method} took too long`)); }, ms);
        const end = (f) => (value) => { clearTimeout(timer); f(value); };
        waiting.set(id, { resolve: end(resolve), reject: end(reject) });
        webSocket.send(JSON.stringify({ id, method, params, sessionId }));
      });
    },
    /** Calls back for every such event until the returned function is called. */
    on(method, sessionId, heard) {
      const ear = { method, sessionId, heard };
      listening.add(ear);
      return () => listening.delete(ear);
    },
    /** True when the event arrives, false when it takes too long. */
    once(method, sessionId, ms) {
      return new Promise((done) => {
        const ear = { method, sessionId, heard: () => end(true) }, timer = setTimeout(() => end(false), ms);
        const end = (value) => { clearTimeout(timer); listening.delete(ear); done(value); };
        listening.add(ear);
      });
    },
    close() {
      try { webSocket.send(JSON.stringify({ id: ++last, method: "Browser.close" })); webSocket.close(); } catch { /* Already closed */ }
    },
  };
}
