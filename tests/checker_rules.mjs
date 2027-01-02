// Run by test_checker.py. What the public checker may visit, without a browser.
import assert from "node:assert/strict";
import { Refused, choose, isPublic, readAddress, robots, sameSite } from "../services/checker/rules.js";

assert.equal(readAddress(" Example.org/a#top ").href, "https://example.org/a");
assert.equal(readAddress("http://shop.example.org").href, "http://shop.example.org/");
for (const bad of ["", " ", "a b", "localhost", "http://127.0.0.1", "http://2130706433", "http://0x7f.1", "http://[::1]/", "http://10.0.0.1",
  "http://printer.local", "http://metadata.google.internal", "https://user:secret@example.org", "https://example.org:8443", "ftp://example.org",
  "file:///etc/passwd", "javascript:alert(1)", "data:text/html,x", "http://localhost.", "x".repeat(501), null, {}]) {
  assert.throws(() => readAddress(bad), Refused, String(bad));
}
for (const ip of ["8.8.8.8", "93.184.215.14", "172.15.0.1", "2606:4700::1111"]) assert.ok(isPublic(ip), ip);
for (const ip of ["0.0.0.0", "10.1.2.3", "100.64.0.1", "127.0.0.1", "169.254.169.254", "172.16.0.1", "172.31.255.1", "192.168.1.1", "198.18.0.1",
  "224.0.0.1", "255.255.255.255", "::1", "::", "fc00::1", "fe80::1", "::ffff:10.0.0.1", "64:ff9b::a00:1", "2002:a00:1::", "2001::1", "2001:db8::1"]) assert.ok(!isPublic(ip), ip);
assert.ok(sameSite(new URL("https://www.example.org"), new URL("https://example.org/x")));
assert.ok(!sameSite(new URL("https://example.org.evil.net"), new URL("https://example.org")));

const rules = robots("User-agent: *\nDisallow: /private\nAllow: /private/open\nDisallow: /*.cgi$\n\nUser-agent: other\nDisallow: /");
assert.ok(rules("/") && rules("/private/open/a") && rules("/a.cgi?x"));
assert.ok(!rules("/private/a") && !rules("/x/a.cgi"));
assert.ok(!robots("User-agent: Argus\nUser-agent: b\nDisallow: /\nUser-agent: *\nAllow: /")("/"));
assert.ok(robots("User-agent: *\nDisallow:")("/") && robots("<html>not the file</html>")("/"));
const slow = performance.now();
robots(`User-agent: *\nDisallow: /${"*a".repeat(5000)}b`)(`/${"a".repeat(20000)}`);
assert.ok(performance.now() - slow < 500, "A hostile pattern must not use up the time");

const home = new URL("https://example.org/");
const links = ["https://example.org/#top", "https://example.org/a", "https://example.org/a/", "https://example.org/index.html", "https://example.org/logout", "https://other.org/b",
  "https://example.org/file.pdf", "mailto:a@example.org", "https://example.org/private/c", "https://example.org/b?x=1#y", "https://example.org/c"];
assert.deepEqual(choose(links, home, rules, [home]).map(String), ["https://example.org/a", "https://example.org/b?x=1", "https://example.org/c"]);
const shelves = ["/shoes/1", "/shoes/2", "/hats/1", "/about"].map((path) => `https://example.org${path}`);
assert.deepEqual(choose(shelves, home, () => true, [home]).map((url) => url.pathname), ["/shoes/1", "/hats/1", "/about", "/shoes/2"]);
assert.deepEqual(choose(shelves, home, () => true, [home, new URL(shelves[0])]).map((url) => url.pathname), ["/hats/1", "/about", "/shoes/2"]);

// What a model proposes is only done when these rules allow it.
const { allow, doubt, ask, NoMind, readChoice } = await import("../services/checker/agent.js");
const control = (name, more) => ({ role: "button", name, to: null, state: "", off: false, types: null, mine: false, ...more });
const page = { path: "/", controls: [control("Like"), control("Delete post"), control("Delete post", { mine: true }), control("Pay now"), control("Log out"), control("Name", { types: "text" }),
  control("Password", { types: "password" }), control("Elsewhere", { to: "other.org" }), control("Send", { off: true }), control("Delete my account", { mine: true })] };
const account = { email: "a@b.c", password: "secret" };
const may = (action, target, value = "", who = null, last) => allow({ action, target, value }, page, home, rules, who, last);
assert.equal(may("click", 0).kind, "click");
assert.equal(may("click", 2).kind, "click");
for (const no of [1, 3, 4, 7, 8, 9, 99, -1]) assert.ok(may("click", no).no, String(no));
assert.ok(may("fill", 0, "x").no && may("fill", 5, "someone@real.org").no && may("fill", 5, "{{email}}").no && may("fill", 5, "{{password}}", account).no);
assert.equal(may("fill", 5, "argus@example.com").value, "argus@example.com");
assert.equal(may("fill", 6, "{{password}}", account).value, "secret");
assert.ok(!may("fill", 6, "{{password}}", account).say.includes("secret"));
assert.ok(may("open", -1, "https://other.org/").no && may("open", -1, "javascript:alert(1)").no && may("open", -1, "/private/a").no && may("open", -1, "/a").kind === "open");
assert.ok(may("press", -1, "Enter").no && may("press", -1, "F5").no && may("press", -1, "Enter", null, { kind: "fill" }).kind === "press" && may("shell", -1, "rm").no);
const tried = [{ kind: "click" }];
assert.ok(doubt({ verdict: "passed", evidence: "1 like" }, [], ["1 like"]) && doubt({ verdict: "passed", evidence: "2 likes" }, tried, ["1 like"]) && doubt({ verdict: "passed", evidence: "" }, tried, ["1 like"]));
assert.equal(doubt({ verdict: "passed", evidence: "“1 Like”" }, tried, ["now 1 like here"]), null);
await assert.rejects(ask(undefined, "", "", { required: [] }), NoMind);
await assert.rejects(ask({ run: async () => { throw new Error("3036: you have used up your daily free allocation of 10,000 neurons"); } }, "", "", { required: [] }), /up to a day/);
for (const bad of ["x", "{}", JSON.stringify({ tests: ["t1"] }), JSON.stringify({ changes: true, tests: ["t9"] })]) assert.throws(() => readChoice(bad, { start: "/", tests: [{ id: "t1" }] }), Refused);

// The day's share of AI, counted with the same statements in a real database.
const { DatabaseSync } = await import("node:sqlite");
const { ration } = await import("../services/checker/agent.js");
const db = new DatabaseSync(":memory:");
db.exec("create table thought (day text primary key, neurons real not null)");
const sql = (query, ...values) => db.prepare(query).all(...values), spent = () => sql("select day, neurons from thought");
let day = "2027-01-02", calls = 0, reply = { response: "{}", usage: { prompt_tokens: 100_000, completion_tokens: 10_000 } };
const gemma = "@cf/google/gemma-4-26b-a4b-it", input = { messages: [{ role: "user", content: "x".repeat(400) }] };
const model = { run: async () => { calls++; return reply; } }, rationed = ration(model, sql, () => day);
await rationed.run(gemma, input);
assert.equal(Math.round(spent()[0].neurons), 1182); // 909.1 for reading and 272.73 for writing
reply = { response: "y".repeat(4000) }; // Without a count it is estimated, and never free
await rationed.run(gemma, input);
assert.ok(spent()[0].neurons > 1182 + 27);
// An answer that makes no sense counts too
reply = { response: "not json", usage: { prompt_tokens: 1000, completion_tokens: 0 } };
const before = spent()[0].neurons;
await assert.rejects(ask(rationed, "", "", { required: [] }), NoMind);
assert.ok(spent()[0].neurons > before);
sql("update thought set neurons = 4999");
await rationed.run(gemma, input);
assert.ok(spent()[0].neurons > 5000);
calls = 0;
await assert.rejects(ask(rationed, "", "", { required: [] }), /free AI is used up/);
assert.equal(calls, 0); // At the limit no model is asked, not even the next one
day = "2027-01-03";
await rationed.run(gemma, input);
assert.ok(calls === 1 && spent().length === 1 && spent()[0].day === day && spent()[0].neurons < 50);
// An answer that comes after Argus stopped waiting still counts
const slowly = ration({ run: () => new Promise((done) => setTimeout(() => done({ response: "{}", usage: { prompt_tokens: 1e5, completion_tokens: 0 } }), 60)) }, sql, () => day);
await assert.rejects(ask(slowly, "", "", { required: [] }, { ms: 10, models: [gemma] }), NoMind);
await new Promise((done) => setTimeout(done, 100));
assert.ok(spent()[0].neurons > 900);
assert.equal(ration(undefined, sql, () => day), undefined);

// What is left, also when Cloudflare refuses before the count says so
sql("update thought set neurons = 1250");
assert.equal(rationed.left(), 0.75);
const shut = ration({ run: async () => { throw new Error("4006: you have used up your daily free allocation of 10,000 neurons"); } }, sql, () => day);
assert.equal(shut.left(), 0.75);
await assert.rejects(ask(shut, "", "", { required: [] }), /up to a day/);
assert.equal(shut.left(), 0);
