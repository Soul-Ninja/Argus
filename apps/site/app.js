const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
// Everything about a tested website is set as text, never as HTML.
const make = (tag, text, className) => Object.assign(document.createElement(tag), { textContent: text ?? "", className: className ?? "" });
const icon = (name) => { const box = document.createElement("span"); box.innerHTML = `<svg class="icon ${name}" aria-hidden="true"><use href="#i-${name}"/></svg>`; return box.firstChild; };
const press = (text, className, act) => { const button = make("button", text, className); button.type = "button"; button.addEventListener("click", act); return button; };
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const nameOf = (address) => { const url = new URL(address); return url.hostname + (url.pathname === "/" ? "" : url.pathname) + url.search; };
const labelOf = (site) => site.name || nameOf(site.address);
const LOST = "Argus can't be reached right now. Try again in a minute.";
const WORDS = { passed: "Passed", failed: "Failed", unsure: "Not certain", blocked: "Blocked", skipped: "Not run", waiting: "Waiting" };

/** Asks the workspace. A visitor whose sign-in has ended goes back to the door. */
async function ask(method, path, body) {
  const answer = await fetch(`/api/${path}`, { method, body: body && JSON.stringify(body) }).catch(() => { throw new Error(LOST); });
  if (answer.status === 401) { knock(); throw new Error("Sign in first."); }
  if (!answer.ok) throw new Error((await answer.json().catch(() => ({}))).problem ?? LOST);
  return answer;
}

function knock(problem = "") {
  $("#inside").hidden = true;
  $("#door").hidden = false;
  $("#door-trouble").textContent = problem;
}

// ---- Moving around. The part after # says which screen is open.
let open = 0;
async function show() {
  const mine = ++open, [view, id] = (location.hash.slice(1) || "home").split("/");
  const screen = ["home", "new", "site", "settings"].includes(view) ? view : "home";
  all(".view").forEach((v) => { v.hidden = v.id !== screen; });
  const current = () => mine === open;
  $("#home-trouble").textContent = "";
  const loading = screen === "site" ? site(id, current) : null;
  const me = await (await ask("GET", "me")).json();
  if (!current()) return;
  welcome(me);
  here();
  if (screen === "home") home(me);
  if (screen === "new") $("#address").focus();
  await loading;
}
const here = () => all(".side a").forEach((a) => (a.pathname === location.pathname && a.hash === (location.hash || "#home") ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
const go = (error) => { if (!$("#inside").hidden) { $("#home-trouble").textContent = $("#site-trouble").textContent = $("#trouble").textContent = error.message; } else if ($("#door").hidden) knock(error.message); };
addEventListener("hashchange", () => { scrollTo(0, 0); show().catch(go); });

function credit({ credit: { left, you, ai, browser }, left: tests, of }) {
  all("[data-credit]").forEach((each) => { each.textContent = `${left}%`; });
  const bar = (part) => { const box = make("span", "", part < 20 ? "bar-of low" : "bar-of"), fill = make("i"); fill.style.scale = `${part / 100} 1`; box.append(fill); return box; };
  $("[data-credit-bar]").style.scale = `${left / 100} 1`;
  $(".side .bar-of").classList.toggle("low", left < 20);
  $("#parts").replaceChildren(...[["Your own tests", you, `${tests} of ${of} left`], ["AI, shared by everyone", ai, ai ? "" : "Used up for now, so features can't be tested"], ["Browser time, shared by everyone", browser, browser === 0 ? "Used up for now, so no website can be opened" : ""]]
    .filter(([, part]) => part !== undefined).map(([name, part, note]) => {
      const row = make("div"), label = make("dt", name);
      if (note) label.append(make("small", note));
      row.append(label, make("dd", `${part}%`), bar(part));
      return row;
    }));
  $("#refill").textContent = `The AI comes back bit by bit, 24 hours after it was used. Tests and browser time fill up again ${when(new Date().setUTCHours(24, 0, 0, 0))}.`;
}
function welcome(me) {
  const { login, sites, credit: today } = me;
  credit(me);
  $("#login").textContent = $("#settings-name").textContent = login;
  $(".face").textContent = login[0];
  $("#left").textContent = `${today.left}% of the credit left`;
  $("#recent").hidden = !sites.length;
  $("#recent ul").replaceChildren(...sites.slice(0, 6).map((each) => {
    const item = make("li"), link = make("a", labelOf(each));
    link.href = `#site/${each.id}`;
    link.title = nameOf(each.address);
    item.append(link);
    return item;
  }));
  $("#door").hidden = true;
  $("#inside").hidden = false;
}

function marks({ passed, failed, unsure }) {
  const box = make("span", "", "marks");
  for (const [n, kind, word] of [[passed, "passed", "passed"], [failed, "failed", "failed"], [unsure, "unsure", "not certain"]]) if (n) { const mark = make("span", `${n} ${word}`, kind); mark.prepend(icon(kind)); box.append(mark); }
  return box;
}
function ago(at) {
  const minutes = Math.round((Date.now() - at) / 60000);
  const [n, unit] = minutes < 60 ? [minutes, "minute"] : minutes < 1440 ? [Math.round(minutes / 60), "hour"] : [Math.round(minutes / 1440), "day"];
  return n ? new Intl.RelativeTimeFormat("en").format(-n, unit) : "just now";
}
/** A time today or tomorrow, on the visitor's own clock. */
function when(at) {
  const day = new Date(at).toDateString() === new Date().toDateString() ? "today" : "tomorrow";
  return `${day} at ${new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" })}`;
}
/** A table with a heading for each column. Cells are texts or elements. */
function table(headings, rows, className) {
  const box = make("table", "", className), head = make("thead"), body = make("tbody"), top = make("tr");
  top.append(...headings.map((heading) => Object.assign(make("th", heading), { scope: "col" })));
  head.append(top);
  body.append(...rows.map((cells) => { const row = make("tr"); row.append(...cells.map((cell, i) => { const box = make("td"); box.dataset.name = headings[i]; box.append(cell); return box; })); return row; }));
  box.append(head, body);
  return box;
}

let menuSite = null, shown = {};
const SITE_MENU = (each) => {
  const more = press("", "dots", () => menu($("#site-menu"), more, each));
  more.setAttribute("aria-label", `More for ${labelOf(each)}`);
  more.setAttribute("aria-haspopup", "menu");
  more.append(icon("dots"));
  return more;
};
const linkTo = (site, text, className) => Object.assign(make("a", text, className), { href: `#site/${site}` });
const NEWS = [ // Newest first. Only things that are really there
  ["2 January 2027", "Your workspace, your way", "Give it a name and a cover, and name your websites."],
  ["2 January 2027", "Argus tests your features", "It says what your website is for, asks what to test, and uses it on a live map."],
  ["2 January 2027", "An easier way in on Vercel", "One button opens the exact page where you let Argus in."],
];
const FAULTS = {
  loads: "A page doesn't open", fits: "Too wide for the screen", covered: "A control is covered", keyboard: "The keyboard can't reach everything",
  focus: "You can't see where the keyboard is", names: "Something has no name for screen readers", images: "Pictures are missing",
  clipped: "Text is cut off", shift: "The page jumps while loading", speed: "The server is slow",
  interaction: "A menu freezes the page", search: "The search leads to an error",
};
const BUGS = {
  loads: "Dead page", fits: "Too wide", covered: "Covered button", keyboard: "No keyboard", focus: "Lost focus", names: "No name",
  images: "Missing picture", clipped: "Cut-off text", shift: "Jumpy page", speed: "Slow server", interaction: "Frozen menu",
};
const bug = (kind) => { const box = document.createElement("span"); box.className = "bug-art"; box.innerHTML = `<svg viewBox="-70 -62 140 70" aria-hidden="true"><use href="art/bugs.svg#${kind === "search" ? "loads" : kind}" x="-70" y="-62" width="140" height="70"/></svg>`; return box; };

function dress(look, login) {
  const { name, figure = "cow", colour = "green" } = look ?? {};
  const cover = $("#cover");
  cover.dataset.figure = figure;
  cover.dataset.colour = colour;
  $("#cover-name").textContent = name || `${login}'s workspace`;
}
let mine = null;
function home(me) {
  const { sites, login, look, found, caught, own, steps } = mine = me, by = new Map(sites.map((each) => [each.id, each]));
  dress(look, login);
  const broken = found.filter((each) => each.level === "failed").length, tested = sites.filter((each) => each.at);
  $("#cover-news").textContent = !sites.length ? "Give Argus an address. It looks around, asks what to test, and uses the website while you watch."
    : !tested.length ? "Your website is here. Let Argus take a first look." : broken ? `${plural(broken, "thing")} to fix. Argus last looked at ${labelOf(tested[0])} ${ago(tested[0].at)}.` : `Nothing is proven broken. Argus last looked at ${labelOf(tested[0])} ${ago(tested[0].at)}.`;

  const first = sites.at(0), last = tested[0];
  const path = [
    ["Add a website", "Any website that is yours, or that you may test.", sites.length > 0, "#new", "Add one"],
    ["Let Argus look around", "It opens the pages on a desktop and a phone.", !!steps.looked, first && `#site/${first.id}`, "Open it"],
    ["Test its features", "Choose what Argus should try for you.", !!steps.used, last && `#site/${last.id}`, "Choose tests"],
    ["Make it yours", "Pick a name and a cover for this workspace.", !!look, null, "Make it yours"],
    ["Fix it, test again", "See whether the fix really worked.", !!steps.again, last && `#site/${last.id}`, "Test again"],
  ];
  const done = path.filter(([, , ok]) => ok).length, next = path.findIndex(([, , ok]) => !ok);
  $("#start").hidden = done === path.length;
  $("#start-count").textContent = `${done} of ${path.length} done`;
  $("#path").replaceChildren(...path.map(([title, text, ok, href, action], i) => {
    const item = make("li", "", ok ? "done" : i === next ? "next" : ""), eye = make("span", "", "step-eye"), words = make("div");
    words.append(make("h3", title), make("p", text, "soft"));
    if (ok) words.firstChild.append(make("span", " (done)", "unseen"));
    if (i === next) words.append(href ? Object.assign(make("a", action, "button small"), { href }) : press(action, "button small", openDress));
    item.append(eye, words);
    return item;
  }));

  $("#sites").replaceChildren(sites.length ? table(["Website", "Last result", "Tested", ""], sites.map((each) => {
    const cell = make("span", "", "site-cell"), face = make("span", "", "face-of"), words = make("span"), link = linkTo(each.id, labelOf(each));
    if (each.face) face.append(Object.assign(new Image(), { src: `/api/sites/${each.id}/face?${each.at}`, alt: "", loading: "lazy" })); else face.append(make("span", labelOf(each)[0].toUpperCase()));
    words.append(link);
    if (each.name) words.append(make("small", nameOf(each.address)));
    cell.append(face, words);
    return [cell, each.at ? marks(each) : make("span", "Not tested yet", "soft"), each.at ? ago(each.at) : "", SITE_MENU(each)];
  }), "sites") : make("p", "None yet. The first one appears here with its picture.", "soft"));

  const shownFixes = found.filter((each) => by.has(each.site)).slice(0, 5);
  $("#fixes").replaceChildren(...(shownFixes.length ? shownFixes.map((each) => {
    const item = make("li"), words = make("div"), test = each.kind === "test";
    words.append(linkTo(each.site, test ? each.title : FAULTS[each.kind]), make("p", test ? each.why : `${each.why}.`, "soft"), make("small", `${labelOf(by.get(each.site))}${each.level === "look" ? ", worth a look" : ""}`));
    item.append(test ? icon(each.level === "look" ? "unsure" : "failed") : bug(each.kind), words);
    return item;
  }) : [make("li", tested.length ? "Nothing right now. Problems from your latest tests show up here." : "Problems from your tests will show up here.", "soft")]));

  const had = new Set(caught.map((kind) => (kind === "search" ? "loads" : kind)));
  $("#jar-count").textContent = `${had.size} of ${Object.keys(BUGS).length} caught`;
  $("#jar").replaceChildren(...Object.entries(BUGS).map(([kind, name]) => {
    const item = make("li", "", had.has(kind) ? "" : "missing");
    item.append(bug(kind), make("span", name));
    if (!had.has(kind)) item.lastChild.append(make("span", ", not caught yet", "unseen"));
    item.title = FAULTS[kind];
    return item;
  }));

  const lines = own.filter((each) => by.has(each.site)).flatMap((each) => each.own.split("\n").map((line) => [line, by.get(each.site)]));
  $("#own").replaceChildren(...(lines.length ? lines.slice(0, 6).map(([line, site]) => { const item = make("li"); item.append(linkTo(site.id, line), make("small", labelOf(site))); return item; })
    : [make("li", "Write a test in your own words, such as “Reply to a recipe and see the reply appear”. You can add one each time Argus asks what to test, and it is saved here.", "soft")]));
  $("#news").replaceChildren(...NEWS.map(([day, title, text]) => { const item = make("li"); item.append(make("h3", title), make("p", text, "soft"), make("small", day)); return item; }));
}

/** The peacock watches the pointer, like the eyes on the website. */
addEventListener("pointermove", ({ clientX, clientY }) => {
  if ($("#home").hidden) return;
  all("#cover .peacock i").forEach((pupil) => {
    const box = pupil.getBoundingClientRect(), dx = clientX - box.x, dy = clientY - box.y, far = Math.hypot(dx, dy) || 1, reach = Math.min(1, far / 160);
    pupil.style.setProperty("--x", ((dx / far) * reach).toFixed(2));
    pupil.style.setProperty("--y", ((dy / far) * reach).toFixed(2));
  });
}, { passive: true });

/** A small form in a window. Saving closes it, and a problem is shown inside. */
function formIn(box, save) {
  const trouble = $(".trouble", box), button = $("[type=submit]", box);
  $("[data-no]", box).addEventListener("click", () => box.close());
  $("form", box).addEventListener("submit", async (event) => {
    event.preventDefault();
    trouble.textContent = "";
    button.disabled = true;
    try { await save(); box.close("saved"); await show(); } catch (error) { trouble.textContent = error.message; }
    button.disabled = false;
  });
}
const dressing = $("#dress"), chosen = (name) => $(`[name=${name}]:checked`, dressing)?.value;
function openDress() {
  const { look } = mine;
  $("#workspace-name").value = look?.name ?? "";
  for (const [name, value] of [["figure", look?.figure ?? "cow"], ["colour", look?.colour ?? "green"]]) $(`[name=${name}][value=${value}]`, dressing).checked = true;
  dressing.returnValue = "";
  dressing.showModal();
}
$("#decorate").addEventListener("click", openDress);
// The cover behind the window shows the choice at once, and goes back when it is not saved.
dressing.addEventListener("input", () => dress({ name: $("#workspace-name").value.trim(), figure: chosen("figure"), colour: chosen("colour") }, mine.login));
dressing.addEventListener("close", () => { if (dressing.returnValue !== "saved") dress(mine.look, mine.login); });
formIn(dressing, () => ask("PATCH", "me", { name: $("#workspace-name").value, figure: chosen("figure"), colour: chosen("colour") }));
formIn($("#name-it"), () => ask("PATCH", `sites/${menuSite.id}`, { name: $("#new-name").value }));
$("[data-rename]").addEventListener("click", () => { $("#new-name").value = menuSite.name ?? ""; $("#name-it .trouble").textContent = ""; $("#name-it").showModal(); });

// ---- Menus and questions
function menu(box, button, about = null) {
  menuSite = about ?? shown;
  if (box.id === "site-menu") {
    $("[data-open]", box).href = menuSite.address;
    $("[data-forget-key]", box).hidden = about !== null || !shown.pass?.key;
    $("[data-print]", box).hidden = about !== null || $("#report").hidden;
  }
  box.showPopover();
  const at = button.getBoundingClientRect(), wide = box.offsetWidth, high = box.offsetHeight;
  box.style.left = `${Math.max(8, Math.min(at.right - wide, innerWidth - wide - 8))}px`;
  if (box.id === "me-menu") box.style.left = `${at.left}px`;
  box.style.top = `${at.bottom + high + 12 > innerHeight ? Math.max(8, at.top - high - 6) : at.bottom + 6}px`;
  $("[role=menuitem]:not([hidden])", box).focus();
}
all("[data-menu]").forEach((button) => button.addEventListener("click", () => menu($(`#${button.dataset.menu}`), button)));
all(".menu").forEach((box) => {
  box.addEventListener("click", () => box.hidePopover());
  box.addEventListener("keydown", (event) => {
    const items = all("[role=menuitem]:not([hidden])", box), i = items.indexOf(document.activeElement);
    const next = { ArrowDown: i + 1, ArrowUp: i - 1, Home: 0, End: -1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    items.at(next % items.length).focus();
  });
});
/** Asks once more before something is gone for good. */
function sure(title, text, yes, act) {
  const box = $("#sure"), trouble = $(".trouble", box), button = $("[data-yes]", box);
  $("#sure-title").textContent = title;
  $("#sure-text").textContent = text;
  trouble.textContent = "";
  button.textContent = yes;
  button.disabled = false;
  button.onclick = async () => { button.disabled = true; try { await act(); box.close(); } catch (error) { trouble.textContent = error.message; } button.disabled = false; };
  $("[data-no]", box).onclick = () => box.close();
  box.showModal();
}
$("#forget").addEventListener("click", () => sure("Delete your account?", "Your account, websites and results will be gone for good.", "Delete account", async () => { await ask("DELETE", "me"); knock("Your account is deleted."); }));
$("[data-remove]").addEventListener("click", () => {
  const { id, address } = menuSite;
  sure(`Delete ${labelOf(menuSite)}?`, "The website and its results will be gone from your workspace for good. The website itself is not touched.", "Delete website", async () => {
    await ask("DELETE", `sites/${id}`);
    if (location.hash === "#home" || !location.hash) await show(); else location.hash = "home";
  });
});
all("[data-leave]").forEach((button) => button.addEventListener("click", () => ask("DELETE", "session").then(() => knock(), go)));
$("[data-print]").addEventListener("click", () => print());

// ---- A new test
const form = $("#test"), address = $("#address"), trouble = $("#trouble");
let startNow = "";
form.addEventListener("submit", async (event) => {
  event.preventDefault();
  trouble.textContent = "";
  if (!address.value.trim()) { trouble.textContent = "Type the address of a website first."; address.focus(); return; }
  if (!form.permission.checked) { trouble.textContent = "Tick the box first. Argus only tests websites with permission."; form.permission.focus(); return; }
  const button = $("button", form);
  button.disabled = true;
  try {
    const { id } = await (await ask("POST", "sites", { url: address.value, permission: true })).json();
    startNow = id;
    location.hash = `site/${id}`;
    form.reset();
  } catch (error) { trouble.textContent = error.message; }
  button.disabled = false;
});

// ---- One website
let result = null;
const again = $("#again"), map = makeMap($("#map"), (page) => result?.openPage(page));
async function site(id, current) {
  $("#site-trouble").textContent = $("#step").textContent = "";
  $("#result").hidden = true;
  // Until the website is here, its buttons would act on the one before.
  $(".tools").inert = true;
  const found = await (await ask("GET", `sites/${id}`)).json();
  if (!current()) return;
  shown = found;
  $(".tools").inert = false;
  $("#site-name").textContent = labelOf(found);
  $("#site-name").title = nameOf(found.address);
  $("#site-name").focus({ preventScroll: true });
  past(found.runs, found.runs[0]?.id);
  // Once a test got in, the box has done its work.
  showPass(found.pass?.key && found.runs.length ? null : found.pass);
  if (startNow === id) { startNow = ""; $("#inside").hidden = false; return run(current); }
  if (found.runs.length) await replay(found.runs[0].id, current);
}
function past(runs, chosen) {
  $("#history").hidden = runs.length < 2;
  $("#past").replaceChildren(...runs.map((r) => {
    const item = make("li"), button = press("", "", () => {
      all("#past button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      const mine = open;
      replay(r.id, () => mine === open).then(() => scrollTo({ top: 0, behavior: "smooth" }), go);
    });
    button.setAttribute("aria-pressed", String(r.id === chosen));
    button.append(make("span", new Date(r.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })), marks(r));
    item.append(button);
    return item;
  }));
}
async function replay(id, current) {
  const text = await (await ask("GET", `runs/${id}`)).text();
  if (!current()) return;
  result = fresh(id, false);
  for (const line of text.split("\n")) if (line) result.hear(JSON.parse(line));
  result.end();
}
/** Hears a test as it happens, line by line. */
async function listen(path, body, current, mine) {
  again.disabled = true;
  document.body.dataset.testing = "";
  $("#site-trouble").textContent = "";
  $("#pass").hidden = true;
  const { id } = shown;
  try {
    const reader = (await ask("POST", path, body)).body.pipeThrough(new TextDecoderStream()).getReader();
    let text = "", saved = false;
    for (;;) {
      const { value, done } = await reader.read().catch(() => { throw new Error("The connection was lost. The test carries on, so look again in a minute."); });
      if (done) break;
      const lines = (text += value).split("\n");
      text = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        if (event.saved) { saved = true; mine.id = event.saved; }
        if (event.pass && current()) { shown.pass = event.pass; showPass(event.pass); }
        if (event.problem) throw new Error(event.problem + (event.until ? ` It comes back ${when(event.until)}.` : ""));
        if (current()) mine.hear(event);
      }
    }
    if (!saved) throw new Error("The test stopped early. Try again in a minute.");
    if (current()) { mine.end(); const { runs } = await (await ask("GET", `sites/${id}`)).json(); if (current()) past(runs, mine.id); }
  } catch (error) {
    if (current()) { 
      $("#site-trouble").textContent = error.message;
      // When nothing new was learned, the last result is shown again.
      if (!mine.broke() && shown.runs.length) await replay(mine.id ?? shown.runs[0].id, current).catch(() => {});
    }
  }
  again.disabled = false;
  delete document.body.dataset.testing;
  ask("GET", "me").then((answer) => answer.json()).then(credit, () => {});
}
function run(current) {
  result = fresh(null, true);
  $("#step").textContent = "Opening its eyes…";
  return listen(`sites/${shown.id}/runs`, undefined, current, result);
}
again.addEventListener("click", () => { const mine = open; run(() => mine === open); });

/** How the owner lets Argus through their own firewall. */
function showPass(given) {
  $("#pass").hidden = !given;
  if (!given) return;
  $("#pass-value").textContent = given.pass;
  $("#pass-why").textContent = `${given.by || "Something"} in front of this website turns robots away, and Argus is one. It doesn't sneak past. If the website is yours, you can let it in once:`;
  // Vercel has a shorter way, so there the rule is only the second choice.
  const short = given.by === "Vercel", rule = $("#by-rule");
  $("#key-form").hidden = !short;
  $("#key").placeholder = given.key ? "One is saved. Paste another to replace it" : "";
  rule.open = !short;
  $("summary", rule).hidden = !short;
  const steps = {
    Vercel: ["Choose your team, and this website's project if Vercel asks. Press ⋯, then Configure.", "Press Add New and make a rule called Argus. Under If, pick the request header, with the name and value below.", "Under Then, pick Bypass. Save the rule, press Review Changes and publish them."],
    Cloudflare: ["Choose your account and this website's domain. You land on Security rules.", "Create a custom rule called Argus that matches a header with the name and value below.", "Choose Skip as the action, tick the protections that are on, and deploy it."],
  }[given.by] ?? ["Open the settings of the firewall or bot protection in front of the website.", "Add a rule that lets a request through when it has the header below.", "Save and publish it."];
  $("#pass-steps").replaceChildren(...steps.map((text) => make("li", text)));
  const there = { Vercel: "https://vercel.com/d?to=%2F%5Bteam%5D%2F%5Bproject%5D%2Ffirewall&title=Let+Argus+in", Cloudflare: "https://dash.cloudflare.com/?to=/:account/:zone/security/security-rules" }[given.by];
  if (there) {
    const link = Object.assign(make("a", `Open the right page in ${given.by}`, "button small go"), { href: there, target: "_blank", rel: "noopener noreferrer" });
    link.append(icon("out"));
    $("#pass-steps").firstChild.prepend(link);
  }
}
$("#key-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const field = $("#key"), trouble = $("#key-trouble"), button = $("button", event.target), mine = open;
  trouble.textContent = "";
  if (!field.value.trim()) { trouble.textContent = "Paste the secret from Vercel first."; field.focus(); return; }
  button.disabled = true;
  try {
    await ask("PUT", `sites/${shown.id}/key`, { key: field.value });
    field.value = "";
    shown.pass.key = true;
    button.disabled = false;
    await run(() => mine === open);
  } catch (error) { trouble.textContent = error.message; }
  button.disabled = false;
});
$("[data-forget-key]").addEventListener("click", () => ask("DELETE", `sites/${shown.id}/key`).then(() => { shown.pass.key = false; $("#step").textContent = "The secret is forgotten. Delete it in Vercel too if nothing else uses it."; }).catch(go));
all(".copy-it").forEach((button) => button.addEventListener("click", async () => {
  const text = button.previousElementSibling;
  try { await navigator.clipboard.writeText(text.textContent); button.textContent = "Copied"; } catch { getSelection().selectAllChildren(text); button.textContent = "Press Ctrl+C"; }
  setTimeout(() => { button.textContent = "Copy"; }, 2000);
}));

const tally = (items, of) => ({ passed: items.filter((i) => of(i) === "passed").length, failed: items.filter((i) => of(i) === "failed").length, unsure: items.filter((i) => !["passed", "failed"].includes(of(i))).length });
const isOwn = (test) => test.id.startsWith("o"); // Written by the owner, so the title says it all
const grouped = (items, by) => items.reduce((groups, item) => groups.set(by(item), [...(groups.get(by(item)) ?? []), item]), new Map());

/** One result, live or saved. It fills the map, the panel beside it and the report below as events arrive. */
function fresh(id, live) { // live is true while events still arrive
  const step = $("#step"), panel = $("#panel"), report = $("#report"), progress = $("#progress");
  const pages = new Map(), checks = [], notes = [];
  let tests = new Map(), plan = null, noplan = "", left = [], stopped = false, bare = false, over = !live, trying = false, screen = null, diary = null;
  map.clear();
  for (const box of [report, progress]) box.hidden = true;
  $("#result").hidden = false;
  panel.replaceChildren();

  // ---- What has been seen
  function page(path, from) {
    if (pages.has(path)) return pages.get(path);
    const mine = { path, node: map.page(path, from ?? null), pictures: {}, busy: live };
    map.state(mine.node, "Opening…", live);
    pages.set(path, mine);
    return mine;
  }
  /** A test may reach a page that the first look did not open. */
  function spot(path, from) {
    const node = map.at(path, from), known = pages.get(node.path);
    if (known) return known;
    const mine = { path: node.path, node, pictures: {}, busy: false, found: true };
    pages.set(node.path, mine);
    return mine;
  }
  function picture(mine, view, source, keep = true) {
    if (keep || !mine.pictures[view]) mine.pictures[view] = source;
    map.picture(mine.node, view, source);
    if (screen?.page === mine) all(`img[data-view="${view}"]`, panel).forEach((image) => { image.src = source; });
  }
  /** Tests paint over the pages they use. Afterwards each page shows its own picture again. */
  const repaint = () => { for (const mine of pages.values()) for (const [view, source] of Object.entries(mine.pictures)) map.picture(mine.node, view, source); };
  const verdictOf = (test) => test.verdict ?? "waiting";
  function pageState(mine) {
    const seen = checks.filter((c) => c.page === mine.path), box = document.createDocumentFragment();
    const used = [...tests.values()].filter((t) => t.pages.has(mine));
    if (used.length) box.append(`${plural(used.length, "test")} · ${plural(mine.presses ?? 0, "step")}`);
    else if (seen.length) { const { failed, unsure, passed } = tally(seen, (c) => c.verdict); box.append(failed ? `${plural(failed, "fault")}` : unsure ? `${unsure} not certain` : `${plural(passed, "check")} passed`); }
    else box.append(mine.found ? "Found by a test" : mine.busy ? "Opening…" : "No checks");
    map.state(mine.node, box, mine.busy);
    // The bug of each fault that was really found sits on the page it belongs to.
    const kinds = [...new Set(seen.filter((c) => c.verdict === "failed").map((c) => c.kind))].slice(0, 3);
    if (mine.node.bugs.children.length !== kinds.length) mine.node.bugs.replaceChildren(...kinds.map(bug));
    mine.node.button.classList.toggle("has-fault", seen.some((c) => c.verdict === "failed") || used.some((t) => t.verdict === "failed"));
  }

  // ---- The panel
  const head = (title, back) => {
    const box = make("div", "", "panel-head");
    if (back) { const button = press("", "dots", () => { map.trace(null); map.light(new Set()); map.choose(null); overview(); }); button.setAttribute("aria-label", "Back to all tests"); button.append(icon("back")); box.append(button); }
    box.append(make("h2", title));
    return box;
  };
  function swap(next, ...content) { screen = next; panel.replaceChildren(...content); panel.scrollTop = 0; }

  function overview() {
    if (!over && !trying) {
      diary = make("ol", "", "diary");
      swap({ kind: "diary" }, head("Looking around"), diary);
      notes.slice(-60).forEach(jot);
    } else if (tests.size) testList();
    else if (plan) choose();
    else {
      const box = make("div", "", "panel-body");
      box.append(make("p", noplan || "This result is from before Argus could use features. Test again to let it."), make("p", "Pick a page on the map to see its checks.", "soft"));
      swap({ kind: "none" }, head("Page checks only"), box);
    }
  }
  function jot({ note, page: path, view }) {
    const item = make("li", note);
    if (path) item.append(make("small", `${path}, ${view}`));
    diary.append(item);
    if (diary.children.length > 60) diary.firstChild.remove();
    panel.scrollTop = panel.scrollHeight;
  }

  function testRow(test) {
    const button = press("", "test", () => openTest(test)), words = make("span"), title = make("b", test.title), now = make("span", "", "now");
    words.append(title, now);
    button.append(words);
    test.row = { button, now };
    button.addEventListener("pointerenter", () => { if (screen?.kind === "tests") map.light(map.trace(test.id)); });
    button.addEventListener("pointerleave", () => { if (screen?.kind === "tests") { map.trace(null); map.light(new Set()); } });
    drawRow(test);
    return button;
  }
  function drawRow(test) {
    const { button, now } = test.row ?? {};
    if (!button) return;
    const verdict = verdictOf(test);
    button.className = `test ${verdict}${test.busy ? " busy" : ""}`;
    $("svg", button)?.remove();
    button.prepend(icon(verdict));
    now.textContent = test.busy ? test.now ?? "Starting…" : WORDS[verdict];
  }
  function testList() {
    const box = make("div", "", "panel-body");
    for (const [feature, mine] of grouped([...tests.values()], (t) => t.feature)) {
      const list = make("ul", "", "tests");
      list.append(...mine.map((test) => { const item = make("li"); item.append(testRow(test)); return item; }));
      box.append(make("h3", feature), list);
    }
    const top = head("Tests");
    if (plan && !trying) top.append(press("Change", "link", () => choose()));
    swap({ kind: "tests" }, top, box);
  }

  const figure = (view, source, alt) => { const box = make("figure", "", view === "phone" ? "phone" : "shot-large"), image = Object.assign(new Image(), { src: source, alt }); image.dataset.view = view; box.append(image); return box; };
  function openTest(test) {
    map.light(map.trace(test.id));
    const box = make("div", "", "panel-body"), verdict = verdictOf(test), status = make("p", "", `verdict ${verdict}`);
    status.append(icon(verdict), test.busy ? "Running now" : WORDS[verdict]);
    box.append(status);
    if (test.source) box.append(figure("test", test.source, `The page during this test: ${test.title}`));
    const facts = make("dl", "", "facts");
    const fact = (name, value) => { if (value) facts.append(make("dt", name), make("dd", value)); };
    fact("Should happen", isOwn(test) ? "" : test.expected);
    fact("What happened", test.saw);
    fact("Proof", test.sign);
    fact("Likely cause, a guess", test.cause);
    fact("What to check", test.fix);
    box.append(facts);
    const steps = make("ol", "", "steps");
    steps.append(...test.steps.map(({ say, then }) => { const item = make("li", say); item.append(make("small", then)); return item; }));
    if (test.steps.length) box.append(make("h3", "Steps"), steps);
    swap({ kind: "test", test, steps }, head(test.title, true), box);
  }
  function openPage(path) {
    const mine = pages.get(path);
    if (!mine) return;
    map.trace(null);
    map.light(new Set());
    map.choose(path);
    const box = make("div", "", "panel-body"), screens = make("div", "", "screens");
    for (const view of ["desktop", "phone"]) if (mine.pictures[view]) screens.append(figure(view, mine.pictures[view], `${path} on a ${view}`));
    if (screens.children.length) box.append(screens);
    const used = [...tests.values()].filter((t) => t.pages.has(mine));
    if (used.length) { const list = make("ul", "", "tests"); list.append(...used.map((test) => { const item = make("li"), button = press("", "test", () => openTest(test)); button.append(icon(verdictOf(test)), make("b", test.title)); item.append(button); return item; })); box.append(make("h3", "Tests on this page"), list); }
    const seen = checks.filter((c) => c.page === path).sort((a, b) => ["failed", "unsure", "passed"].indexOf(a.verdict) - ["failed", "unsure", "passed"].indexOf(b.verdict));
    if (seen.length) {
      const list = make("ul", "", "checks");
      list.append(...seen.map((c) => { const item = make("li"), words = make("span"); words.append(make("b", `${c.check}, ${c.view}`), make("small", `${c.why}.`)); item.append(icon(c.verdict), words); return item; }));
      box.append(make("h3", "How it looks and loads"), list);
    }
    swap({ kind: "page", page: mine }, head(path, true), box);
  }

  // ---- What should be tested
  function choose(signIn = false) {
    const box = document.createElement("form"), chosen = new Set(tests.size ? [...tests.keys()] : plan.tests.map((t) => t.id));
    box.className = "choose";
    box.noValidate = true;
    const field = (label, input, note) => { const wrap = make("label", "", "ask"); wrap.append(make("span", label), input); if (note) wrap.append(make("small", note)); return wrap; };
    for (const [feature, mine] of grouped(plan.tests, (t) => t.feature)) {
      const set = make("fieldset"), list = make("div");
      set.append(make("legend", feature), list);
      for (const test of mine) {
        const line = make("label", "", "pick"), tick = Object.assign(document.createElement("input"), { type: "checkbox", name: "test", value: test.id, checked: chosen.has(test.id) }), words = make("span", test.title);
        words.append(make("small", test.expected));
        line.append(tick, words);
        list.append(line);
      }
      box.append(set);
    }
    const own = Object.assign(document.createElement("textarea"), { name: "own", rows: 2, placeholder: "Reply to a recipe and see the reply appear" });
    own.value = shown.own ?? "";
    box.append(field("Anything else to try?", own, "One test on each line, in your own words."));
    const answers = plan.questions.map((question) => { const input = Object.assign(document.createElement("input"), { type: "text", maxLength: 200 }); box.append(field(question, input)); return [question, input]; });
    const who = make("fieldset"), email = Object.assign(document.createElement("input"), { type: "text", autocomplete: "off", spellcheck: false }), password = Object.assign(document.createElement("input"), { type: "password", autocomplete: "off" });
    const account = make("div", "", "account");
    account.hidden = true;
    who.append(make("legend", "How should Argus visit?"));
    for (const [value, label] of [["guest", "As a guest, without signing in"], ["account", "With a test account"]]) {
      const line = make("label", "", "pick"), dot = Object.assign(document.createElement("input"), { type: "radio", name: "who", value, checked: value === "guest" });
      dot.addEventListener("change", () => { account.hidden = value !== "account"; });
      line.append(dot, make("span", label));
      who.append(line);
    }
    account.append(field("Email or name", email), field("Password", password, "Use an account made only for testing. Argus needs it for this run and does not keep it."));
    who.append(account);
    if (signIn === true) { account.hidden = false; $("[value=account]", who).checked = true; }
    const consent = make("label", "", "pick"), agree = Object.assign(document.createElement("input"), { type: "checkbox" });
    consent.append(agree, make("span", "Argus may fill in forms and change things here, as a visitor would. It never pays, orders or invites anyone."));
    const foot = make("div", "", "choose-foot"), problem = make("p", "", "trouble"), start = Object.assign(make("button", "", "button small"), { type: "submit" });
    problem.setAttribute("role", "alert");
    foot.append(consent, problem, start);
    box.append(who, foot);
    const wanted = () => ({ tests: all("[name=test]:checked", box).map((t) => t.value), own: own.value.split("\n").map((l) => l.trim()).filter(Boolean) });
    const count = () => { const { tests: picked, own: mine } = wanted(), n = Math.min(12, picked.length + mine.length); start.textContent = n ? `Run ${plural(n, "test")}` : "Run tests"; };
    box.addEventListener("input", count);
    count();
    box.addEventListener("submit", (event) => {
      event.preventDefault();
      const body = { ...wanted(), changes: agree.checked, notes: answers.filter(([, input]) => input.value.trim()).map(([question, input]) => `${question} ${input.value.trim()}`).join(" ") };
      const signed = box.elements.who.value === "account";
      problem.textContent = !body.tests.length && !body.own.length ? "Choose at least one test." : signed && !(email.value && password.value) ? "Type the test account's name and password." : !body.changes ? "Tick the box first, so Argus may use the website." : "";
      if (problem.textContent) return;
      if (signed) body.account = { email: email.value, password: password.value };
      const mine = open;
      shown.own = body.own.join("\n");
      begin();
      listen(`runs/${self.id}/tests`, body, () => mine === open, self);
    });
    const top = head("What should Argus test?"), why = make("p", plan.purpose, "purpose");
    top.append(...(tests.size ? [press("Cancel", "link", overview)] : []));
    swap({ kind: "choose" }, top, why, box);
    if (signIn === true) { who.scrollIntoView({ block: "center" }); email.focus({ preventScroll: true }); }
  }
  function begin() {
    for (const test of tests.keys()) { map.forget(test); map.chip(test, null); }
    for (const mine of pages.values()) { mine.presses = 0; mine.node.dots.replaceChildren(); }
    tests = new Map();
    trying = live = true;
    over = false;
    report.hidden = true;
    step.textContent = "Opening a browser…";
    swap({ kind: "tests" }, head("Tests"));
  }

  // ---- The report
  function problems() {
    const groups = grouped(checks.filter((c) => c.verdict === "failed"), (c) => c.kind + (["fits", "shift"].includes(c.kind) ? c.page : c.why));
    const list = make("ul", "", "found"), looks = make("ul", "", "found");
    for (const test of [...tests.values()].filter((t) => t.verdict === "failed" || t.look)) {
      const item = make("li"), words = make("div"), facts = make("dl", "", "facts");
      for (const [name, value] of [["Should happen", isOwn(test) ? "" : test.expected], ["What happened", test.saw], ["Proof", test.sign], ["Likely cause, a guess", test.cause], ["What to check", test.fix]]) if (value) facts.append(make("dt", name), make("dd", value));
      words.append(make("h3", test.title), facts, press("See the steps", "link", () => { openTest(test); $(".desk").scrollIntoView({ behavior: "smooth", block: "center" }); }));
      item.append(icon(test.verdict), words);
      if (test.source) item.append(Object.assign(new Image(), { src: test.source, alt: "The page when the test ended" }));
      (test.look ? looks : list).append(item);
    }
    for (const same of groups.values()) {
      const item = make("li"), words = make("div"), where = make("p", `On ${[...new Set(same.map((c) => c.view))].join(" and ")}: `, "soft");
      [...new Set(same.map((c) => c.page))].forEach((path, i) => where.append(i ? ", " : "", press(path, "link", () => { openPage(path); $(".desk").scrollIntoView({ behavior: "smooth", block: "center" }); })));
      words.append(make("h3", FAULTS[same[0].kind]), make("p", `${same[0].why}.`), where);
      item.innerHTML = `<svg class="fault" viewBox="-70 -62 140 70" aria-hidden="true"><use href="art/bugs.svg#${same[0].kind === "search" ? "loads" : same[0].kind}" x="-70" y="-62" width="140" height="70"/></svg>`;
      item.append(words);
      list.append(item);
    }
    return [list, looks];
  }
  function write() {
    const [found, hunches] = problems(), ran = [...tests.values()], { passed, failed, unsure } = tally(ran, (t) => t.verdict), looks = tally(checks, (c) => c.verdict);
    const section = (title, ...content) => { const box = make("section"); box.append(make("h2", title), ...content); return box; };
    const parts = [];
    if (plan?.purpose && tests.size) parts.push(section("What Argus understood", make("p", plan.purpose, "purpose")));
    parts.push(found.children.length ? section(plural(found.children.length, "problem"), make("p", "Argus saw each one twice, and there is proof of it on the page.", "soft"), found)
      : section("No problems found", make("p", bare && !tests.size ? "A page stayed almost empty, so there was little to check. It may need a sign-in or more time than Argus gives it." : tests.size ? "That covers what was tested, not the whole website." : "That covers how the pages look and load. Its features are not tested yet.", "soft")));
    if (hunches.children.length) parts.push(section("Worth a look", make("p", "Argus thinks something is off here but could not prove it. It may have misunderstood how your website should work.", "soft"), hunches));
    const shut = ran.filter((t) => t.verdict === "blocked" && /account|sign/i.test(t.saw)).length;
    if (shut) parts.push(section(`${plural(shut, "test")} stopped at a sign-in`, make("p", "Make an account on your website just for testing, and give it to Argus to try these too.", "soft"), press("Use a test account", "button small plain", () => { choose(true); $(".desk").scrollIntoView({ behavior: "smooth", block: "center" }); })));
    if (ran.length) parts.push(section("All tests", table(["Test", "What happened", "Impact", "Result"], ran.map((test) => {
      const result = make("span", "", `verdict ${test.verdict}`), words = make("span");
      result.append(icon(test.verdict), WORDS[test.verdict]);
      words.append(press(test.title, "link", () => { openTest(test); $(".desk").scrollIntoView({ behavior: "smooth", block: "center" }); }), make("small", test.feature));
      return [words, test.saw ?? "", test.impact ?? "", result];
    }), "all-tests")));
    const pagesPart = section("Page checks", make("p", `${plural(checks.length, "check")} on ${plural(new Set(checks.map((c) => c.page)).size, "page")}, each on a desktop and a phone screen: ${looks.passed} passed, ${looks.failed} failed, ${looks.unsure} not certain.${stopped ? " Argus ran out of time, so some pages were left out." : ""}`));
    if (left.length) { const more = make("details"), list = make("ul", "", "left"); list.append(...left.map((path) => make("li", path))); more.append(make("summary", `${left.length === 50 ? "50 or more pages" : plural(left.length, "page")} not opened in this test`), list); pagesPart.append(more); }
    if (checks.length) parts.push(pagesPart);
    report.replaceChildren(...parts);
    report.hidden = false;
    return { passed, failed, unsure, faults: looks.failed, problems: found.children.length };
  }

  // ---- What happens
  function hearTest(event) {
    const test = tests.get(event.test);
    if (!test) return;
    const mine = spot(event.page, test.at?.path);
    if (test.at !== mine) { if (test.at) map.hop(test.id, test.at.node, mine.node); test.at = mine; test.pages.add(mine); if (!over) map.chip(test.id, mine.node, test.title); pageState(mine); }
    if (event.frame || event.picture) {
      const source = event.frame ? `data:image/jpeg;base64,${event.frame}` : `data:image/webp;base64,${event.picture}`;
      test.source = source;
      picture(mine, "desktop", source, false);
      if (screen?.test === test) { const image = $("img[data-view=test]", panel); if (image) image.src = source; else openTest(test); }
    }
    if (event.doing) { test.now = event.doing; step.textContent = `${event.doing}…`; drawRow(test); }
    if (event.did) {
      test.steps.push({ say: event.did, then: event.then });
      mine.presses = (mine.presses ?? 0) + 1;
      map.dot(mine.node, event.x, event.y);
      pageState(mine);
      if (event.to && event.to !== event.page) hearTest({ test: event.test, page: event.to });
      if (screen?.test === test) { const item = make("li", event.did); item.append(make("small", event.then)); if (screen.steps.isConnected) { screen.steps.append(item); } else openTest(test); }
    }
  }
  function bar() {
    const ended = [...tests.values()].filter((t) => t.verdict).length;
    progress.hidden = over || !tests.size;
    progress.firstElementChild.style.scale = `${tests.size ? ended / tests.size : 0} 1`;
  }
  const self = {
    id, openPage,
    hear(event) {
      if (event.step) step.textContent = `${event.step}…`;
      if (event.pages) event.pages.forEach((path, i) => page(path, i ? event.pages[0] : null));
      if (event.open) page(event.open, event.from);
      if (event.tests) { for (const test of event.tests) tests.set(test.id, { ...test, steps: [], pages: new Set() }); if (!trying) trying = true; if (live) testList(); bar(); }
      if (event.test) return hearTest(event);
      if (event.frame && pages.get(event.page)?.busy) picture(pages.get(event.page), event.view, `data:image/jpeg;base64,${event.frame}`);
      if (event.picture) picture(page(event.page), event.view, `data:image/webp;base64,${event.picture}`);
      if (event.note) { notes.push(event); if (screen?.kind === "diary") jot(event); const mine = pages.get(event.page); if (mine?.busy) map.state(mine.node, event.note, true); }
      if (event.looked) { const mine = page(event.looked); mine.busy = false; pageState(mine); }
      if (event.result) checks.push({ ...event.result, verdict: event.result.ok ? "passed" : event.result.ok === false ? "failed" : "unsure" });
      if (event.done) { left = event.done.left ?? []; stopped = event.done.stopped; bare = event.done.bare; for (const c of checks) page(c.page); for (const mine of pages.values()) { mine.busy = false; pageState(mine); } }
      if (event.plan) plan = event.plan;
      if (event.noplan) noplan = event.noplan;
      if (event.trying) {
        const test = tests.get(event.trying);
        Object.assign(test, { busy: true, steps: [], at: null, now: event.again ? "Trying once more, to be sure" : "Starting…" });
        map.forget(test.id);
        drawRow(test);
        if (screen?.test === test) openTest(test);
      }
      if (event.verdict) {
        const test = tests.get(event.verdict.id);
        Object.assign(test, event.verdict, { busy: false });
        map.chip(test.id, null);
        map.settle(test.id, test.verdict);
        test.pages.forEach(pageState);
        drawRow(test);
        if (screen?.test === test) openTest(test);
        bar();
      }
    },
    end() {
      over = true;
      live = trying = false;
      repaint();
      for (const mine of pages.values()) { mine.busy = false; pageState(mine); }
      for (const test of tests.values()) { test.verdict ??= "skipped"; test.busy = false; map.chip(test.id, null); }
      bar();
      const { passed, failed, problems: n } = write(), hunches = [...tests.values()].filter((t) => t.look).length;
      step.textContent = tests.size ? `${passed} of ${plural(tests.size, "test")} passed, ${failed} failed${hunches ? `, ${hunches} worth a look` : ""}.${n > failed ? ` ${plural(n - failed, "fault")} in how the pages look.` : ""}`
        : plan ? "Argus has looked around. Choose what it should test." : `Argus looked at ${plural(pages.size, "page")} and found ${n ? plural(n, "problem") : "no problems"}.`;
      if (!screen || ["diary", "tests", "choose", "none"].includes(screen.kind)) overview();
    },
    /** Something stopped the work. What was seen so far stays, and false means that there was nothing new. */
    broke() {
      step.textContent = "";
      if (trying ? ![...tests.values()].some((t) => t.verdict) : !checks.length) { $("#result").hidden = true; return false; }
      self.end();
      return true;
    },
  };
  overview();
  return self;
}

const failed = new URLSearchParams(location.search).get("sign-in") === "failed";
if (failed) history.replaceState(null, "", "/app");
show().catch(go).finally(() => { if (failed && !$("#door").hidden) $("#door-trouble").textContent = "GitHub sign-in didn't finish. Try again."; });
