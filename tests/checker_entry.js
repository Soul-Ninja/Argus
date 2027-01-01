// Runs the workspace against the Chromium of the tests, with stand-ins for the internet and GitHub. It also serves apps/site.
import worker, { Eyes as Real } from "../services/checker/worker.js";

const outside = globalThis.fetch;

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
    super(ctx, { ...env, BROWSER: {
      async fetch(address, { method } = {}) {
        if (method === "POST") return env.FULL === "1" ? new Response("Browser time limit exceeded for today", { status: 429 }) : Response.json({ sessionId: "one" });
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
