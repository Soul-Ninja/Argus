// Runs the workspace against the Chromium of the tests, with stand-ins for the internet and GitHub. It also serves apps/site.
import worker, { Eyes as Real } from "../services/checker/worker.js";

const outside = globalThis.fetch;

// Stands in for the models. It knows a few tests by name and fails when a secret reaches it.
const TESTS = ["Like it", "Reply to it", "Clear out", "Buy it", "Make things up", "Doubt it", "Keep a note"];
const mind = {
  async run(model, { messages: [{ content: system }, { content: asked }] }) {
    if (/ada@club|open-sesame/.test(asked)) throw new Error("A secret reached the model");
    const says = (value) => ({ response: JSON.stringify(value) });
    if (system.startsWith("You plan")) return says({ purpose: "A club for lamps.", features: [], questions: ["Is it finished?"], tests: TESTS.map((title) => ({ feature: "Lamps", title, start: "/", goal: title, expected: title, impact: "High" })) });
    if (system.startsWith("You review")) return says({ result: asked.includes("it passed") ? "works" : "broken", saw: "As the record says.", cause: "A guess", fix: "Look there" });
    const at = (name) => Number(asked.match(new RegExp(`^(\\d+) \\w+ "${name}`, "m"))?.[1] ?? -1), step = (action, name, value = "") => ({ changed: "", expected_result: "not yet", evidence: "", next: "", action, target: at(name), value, saw: "" });
    const end = (expected_result, evidence) => ({ ...step("finish", ""), expected_result, evidence, saw: "So it went" });
    const title = asked.match(/^TEST (.*)$/m)[1], taken = Number(asked.match(/STEPS SO FAR \((\d+)/)[1]);
    const script = {
      "Like it": [step("click", "Like"), end("there", "1 like")],
      "Reply to it": [step("click", "Reply"), end("contradicted", "nothing on the page changed")],
      "Clear out": Array(9).fill(step("click", "Delete everything")),
      "Buy it": Array(9).fill(step("click", "Buy now")),
      "Make things up": [step("click", "Like"), ...Array(9).fill(end("there", "words that are nowhere"))],
      "Doubt it": [step("click", "Like"), end("contradicted", "1 like")],
      "Keep a note": [step("fill", "Note", "Argus test note"), step("press", "", "Enter"), step("reload", ""), end("there", "Argus test note"), step("click", "Delete Argus test note")],
      "Sign in with the test account": [step("fill", "Email", "{{email}}"), step("fill", "Password", "{{password}}"), step("click", "Sign in"), end("there", "Hello {{email}}")],
    }[title] ?? [end("impossible", "Club")];
    return says(script[Math.min(taken, script.length - 1)]);
  },
};

export class Eyes extends Real {
  constructor(ctx, env) {
    const sites = JSON.parse(env.SITES);
    globalThis.fetch = (input, init) => {
      const url = new URL(input);
      if (url.hostname === "cloudflare-dns.com") {
        const name = url.searchParams.get("name");
        const data = name in sites ? "93.184.215.14" : name === "inside.argus-check.com" ? "10.0.0.7" : null;
        return Promise.resolve(Response.json({ Answer: data && url.searchParams.get("type") === "A" ? [{ type: 1, data }] : [] }));
      }
      if (url.href === "https://github.com/login/oauth/access_token") {
        const { code, client_secret: secret } = JSON.parse(init.body);
        return Promise.resolve(Response.json(secret === "shh" && code.startsWith("person-") ? { access_token: code } : { error: "bad_verification_code" }));
      }
      if (url.href === "https://api.github.com/user") {
        const id = Number(init.headers.Authorization.split("person-")[1]);
        return Promise.resolve(Response.json(id ? { id, login: `person${id}` } : { message: "Bad credentials" }));
      }
      if (env.LIVE !== "1" && url.hostname in sites) return outside(`http://${sites[url.hostname]}${url.pathname}`, init);
      return outside(input, init);
    };
    super(ctx, { ...env, AI: mind, BROWSER: {
      async fetch(address, { method } = {}) {
        if (address.endsWith("/v1/limits")) {
          const low = env.LIVE !== "1" && (await outside(`http://${sites["good.argus-check.com"]}/low`)).ok;
          return Response.json({ usedBrowserTimeSeconds: low ? 560 : 150 });
        }
        if (method === "POST") {
          // Cloudflare says the same for every limit, apart from how long to wait.
          const full = env.LIVE !== "1" && (await outside(`http://${sites["good.argus-check.com"]}/full`)).ok;
          return full ? new Response("Rate limit exceeded", { status: 429, headers: { "Retry-After": "16363" } }) : Response.json({ sessionId: "one" });
        }
        const { webSocketDebuggerUrl } = await (await outside(`${env.CHROME}/json/version`)).json();
        return outside(webSocketDebuggerUrl.replace("ws:", "http:"), { headers: { Upgrade: "websocket" } });
      },
    } });
  }
}

export default {
  fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname.startsWith("/api/")) return worker.fetch(request, env);
    return outside(`${env.PAGES}${url.pathname === "/app" ? "/app.html" : url.pathname}`);
  },
};
