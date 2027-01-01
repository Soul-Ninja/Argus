const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
// Everything about a tested website is set as text, never as HTML.
const make = (tag, text, className) => Object.assign(document.createElement(tag), { textContent: text ?? "", className: className ?? "" });
const plural = (n, one) => `${n} ${n === 1 ? one : `${one}s`}`;
const nameOf = (address) => { const url = new URL(address); return url.hostname + (url.pathname === "/" ? "" : url.pathname) + url.search; };
const LOST = "Argus can't be reached right now. Try again in a minute.";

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
  const screen = ["home", "new", "site"].includes(view) ? view : "home";
  all(".view").forEach((v) => { v.hidden = v.id !== screen; });
  all(".side nav a").forEach((a) => (a.hash === `#${screen}` && a.pathname === location.pathname ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current")));
  const current = () => mine === open;
  if (screen === "site") return site(id, current);
  const me = await (await ask("GET", "me")).json();
  if (!current()) return;
  $("#login").textContent = me.login;
  $("#door").hidden = true;
  $("#inside").hidden = false;
  if (screen === "home") home(me);
  else $("#address").focus();
}
const go = (error) => { if (!$("#inside").hidden) { $("#site-trouble").textContent = $("#trouble").textContent = error.message; } else if ($("#door").hidden) knock(error.message); };
addEventListener("hashchange", () => { scrollTo(0, 0); show().catch(go); });

function marks({ passed, failed, unsure }) {
  const box = make("span", "", "marks");
  for (const [n, kind, word] of [[passed, "ok", "passed"], [failed, "bad", "failed"], [unsure, "unsure", "not certain"]]) if (n) box.append(make("span", `${n} ${word}`, kind));
  return box;
}
function ago(at) {
  const minutes = Math.round((Date.now() - at) / 60000);
  const [n, unit] = minutes < 60 ? [minutes, "minute"] : minutes < 1440 ? [Math.round(minutes / 60), "hour"] : [Math.round(minutes / 1440), "day"];
  return n ? new Intl.RelativeTimeFormat("en").format(-n, unit) : "just now";
}

function home({ left, sites }) {
  $("#left").textContent = left ? `${plural(left, "test")} left today` : "No tests left today. They come back at midnight UTC";
  const list = make("div", "", "sites");
  for (const each of sites) {
    const row = make("a");
    row.href = `#site/${each.id}`;
    row.append(make("b", nameOf(each.address)), each.at ? marks(each) : make("span", "Not tested yet", "soft"), make("span", each.at ? ago(each.at) : "", "when"));
    list.append(row);
  }
  $("#sites").replaceChildren(sites.length ? list : make("p", "None yet. Test one and its results will be kept here.", "none"));
}

/** Asks once more before something is gone for good. */
function sure(button, question, yes) {
  const row = button.parentElement;
  button.addEventListener("click", () => {
    const go = make("button", "Yes, delete it", "button small"), stop = make("button", "Keep it", "button small plain"), problem = make("span", "", "trouble");
    go.type = stop.type = "button";
    const back = () => { row.replaceChildren(button); button.focus(); };
    stop.addEventListener("click", back);
    go.addEventListener("click", async () => { try { await yes(); back(); } catch (error) { problem.textContent = error.message; } });
    row.replaceChildren(make("span", question), go, stop, problem);
    stop.focus();
  });
}
sure($("#forget"), "This deletes your account, websites and results for good.", async () => { await ask("DELETE", "me"); knock("Your account is deleted."); });
sure($("#remove"), "This deletes the website and its results from your workspace.", async () => { await ask("DELETE", `sites/${shown.id}`); location.hash = "home"; });
$("#leave").addEventListener("click", () => ask("DELETE", "session").then(() => knock(), (error) => go(error)));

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
let shown = {};
const again = $("#again"), blank = $("#views").innerHTML;
async function site(id, current) {
  $("#site-trouble").textContent = "";
  $("#result").hidden = true;
  const found = await (await ask("GET", `sites/${id}`)).json();
  if (!current()) return;
  $("#door").hidden = true;
  $("#inside").hidden = false;
  if (!$("#login").textContent) ask("GET", "me").then((a) => a.json()).then((me) => { $("#login").textContent = me.login; }, () => {});
  shown = found;
  $("#site-name").textContent = nameOf(found.address);
  $("#site-name").focus({ preventScroll: true });
  past(found.runs, found.runs[0]?.id);
  showPass(found.pass);
  if (startNow === id) { startNow = ""; return run(current); }
  if (found.runs.length) await replay(found.runs[0].id, current);
}
function past(runs, chosen) {
  $("#history").hidden = !runs.length;
  $("#past").replaceChildren(...runs.map((r) => {
    const button = make("button", "");
    button.type = "button";
    button.setAttribute("aria-pressed", String(r.id === chosen));
    button.append(make("span", new Date(r.at).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" })), marks(r));
    button.addEventListener("click", () => {
      all("#past button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
      const mine = open;
      replay(r.id, () => mine === open).catch(go);
    });
    return button;
  }));
}
async function replay(id, current) {
  const text = await (await ask("GET", `runs/${id}`)).text();
  if (!current()) return;
  const result = fresh();
  for (const line of text.split("\n")) if (line) result.hear(JSON.parse(line));
  result.draw();
}
async function run(current) {
  again.disabled = true;
  $("#site-trouble").textContent = "";
  $("#pass").hidden = true;
  const { id } = shown;
  try {
    const answer = await ask("POST", `sites/${id}/runs`);
    const result = fresh(), reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
    $("#step").textContent = "Opening its eyes…";
    let text = "", saved = false;
    for (;;) {
      const { value, done } = await reader.read().catch(() => { throw new Error("The connection was lost. The test carries on, so look again in a minute."); });
      if (done) break;
      const lines = (text += value).split("\n");
      text = lines.pop();
      for (const line of lines) {
        const event = JSON.parse(line);
        saved ||= !!event.saved;
        if (event.pass && current()) showPass(event.pass);
        if (event.problem) throw new Error(event.problem);
        if (current()) result.hear(event);
      }
      if (current()) result.draw();
    }
    if (!saved) throw new Error("The test stopped early. Try again in a minute.");
    if (current()) { const { runs } = await (await ask("GET", `sites/${id}`)).json(); if (current()) past(runs, runs[0]?.id); }
  } catch (error) {
    if (current()) { $("#site-trouble").textContent = error.message; if (!$("#eyes-row .ok, #eyes-row .bad")) $("#result").hidden = true; }
  }
  again.disabled = false;
}
again.addEventListener("click", () => { const mine = open; run(() => mine === open); });

/** How the owner lets Argus through their own firewall. */
function showPass(given) {
  $("#pass").hidden = !given;
  if (!given) return;
  $("#pass-value").textContent = given.pass;
  $("#pass-why").textContent = `${given.by || "Something"} in front of this website turns robots away, and Argus is one. It doesn't sneak past. If the website is yours, you can let it in once:`;
  const steps = {
    Vercel: ["In Vercel, open the website's project and choose Firewall. Press ⋯, then Configure.", "Press Add New and make a rule called Argus. Under If, pick the request header, with the name and value below.", "Under Then, pick Bypass. Save the rule, press Review Changes and publish them."],
    Cloudflare: ["In Cloudflare, open the website's domain and choose Security, then Security rules.", "Create a custom rule called Argus that matches a header with the name and value below.", "Choose Skip as the action, tick the protections that are on, and deploy it."],
  }[given.by] ?? ["Open the settings of the firewall or bot protection in front of the website.", "Add a rule that lets a request through when it has the header below.", "Save and publish it."];
  $("#pass-steps").replaceChildren(...steps.map((text) => make("li", text)));
}
all(".copy-it").forEach((button) => button.addEventListener("click", async () => {
  const text = button.previousElementSibling;
  try { await navigator.clipboard.writeText(text.textContent); button.textContent = "Copied"; } catch { getSelection().selectAllChildren(text); button.textContent = "Press Ctrl+C"; }
  setTimeout(() => { button.textContent = "Copy"; }, 2000);
}));

const FAULTS = {
  loads: "A page doesn't open", fits: "Too wide for the screen", covered: "A control is covered", keyboard: "The keyboard can't reach everything",
  focus: "You can't see where the keyboard is", names: "Something has no name for screen readers", images: "Pictures are missing",
  clipped: "Text is cut off", shift: "The page jumps while loading", speed: "The server is slow",
  interaction: "A menu freezes the page", search: "The search leads to an error",
};

/** An empty result that fills as events arrive, live or from a saved test. */
function fresh() {
  const step = $("#step"), row = $("#eyes-row"), found = $("#found"), rest = $("#rest");
  const results = [], pictures = [];
  let planned = 0;
  $("#views").innerHTML = blank;
  row.replaceChildren();
  found.replaceChildren();
  rest.hidden = true;
  step.textContent = "";
  const notes = $("#notes"), diary = $("#diary");
  notes.replaceChildren();
  diary.hidden = true;
  diary.open = true;
  $("#result").hidden = false;

  function picture({ picture: data, view, page }) {
    const image = new Image();
    image.alt = `${page} on a ${view}, as Argus saw it`;
    image.src = `data:image/webp;base64,${data}`;
    $(view === "phone" ? "#views .phone" : "#views .window").firstElementChild.replaceWith(image);
  }
  /** The newest frame of the live view. The same picture is reused, so nothing flickers. */
  function film({ frame, view, page }) {
    const box = $(view === "phone" ? "#views .phone" : "#views .window");
    let image = $("img.live-view", box);
    if (!image) {
      image = Object.assign(new Image(), { className: "live-view", alt: `Argus looking around on a ${view}` });
      box.firstElementChild.replaceWith(image);
      box.classList.add("on-air");
    }
    image.src = `data:image/jpeg;base64,${frame}`;
    if (view === "desktop") $("figcaption", box).textContent = `Live: ${page}`;
  }
  function write({ note, view, page }) {
    diary.hidden = false;
    const item = make("li", note);
    if (view) item.append(make("small", ` ${page}, ${view}`));
    notes.append(item);
    notes.scrollTop = notes.scrollHeight;
  }
  function draw() {
    const of = (ok) => results.filter((r) => r.ok === ok).length;
    // Eyes that are already open stay as they are, so only new ones move.
    for (let i = 0; i < Math.max(planned, results.length); i++) {
      const r = results[i], kind = !r ? "shut" : r.ok ? "ok" : r.ok === false ? "bad" : "unsure";
      if (row.children[i]?.className === kind) continue;
      const eye = make("span", "", kind);
      if (r) eye.title = `${r.check}, ${r.page} on ${r.view}`;
      if (row.children[i]) row.children[i].replaceWith(eye); else row.append(eye);
    }
    while (row.children.length > Math.max(planned, results.length)) row.lastChild.remove();
    row.setAttribute("aria-label", `${plural(results.length, "check")} finished. ${of(true)} passed, ${of(false)} failed, ${of(null)} not certain.`);
  }
  function list() {
    // The same fault on several screens is one problem.
    const groups = new Map();
    for (const r of results.filter((r) => r.ok === false)) {
      const key = r.kind + (["fits", "shift"].includes(r.kind) ? r.page : r.why);
      groups.set(key, [...(groups.get(key) ?? []), r]);
    }
    found.replaceChildren(...[...groups.values()].map((same) => {
      const item = make("li"), words = make("div");
      const pages = [...new Set(same.map((r) => r.page))], views = [...new Set(same.map((r) => r.view))];
      words.append(make("h3", FAULTS[same[0].kind]), make("p", `${same[0].why}.`), make("p", `On ${pages.join(", ")}, ${views.join(" and ")}`, "where"));
      item.innerHTML = `<svg viewBox="-70 -62 140 70" aria-hidden="true"><use href="art/bugs.svg#${same[0].kind === "search" ? "loads" : same[0].kind}" x="-70" y="-62" width="140" height="70"/></svg>`;
      item.append(words);
      return item;
    }));
    return groups.size;
  }
  function finish({ unsure, stopped, bare }) {
    planned = results.length;
    diary.open = false;
    all("#views .on-air").forEach((box) => box.classList.remove("on-air"));
    $("#views figcaption").textContent = "Desktop";
    pictures.forEach(picture);
    const problems = list(), pages = new Set(results.map((r) => r.page)).size;
    step.textContent = `Argus looked at ${plural(pages, "page")} and found ${problems ? plural(problems, "problem") : "no problems"}. ${problems ? "It saw each one twice before telling you." : "That covers what it looked at, not the whole website."}${stopped ? " It ran out of time, so some things were left out." : ""}`;
    if (!problems) found.replaceChildren(make("li", bare ? "A page stayed almost empty, so there was little to check. It may need a sign-in or more time than Argus gives it." : "All clear on these pages.", bare ? "calm bare" : "calm"));
    const quiet = results.filter((r) => r.ok !== false).sort((a, b) => (a.ok === null ? 0 : 1) - (b.ok === null ? 0 : 1));
    $("summary", rest).textContent = `${plural(quiet.length - unsure, "check")} passed${unsure ? `, ${unsure} not certain` : ""}`;
    $("ul", rest).replaceChildren(...quiet.map((r) => {
      const item = make("li", "", r.ok ? "" : "unsure");
      item.append(make("b", r.ok ? "Passed" : "Not certain"), ` ${r.check}, ${r.page} on ${r.view}. ${r.why}.`);
      return item;
    }));
    rest.hidden = !quiet.length;
  }
  return {
    draw,
    hear(event) {
      if (event.step) step.textContent = `${event.step}…`;
      if (event.pages) planned = event.pages.length * 16 + 2;
      if (event.picture) pictures.push(event);
      if (event.frame) film(event);
      if (event.note) write(event);
      if (event.result) { results.push(event.result); list(); }
      if (event.done) finish(event.done);
    },
  };
}

const failed = new URLSearchParams(location.search).get("sign-in") === "failed";
if (failed) history.replaceState(null, "", "/app");
show().catch(go).finally(() => { if (failed && !$("#door").hidden) $("#door-trouble").textContent = "GitHub sign-in didn't finish. Try again."; });
