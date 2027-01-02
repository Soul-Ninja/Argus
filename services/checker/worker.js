/**
 * The workspace behind the public website: sign-in, the websites of each account, and their tests.
 * A test opens a website in Cloudflare's browser and streams back what Argus sees, one JSON object per line.
 * First it only looks: it presses Tab, opens closed menus and tries a search box. Then, if the owner agrees, it uses the features.
 */
import { DurableObject } from "cloudflare:workers";
import probes from "./probes.json";
import { NoMind, countThoughts, ration, readChoice, understand } from "./agent.js";
import { STATE, useFeatures } from "./features.js";
import { LOAD_MS, PASS, VERCEL_KEY, VIEWS, click, openBrowser, openTab, pathOf, pause, settle } from "./tab.js";
import { Blocked, RISKY, Refused, choose, isPublic, readAddress, refuse, robots, sameSite } from "./rules.js";

const PAGES = 10;
const AT_ONCE = 3; // Pages open side by side, each on a desktop and a phone
const FREE_BROWSER_S = 600; // shortcut: the free plan's day, change it when the account moves to a paid plan
const TESTS_A_DAY = 10; // For one account
const MAX_SITES = 10;
const KEPT_RUNS = 10; // For each website
const SESSION_DAYS = 30;
const FEATURES_S = 60, FEATURES_AI = 20; // The browser time and the per cent of the AI share that are needed to start using features
const BUDGET_MS = 65_000; // Of browser time for one test. The free plan has ten minutes a day for everyone
const RETRY_MS = 22_000; // Kept free of new pages, to try failures again
const MAX_SAVED = 1_600_000; // Letters in one result. A row holds two million bytes
const MAX_STOPS = 200; // Tab presses on a page
const LOOKS = {
  loads: ["Page loads", ["desktop", "phone"]], speed: ["Server answers promptly", ["desktop"]],
  shift: ["Content stays in place", ["desktop", "phone"]], fits: ["Page fits the screen", ["desktop", "phone"]],
  images: ["Images load", ["desktop"]], names: ["Controls and images have names", ["desktop", "phone"]],
  clipped: ["Text isn't cut off", ["desktop", "phone"]], covered: ["Nothing covers a control", ["desktop", "phone"]],
  keyboard: ["Works with the keyboard", ["desktop"]], focus: ["Keyboard focus is visible", ["desktop"]],
  interaction: ["Menus and tabs open without freezing", ["desktop", "phone"]], search: ["Search answers", ["desktop"]],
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

const LINKS = `[...document.querySelectorAll("a[href]")].slice(0, 300).map((a) => a.href)`;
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
  seen.links = ${LINKS};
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
const FIGURES = ["cow", "peacock", "both"], COLOURS = ["green", "sky", "sun", "pink", "plum"];
const tidy = (value, most) => String(value ?? "").replace(/\s+/g, " ").trim().slice(0, most);
const readJson = (body) => { try { return Object(JSON.parse(body)); } catch { throw new Refused("Send this as JSON."); } };
const say = (status, problem) => Response.json({ problem }, { status, headers: PRIVATE });

// How the features did, or how the pages look when no feature was tried
const COUNTS = "coalesce(tried.passed, runs.passed) passed, coalesce(tried.failed, runs.failed) failed, coalesce(tried.unsure, runs.unsure) unsure, tried.run is not null tried";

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
      create table if not exists tried (run text primary key, passed integer, failed integer, unsure integer, events text not null);
      create table if not exists keys (site text primary key, key text not null);
      create table if not exists passes (site text primary key, pass text not null, by text not null);
      create table if not exists used (day text not null, account integer not null, tests integer not null, primary key (day, account));`);
    countThoughts(this.sql);
    this.furnish();
    this.ai = ration(env.AI, this.sql);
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
      if (route === "GET me") return Response.json({ ...this.home(account), credit: await this.credit(account) }, { headers: PRIVATE });
      if (route === "PATCH me") return this.decorate(account, (await request.text()).slice(0, 2000));
      if (route === "DELETE me") return this.forget(account);
      if (route === "DELETE session") return await this.signOut(request);
      if (route === "POST sites") return await this.addSite(account, request);
      const [site] = id ? this.sql("select id, address from sites where id = ? and account = ?", id, account.id) : [];
      if (what === "sites" && !site) return say(404, "That website isn't in your workspace.");
      if (route === "GET sites/:id") return Response.json({ ...site, ...this.sql("select name, own from extras where site = ?", site.id)[0], pass: this.door(site.id), runs: this.sql(`select id, at, ${COUNTS} from runs left join tried on run = id where site = ? order by at desc`, site.id) }, { headers: PRIVATE });
      if (route === "GET sites/:id/face") return this.face(site);
      if (route === "PATCH sites/:id") return this.rename(site, (await request.text()).slice(0, 2000));
      if (route === "PUT sites/:id/key") return this.keepKey(site, (await request.text()).slice(0, 2000));
      if (route === "DELETE sites/:id/key") return this.dropKey(site);
      if (route === "DELETE sites/:id") return this.removeSite(site);
      if (route === "POST sites/:id/runs") return this.start(account, site);
      const [run] = what === "runs" ? this.sql("select runs.id, site, address, runs.events, tried.events tried from runs join sites on sites.id = runs.site left join tried on run = runs.id where runs.id = ? and sites.account = ?", id, account.id) : [];
      if (what === "runs" && !run) return say(404, "That test isn't in your workspace.");
      if (route === "GET runs/:id") return new Response(run.events + (run.tried ?? ""), { headers: { ...PRIVATE, "Content-Type": "application/x-ndjson" } });
      if (route === "POST runs/:id/tests") return await this.tryFeatures(account, run, (await request.text()).slice(0, 20_000));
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
    for (const table of ["sessions", "looks", "caught"]) this.sql(`delete from ${table} where account = ?`, id);
    this.sql("delete from accounts where id = ?", id);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  used(id) {
    return this.sql("select tests from used where day = ? and account = ?", today(), id)[0]?.tests ?? 0;
  }

  /** How much is left, in per cent. The browser and the AI are shared by everyone, so the smallest of the three counts. */
  async credit({ id }) {
    if (!this.clock || Date.now() - this.clock.at > 30_000) {
      const limits = await this.env.BROWSER.fetch("https://browser/v1/limits").then((answer) => answer.json()).catch(() => null);
      this.clock = { at: Date.now(), used: limits?.usedBrowserTimeSeconds };
    }
    const parts = { you: 1 - this.used(id) / TESTS_A_DAY, ai: this.ai?.left() ?? 0, ...(this.clock.used >= 0 && { browser: 1 - this.clock.used / FREE_BROWSER_S }) };
    const shown = Object.fromEntries(Object.entries(parts).map(([name, part]) => [name, Math.round(Math.min(1, Math.max(0, part)) * 100)]));
    return { ...shown, left: Math.min(...Object.values(shown)) };
  }

  /** What the home page shows beside the results: names, pictures, things to fix and the bugs of each account. */
  furnish() {
    const known = this.sql("select 1 from sqlite_master where name = 'extras'").length;
    this.sql(`create table if not exists looks (account integer primary key, name text not null, figure text not null, colour text not null);
      create table if not exists extras (site text primary key, name text, face text, own text);
      create table if not exists found (site text not null, kind text not null, title text not null, why text not null, level text not null);
      create table if not exists caught (account integer not null, kind text not null, primary key (account, kind));`);
    if (known) return;
    // Results from before this was kept
    for (const { id } of this.sql("select id from sites")) {
      const [run] = this.sql("select runs.events, tried.events tried from runs left join tried on run = id where site = ? order by at desc limit 1", id);
      // An old result that cannot be read must not keep the whole workspace shut.
      try {
        if (run) this.remember(id, run.events.split("\n"));
        if (run?.tried) this.remember(id, run.tried.split("\n"), true);
      } catch (error) { console.error(`An old result was skipped: ${error.message}`); }
    }
  }

  /** Keeps the short facts of a result, so the home page never has to read whole results. */
  remember(site, lines, tried = false) {
    const all = (start) => lines.filter((line) => line.startsWith(`{"${start}"`)).map((line) => JSON.parse(line));
    const keep = (...fact) => this.sql("insert into found values (?, ?, ?, ?, ?)", site, ...fact);
    this.sql("insert or ignore into extras (site) values (?)", site);
    this.sql(`delete from found where site = ? and kind ${tried ? "=" : "<>"} 'test'`, site);
    if (tried) {
      const titles = new Map(all("tests").flatMap(({ tests }) => tests).map((test) => [test.id, test.title]));
      for (const { verdict: { id, verdict, saw, look } } of all("verdict")) if (verdict === "failed" || look) keep("test", titles.get(id) ?? "", String(saw ?? ""), look ? "look" : "failed");
      return;
    }
    // The same fault on a desktop and a phone is one thing to fix.
    const wrong = all("result").map(({ result }) => result).filter((result) => result.ok === false);
    for (const [, { kind, why, page }] of new Map(wrong.map((result) => [`${result.kind} ${["fits", "shift"].includes(result.kind) ? result.page : result.why}`, result]))) {
      keep(kind, page, why, "failed");
      this.sql("insert or ignore into caught select account, ? from sites where id = ?", kind, site);
    }
    const [first] = all("open"), face = all("picture").find(({ page, view }) => view === "desktop" && page === (first?.open ?? page));
    if (face) this.sql("update extras set face = ? where site = ?", face.picture, site);
  }

  face({ id }) {
    const [found] = this.sql("select face from extras where site = ? and face is not null", id);
    if (!found) return say(404, "There is no picture yet.");
    return new Response(Uint8Array.from(atob(found.face), (letter) => letter.charCodeAt(0)), { headers: { ...PRIVATE, "Cache-Control": "private, max-age=86400", "Content-Type": "image/webp" } });
  }

  /** The owner's own name and cover for the workspace. */
  decorate({ id }, body) {
    const { name, figure, colour } = readJson(body);
    if (!FIGURES.includes(figure) || !COLOURS.includes(colour)) throw new Refused("Pick one of the covers.");
    this.sql("insert or replace into looks values (?, ?, ?, ?)", id, tidy(name, 40), figure, colour);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  rename({ id }, body) {
    this.sql("insert into extras (site, name) values (?, ?) on conflict (site) do update set name = excluded.name", id, tidy(readJson(body).name, 60) || null);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  home({ id, login }) {
    const mine = "site in (select id from sites where account = ?)";
    return { login, left: TESTS_A_DAY - this.used(id), of: TESTS_A_DAY, look: this.sql("select name, figure, colour from looks where account = ?", id)[0],
      found: this.sql(`select site, kind, title, why, level from found where ${mine} order by level, rowid desc limit 30`, id),
      caught: this.sql("select kind from caught where account = ?", id).map(({ kind }) => kind),
      own: this.sql(`select site, own from extras where own <> '' and ${mine}`, id),
      steps: this.sql(`select count(*) > 0 looked, count(tried.run) > 0 used, count(*) > count(distinct site) again from runs left join tried on run = id where ${mine}`, id)[0],
      sites: this.sql(`select sites.id, address, extras.name, face is not null face, at, ${COUNTS} from sites left join extras on extras.site = sites.id
      left join runs on runs.id = (select id from runs where site = sites.id order by at desc limit 1) left join tried on run = runs.id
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
    this.sql("delete from tried where run in (select id from runs where site = ?)", id);
    this.sql("delete from runs where site = ?", id);
    this.sql("delete from passes where site = ?", id);
    for (const table of ["keys", "extras", "found"]) this.sql(`delete from ${table} where site = ?`, id);
    this.sql("delete from sites where id = ?", id);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  /** What the owner needs to know to let Argus in. The key itself is never sent back. */
  door(site) {
    const [found] = this.sql("select pass, by from passes where site = ?", site);
    return found && { ...found, key: this.sql("select 1 from keys where site = ?", site).length > 0 };
  }

  /** What Argus shows at the door of a website. */
  passes(site) {
    const [rule] = this.sql("select pass from passes where site = ?", site), [vercel] = this.sql("select key from keys where site = ?", site);
    return rule || vercel ? { ...(rule && { [PASS]: rule.pass }), ...(vercel && { [VERCEL_KEY]: vercel.key }) } : null;
  }

  /** Keeps the key that Vercel gives to testing tools. */
  keepKey({ id }, body) {
    let key;
    try { key = String(JSON.parse(body).key).trim(); } catch { throw new Refused("Send the key as JSON."); }
    if (!/^[\w-]{16,200}$/.test(key)) throw new Refused("That doesn't look like a secret from Vercel. Copy the whole value and nothing else.");
    this.sql("insert or replace into keys values (?, ?)", id, key);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  dropKey({ id }) {
    this.sql("delete from keys where site = ?", id);
    return new Response(null, { status: 204, headers: PRIVATE });
  }

  /** Looks at the website and works out what could be tested. */
  start(account, site) {
    return this.stream(account, site, async (tell, lines, pass) => {
      const { passed, failed, unsure } = await test(new URL(site.address), this.env.BROWSER, this.ai, tell, pass), id = crypto.randomUUID();
      // The website may have been removed in the meantime.
      this.sql("insert into runs select ?, id, ?, ?, ?, ?, ? from sites where id = ?", id, Date.now(), passed, failed, unsure, lines.join(""), site.id);
      this.sql("delete from runs where site = ? and id not in (select id from runs where site = ? order by at desc limit ?)", site.id, site.id, KEPT_RUNS);
      this.sql("delete from tried where run not in (select id from runs)");
      if (this.sql("select 1 from sites where id = ?", site.id).length) this.remember(site.id, lines);
      tell({ saved: id });
    });
  }

  /** Uses the features that the owner chose. A new try replaces the last one. */
  async tryFeatures(account, run, body) {
    const line = run.events.split("\n").find((each) => each.startsWith('{"plan"'));
    if (!line) throw new Refused("There is no plan for this test. Test the website again first.");
    const { plan } = JSON.parse(line), choice = readChoice(body, plan), home = new URL(run.address);
    // Said before anything starts, so the last result stays and the try does not count.
    this.clock = null;
    const { ai } = await this.credit(account), seconds = this.clock.used >= 0 ? FREE_BROWSER_S - this.clock.used : Infinity;
    if (ai < FEATURES_AI) throw new Refused("There isn't enough free AI left to use the features properly, so Argus didn't start. It comes back bit by bit over 24 hours. Your last result is still here.");
    if (seconds < FEATURES_S) throw new Refused("There isn't enough free browser time left to use the features properly, so Argus didn't start. It comes back at midnight UTC. Your last result is still here.");
    const own = choice.tests.filter((test) => test.id.startsWith("o")).map((test) => test.goal).join("\n");
    return this.stream(account, { id: run.site }, async (tell, lines, pass) => {
      this.sql("insert into extras (site, own) values (?, ?) on conflict (site) do update set own = excluded.own", run.site, own);
      tell({ tests: choice.tests });
      tell({ step: "Opening a browser" });
      await mustBePublic(home);
      const allowed = await rulesOf(home, pass), browser = await openBrowser(this.env.BROWSER, tell);
      Object.assign(browser, { tell, pass });
      try {
        // The account is used from here and never stored.
        const { passed, failed, unsure } = await useFeatures(browser, { ai: this.ai, home, allowed, ...choice, ms: (seconds - 5) * 1000 });
        this.sql("insert or replace into tried select id, ?, ?, ?, ? from runs where id = ?", passed, failed, unsure, lines.join(""), run.id);
        if (this.sql("select 1 from sites where id = ?", run.site).length) this.remember(run.site, lines, true);
      } finally { browser.close(); }
      tell({ saved: run.id });
    });
  }

  /** Runs one piece of work at a time and sends what happens to the visitor, a line for each event. */
  stream({ id: account }, site, work) {
    if (this.busy) return say(429, "Argus is looking at another website. Try again in a minute.");
    if (this.used(account) >= TESTS_A_DAY) return say(429, `You have used your ${TESTS_A_DAY} tests for today. They come back at midnight UTC. The GitHub Action has no such limit.`);
    this.busy = true;
    this.sql("delete from used where day <> ?", today());
    this.sql("insert into used values (?, ?, 1) on conflict do update set tests = tests + 1", today(), account);
    const { readable, writable } = new TransformStream();
    const writer = writable.getWriter(), encoder = new TextEncoder(), lines = [];
    let size = 0;
    // Not awaited, so a visitor who closes the page does not stop the test.
    const tell = (event) => {
      const line = JSON.stringify(event) + "\n";
      if (!event.step && !event.frame && !event.doing && !(event.picture && size + line.length > MAX_SAVED)) { lines.push(line); size += line.length; }
      writer.write(encoder.encode(line)).catch(() => {});
    };
    this.ctx.waitUntil((async () => {
      try {
        await work(tell, lines, this.passes(site.id));
      } catch (error) {
        const known = error instanceof Refused;
        if (!known) console.error(error.stack ?? String(error));
        if (error instanceof Blocked) {
          this.sql("insert into passes select id, ?, ? from sites where id = ? on conflict (site) do update set by = excluded.by where excluded.by <> ''", random(), error.by, site.id);
          tell({ pass: this.door(site.id) });
        }
        // Nothing was tested, so it does not count towards the day.
        if (error.early) this.sql("update used set tests = tests - 1 where day = ? and account = ?", today(), account);
        tell({ until: error.until, problem: known ? error.message : "Something went wrong inside Argus. This says nothing about the website." });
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
  const answer = await fetch(url, { redirect: "manual", headers: { "User-Agent": "Argus (+https://argus-web.pages.dev)", ...pass }, signal: AbortSignal.timeout(10_000) }).catch(() => null);
  const by = answer?.headers.get("x-vercel-mitigated") ? "Vercel" : answer?.headers.get("cf-mitigated") ? "Cloudflare" : null;
  await answer?.body?.cancel();
  if (by) throw Object.assign(new Blocked(by === "Vercel" && pass?.[VERCEL_KEY] ? "Vercel did not accept the secret. Copy it once more, or make a new one." : pass && by !== "Vercel" ? `${by} still turned Argus away. Check that the rule is published and that the pass is the same.` : `This website's firewall at ${by} is set to turn robots away.`, by), { early: true });
}

async function rulesOf(url, pass) {
  try {
    const answer = await fetch(new URL("/robots.txt", url), { redirect: "manual", headers: { "User-Agent": "Argus (+https://argus-web.pages.dev)", ...pass }, signal: AbortSignal.timeout(5000) });
    if (answer.ok) return robots(await answer.text());
  } catch { /* A site without the file has no rules */ }
  return () => true;
}

async function test(asked, binding, ai, tell, pass) {
  tell({ step: `Looking up ${asked.hostname}` });
  await mustBePublic(asked);
  const allowed = await rulesOf(asked, pass);
  if (!allowed(asked.pathname + asked.search)) throw new Refused("This website's robots.txt asks robots to stay away from that page, so Argus did too.");
  await mustBeWelcome(asked, pass);
  tell({ step: "Opening a browser" });
  const browser = await openBrowser(binding, tell);
  Object.assign(browser, { tell, pass });
  const until = Date.now() + BUDGET_MS;
  const results = [], failed = [], pages = [asked], links = new Map(), digests = [];
  let home = asked, stopped = false, bare = false, open = 0, jobs = [];
  const waiting = () => choose(links.keys(), home, allowed, [...pages, home]);

  async function look(url, from) {
    const page = pathOf(url), first = url === asked;
    tell({ open: page, from });
    tell({ step: `Looking at ${page}` });
    const found = (more, now) => { if (first && now) home = now; more.forEach((link) => links.has(link) || links.set(link, page)); fill(); };
    const both = await Promise.all(Object.keys(VIEWS).map((view) => visit(browser, url, view, { first, found }).catch((error) => {
      if (first) throw error;
      return gone("Argus could not finish looking at this page", null);
    })));
    if (first) {
      const [{ judged: { loads: { ok, why } }, blocked }] = both;
      if (blocked) throw new Blocked(`${why}. Its protection against robots is probably on.`, "");
      if (ok === null && !("bare" in both[0])) throw new Refused(`${why}, so Argus can't judge it.`);
    }
    both.forEach((seen, i) => {
      const view = Object.keys(VIEWS)[i];
      bare ||= !!seen.bare;
      if (seen.digest) digests.push(seen.digest);
      if (seen.picture) tell({ picture: seen.picture, view, page });
      for (const [kind, { ok, why }] of Object.entries(seen.judged)) {
        const result = { kind, check: LOOKS[kind][0], page, view, ok, why };
        results.push(result);
        if (ok === false) failed.push(result);
        else tell({ result });
      }
    });
    tell({ looked: page });
  }
  /** Opens the next pages while there is room and time. Called whenever links are found or a page is finished. */
  function fill() {
    while (open < AT_ONCE && pages.length < PAGES) {
      const [next] = waiting();
      if (!next) return;
      if (Date.now() > until - RETRY_MS) { stopped = true; return; }
      pages.push(next);
      start(next, [...links].find(([link]) => pathOf(new URL(link)) === pathOf(next))?.[1]);
    }
  }
  function start(url, from) {
    open++;
    // An error is kept until its turn below, so that none goes unheard.
    jobs.push(look(url, from).then(() => null, (error) => error).then((error) => { open--; if (!error) fill(); return error; }));
  }
  try {
    start(asked);
    while (jobs.length) { const error = await jobs.shift(); if (error) throw error; }
    // A failure only counts when a second, fresh visit sees it too. Fewer pages are open now, so a busy browser is not the cause.
    jobs = [...new Set(failed.map((r) => `${r.view} ${r.page}`))].map((key) => failed.filter((r) => `${r.view} ${r.page}` === key));
    await Promise.all([1, 2].map(async () => {
      for (let mine; (mine = jobs.shift());) {
        const [{ page, view }] = mine;
        let again = null;
        if (Date.now() < until - LOAD_MS / 2) {
          tell({ step: `Trying ${page} again in a fresh browser window` });
          again = await visit(browser, pages.find((p) => pathOf(p) === page), view, { only: mine.map((r) => r.kind) }).catch(() => null);
        } else stopped = true;
        for (const result of mine) {
          const second = again?.judged[result.kind];
          if (second?.ok !== false) Object.assign(result, { ok: null, why: again ? `${result.why}. A second try did not see it, so this is not certain` : `${result.why}. There was no time to try it again` });
          tell({ result });
        }
      }
    }));
  } finally {
    browser.close();
  }
  const count = (ok) => results.filter((r) => r.ok === ok).length;
  const done = { passed: count(true), failed: count(false), unsure: count(null), stopped, bare, left: waiting().slice(0, 50).map(pathOf) };
  tell({ done });
  if (digests.length) {
    tell({ step: "Working out what this website is for" });
    digests.sort((a, b) => (b.path === pathOf(asked)) - (a.path === pathOf(asked)));
    try { tell({ plan: { ...await understand(ai, digests), start: pathOf(asked) } }); } catch (error) {
      if (!(error instanceof NoMind)) console.error(error.stack ?? String(error));
      tell({ noplan: error instanceof NoMind ? error.message : "Argus could not work out what this website is for." });
    }
  }
  return done;
}

const gone = (why, ok = false, blocked = false) => ({ judged: { loads: { ok, why } }, blocked });

/**
 * One page in a window of its own, with no cookies from the one before. It tells `found` which links it meets.
 * With `only`, it takes just the steps that those checks need.
 */
async function visit(browser, url, view, { first = false, found = () => {}, only }) {
  const wants = (...kinds) => !only || kinds.some((kind) => only.includes(kind));
  const where = pathOf(url), note = (text) => browser.tell({ note: text, view, page: where });
  const tab = await openTab(browser, url, view, { frame: (frame) => browser.tell({ frame, view, page: where }) }), { send, read, sessionId } = tab;
  try {
    note("Opening the page");
    let whole = false;
    const loaded = browser.once("Page.loadEventFired", sessionId, LOAD_MS).then((value) => { whole = value; });
    const { errorText } = await send("Page.navigate", { url: url.href }, LOAD_MS).catch(() => ({ errorText: "no answer in time" }));
    if (errorText === "net::ERR_BLOCKED_BY_CLIENT") return gone("The browser refuses pages without https", null);
    if (errorText) return gone(`The page did not open (${errorText.replace("net::", "")})`);
    // One slow file must not hold up a page that can already be seen.
    await Promise.race([loaded, tab.drawn.then(() => pause(2000))]);
    // Checked before waiting for anything else. Some protections would let a patient browser in, but the answer was no.
    const answer = await read("performance.getEntriesByType('navigation')[0]?.responseStatus ?? 0").catch(() => 0);
    if (TURNED_AWAY.includes(answer)) return gone(`The website turned Argus away with HTTP ${answer}`, null, true);
    note("Waiting for it to settle");
    let seen, settled;
    for (let attempt = 0; !seen; attempt++) {
      try {
        settled = await read(settle());
        seen = await read(LOOK);
      } catch (error) {
        // Some pages reload themselves once after they open, which ends whatever was being read.
        if (attempt === 2 || !/navigated|context/i.test(String(error))) return gone("The page stopped responding while it was checked", null);
      }
    }
    const now = new URL(seen.url);
    if (refuse(now) || !sameSite(now, url)) {
      if (!first) return gone(`The page leads to another address, ${now.hostname}, which is not part of this website`, null);
      if (!refuse(now)) throw new Refused(`That address leads to another website, ${now.hostname}. Paste that address if you have permission to test it.`);
      throw new Refused("That address leads somewhere Argus may not go.");
    }
    const loads = { ok: seen.status < 400, why: `The page responded with HTTP ${seen.status || 200}` };
    const unfinished = loads.ok && settled.busy;
    const judged = { loads };
    let picture, digest;
    if (loads.ok) {
      if (view === "desktop" && !only) digest = await read(STATE).then(({ text, controls }) => ({ path: where, text, controls }), () => null);
      found(seen.links, view === "desktop" && now);
      Object.assign(judged, judge(seen));
      const early = !whole;
      if (!only) picture = await photograph(send, read, view, first);
      if (wants("images")) {
        note("Scrolling through it");
        await read(SCROLL);
      }
      // Pictures that were still on their way are looked at once more.
      if (early) judged.images = whole ? judge({ images: await read(`(${probes.images})()`) }).images : { ok: null, why: "The page was still loading after Argus had looked at everything else" };
      if (view === "desktop" && wants("keyboard", "focus")) Object.assign(judged, await keys(send, read, note));
      if (wants("interaction")) Object.assign(judged, await menus(send, read, note, found));
      if (view === "desktop" && (first || only?.includes("search"))) Object.assign(judged, await search(browser, sessionId, send, read, note));
      if (unfinished) judged.loads = { ok: null, why: "The page still showed that it was loading after 9 seconds, so Argus may not have seen all of it" };
      for (const kind of Object.keys(judged)) if (!LOOKS[kind][1].includes(view)) delete judged[kind];
    }
    return { judged, picture, digest, bare: settled.bare };
  } finally {
    tab.close();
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

async function photograph(send, read, view, large) {
  const { width, height } = VIEWS[view];
  await read("scrollTo({top: 0, left: 0, behavior: 'instant'})");
  const shot = await send("Page.captureScreenshot", { format: "webp", quality: 60, clip: { x: 0, y: 0, width, height, scale: (view === "desktop" ? 0.6 : 0.8) * (large ? 1 : 0.8) } }).catch(() => null);
  return shot?.data;
}

const point = (e) => `const box = ${e}.getBoundingClientRect(); return {x: box.x + box.width / 2, y: box.y + box.height / 2, name};`;
// A click lands on whatever is on top, so that has to be the thing itself.
const REACHABLE = `const reachable = (e) => {
  e.scrollIntoView({block: "center", behavior: "instant"});
  const box = e.getBoundingClientRect(), top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
  return !!top && e.contains(top);
};`;
// The next closed menu or tab that has not been tried. Nothing in a form, and nothing that sounds like it ends or removes something.
const MENU = (tried) => `(() => {${REACHABLE}
  const risky = ${RISKY}, tried = ${JSON.stringify(tried)};
  const label = (e) => (e.getAttribute("aria-label") || e.innerText || "").trim().replace(/\\s+/g, " ").slice(0, 60);
  const menu = [...document.querySelectorAll("button[aria-expanded=false], [role=button][aria-expanded=false], button[aria-haspopup]:not([aria-expanded=true]), [role=tab][aria-selected=false], summary")].find((e) => {
    const box = e.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && !e.closest("form, details[open], [aria-hidden=true], [inert], :disabled, [aria-disabled=true], a[href]")
      && label(e) && !tried.includes(label(e)) && !risky.test(label(e)) && reachable(e);
  });
  if (!menu) return null;
  const name = label(menu);
  ${point("menu")}
})()`;
const SEARCH = `(() => {${REACHABLE}
  const field = [...document.querySelectorAll("input")].find((e) => {
    const box = e.getBoundingClientRect(), says = [e.type, e.name, e.id, e.placeholder, e.getAttribute("aria-label"), e.getAttribute("role")].join(" ");
    return ["text", "search", ""].includes(e.type) && /search|\\bq\\b/i.test(says) && box.width > 30 && box.height > 5 && !e.disabled && !e.readOnly && !e.value
      && e.checkVisibility({visibilityProperty: true, opacityProperty: true}) && (!e.form || e.form.method === "get");
  });
  if (!field || !reachable(field)) return null;
  // A word from the page itself, since the website should know about it.
  const words = [...document.querySelectorAll("main h1, main h2, main h3, h1, h2, h3")].flatMap((h) => h.innerText.match(/[\\p{L}]{4,}/gu) || []);
  const name = (words.find((w) => !/^(search|home|menu|welcome|with|your|from|this|that|what|trending)$/i.test(w)) || "test").toLowerCase();
  ${point("field")}
})()`;

/** Opens up to three closed menus and tabs, as a visitor would, and closes each again. */
async function menus(send, read, note, found) {
  const tried = [], slow = [];
  try {
    await read(`(${probes.watch})()`);
    for (let menu; tried.length < 3 && (menu = await read(MENU(tried)));) {
      tried.push(menu.name);
      note(`Opening “${menu.name}”`);
      await click(send, menu);
      const { ms } = await read(`(${probes.slowest})()`);
      if (ms > probes.freeze_ms) slow.push(menu.name);
      await pause(600);
      found(await read(LINKS));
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
    for (let i = 0; i < MAX_STOPS && !round; i += 5) {
      // Sent together, since the browser keeps them in order and each answer takes a while to arrive.
      await Promise.all(Array.from({ length: 10 }, (_, n) => send("Input.dispatchKeyEvent", { type: n % 2 ? "keyUp" : "rawKeyDown", ...key }, 5000)));
      if (i + 5 >= stops) round = await read("window.__argusRound");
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

