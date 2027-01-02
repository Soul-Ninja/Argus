/** The browser: a connection to it, and a window for one page at a time. */
import { Refused } from "./rules.js";

export const LOAD_MS = 12_000;
// An owner's firewall lets requests through that carry one of these with the right value.
export const PASS = "x-argus-pass"; // For a rule that the owner makes
export const VERCEL_KEY = "x-vercel-protection-bypass"; // Vercel's own way for testing tools
export const VIEWS = {
  desktop: { width: 1280, height: 800, deviceScaleFactor: 1, mobile: false },
  phone: { width: 375, height: 812, deviceScaleFactor: 1, mobile: true },
};

export const pathOf = (url) => url.pathname + url.search;

// Apps often show a loading screen first. Waits until the page stops changing, and longer while it is almost empty or
// still shows a spinner, grey boxes that pulse, or the word "Loading".
export const settle = (still = 1200, most = 9000) => `(async () => {
  const size = () => [document.body?.innerText.trim().length ?? 0, document.querySelectorAll("*").length, document.querySelectorAll("a[href], button").length];
  const shown = (e, width, height) => { const b = e.getBoundingClientRect(); return b.width >= width && b.height >= height && e.checkVisibility({visibilityProperty: true, opacityProperty: true}); };
  // Only empty boxes in the flow of the page count, since glows and other ornaments pulse too.
  const placeholder = (e) => e instanceof HTMLElement && !e.innerText.trim() && !/absolute|fixed/.test(getComputedStyle(e).position) && shown(e, 16, 10);
  const loading = () => [...document.querySelectorAll("[aria-busy=true]")].some((e) => shown(e, 16, 10))
    || /^(loading|saving|sending|please wait)\\b.{0,20}$/im.test(document.body?.innerText ?? "")
    || document.getAnimations().some((a) => a.effect?.getTiming().iterations === Infinity && /pulse|skeleton|shimmer|placeholder|loading|spin/i.test(a.animationName ?? "") && a.effect.target && placeholder(a.effect.target));
  const start = performance.now();
  let last = "", since = start, bare = true;
  for (;;) {
    const [text, , controls] = size(), now = performance.now();
    if (size().join() !== last) { last = size().join(); since = now; }
    bare = text < 200 && controls < 2;
    const quiet = now - since > ${still}, busy = (quiet || now - start > ${most}) && loading();
    if (now - start > ${most} || (quiet && !busy && (!bare || now - start > ${Math.min(most, 7000)}))) return {bare, busy};
    await new Promise((done) => setTimeout(done, 200));
  }
})()`;

export async function click(send, { x, y }) {
  for (const type of ["mouseMoved", "mousePressed", "mouseReleased"]) await send("Input.dispatchMouseEvent", { type, x, y, button: type === "mouseMoved" ? "none" : "left", clickCount: type === "mouseMoved" ? 0 : 1 });
}
export const pause = (ms) => new Promise((done) => setTimeout(done, ms));

/**
 * A window with no cookies from any other, unless it joins a context. `frame` hears a moving picture of the page.
 * With `accepts`, it agrees when the page asks for confirmation, as a person would who meant to press the button.
 */
export async function openTab(browser, url, view, { context, accepts = false, frame, dialog = () => {} }) {
  const browserContextId = context ?? (await browser.send("Target.createBrowserContext")).browserContextId;
  const { targetId } = await browser.send("Target.createTarget", { url: "about:blank", browserContextId });
  const { sessionId } = await browser.send("Target.attachToTarget", { targetId, flatten: true });
  const send = (method, params, ms) => browser.send(method, params, sessionId, ms);
  const read = async (expression, ms = 15_000) => {
    const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true }, ms);
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description ?? exceptionDetails.text);
    return result.value;
  };
  let latest, painted = false, draw;
  const drawn = new Promise((done) => { draw = done; });
  const errors = []; // Mistakes in the website's own code, and answers of its server that say it is broken
  const ears = [
    browser.on("Runtime.exceptionThrown", sessionId, ({ exceptionDetails: e }) => errors.push(String(e.exception?.description ?? e.text).split("\n")[0].slice(0, 160))),
    browser.on("Network.responseReceived", sessionId, ({ response }) => { if (response.status >= 500 && response.url.startsWith(url.origin)) errors.push(`HTTP ${response.status} from ${new URL(response.url).pathname.slice(0, 80)}`); }),
    // Each frame is only asked for after the last, so there are about three in two seconds.
    browser.on("Page.screencastFrame", sessionId, ({ data, sessionId: number }) => {
      latest = data;
      if (painted) frame(data);
      setTimeout(() => send("Page.screencastFrameAck", { sessionId: number }).catch(() => {}), 600);
    }),
    // Until the page has painted something, there is only an empty tab to see.
    browser.on("Page.lifecycleEvent", sessionId, ({ name }) => {
      if (name !== "firstContentfulPaint" || painted === null) return;
      draw();
      if (!painted) setTimeout(() => { painted = true; if (latest) frame(latest); }, 500);
    }),
    // The page stands still until its message is answered.
    browser.on("Page.javascriptDialogOpening", sessionId, ({ type, message }) => {
      dialog(message);
      send("Page.handleJavaScriptDialog", { accept: type === "beforeunload" || type === "alert" || (accepts && type === "confirm") }).catch(() => {});
    }),
  ];
  const close = async (keep = !!context) => {
    ears.forEach((stop) => stop());
    painted = null;
    await (keep ? browser.send("Target.closeTarget", { targetId }) : browser.send("Target.disposeBrowserContext", { browserContextId })).catch(() => {});
  };
  try {
    await send("Page.enable");
    if (accepts) { await send("Runtime.enable"); await send("Network.enable"); }
    await send("Emulation.setDeviceMetricsOverride", VIEWS[view]);
    await send("Emulation.setFocusEmulationEnabled", { enabled: true });
    if (browser.pass) {
      // Only the website itself may see its passes, never the other hosts that its pages load from.
      ears.push(browser.on("Fetch.requestPaused", sessionId, ({ requestId, request }) => {
        const headers = Object.entries({ ...request.headers, ...browser.pass }).map(([name, value]) => ({ name, value: String(value) }));
        send("Fetch.continueRequest", { requestId, headers }).catch(() => {});
      }));
      await send("Fetch.enable", { patterns: [{ urlPattern: `${url.origin}/*` }] });
    }
    await send("Page.startScreencast", { format: "jpeg", quality: 45, maxWidth: view === "desktop" ? 640 : 300, maxHeight: 600 });
    await send("Page.setLifecycleEventsEnabled", { enabled: true });
    // Without this, copying a link fails here although it works for visitors.
    await browser.send("Browser.grantPermissions", { browserContextId, origin: url.origin, permissions: ["clipboardReadWrite", "clipboardSanitizedWrite"] }).catch(() => {});
    await send("Browser.setDownloadBehavior", { behavior: "deny", browserContextId }).catch(() => {});
  } catch (error) { await close(); throw error; }
  return { send, read, sessionId, drawn, errors, close };
}

/** A small Chrome DevTools client. The browser does the work, so little of the free processing time is used here. */
export async function openBrowser(binding, tell) {
  const api = "https://browser/v1/devtools/browser";
  let answer;
  for (let attempt = 0; ; attempt++) {
    answer = await binding.fetch(api, { method: "POST" });
    if (answer.ok) break;
    const why = await answer.text();
    if (answer.status !== 429) throw new Error(`No browser: ${answer.status} ${why.slice(0, 200)}`);
    // The answer is the same for a short queue and for a used-up day. Only the time to wait tells them apart.
    const wait = Number(answer.headers.get("Retry-After")) || 0;
    if (wait > 120) throw Object.assign(new Refused("Today's free browser time is used up, so Argus can't open websites right now."), { early: true, until: Date.now() + wait * 1000 });
    if (attempt === 2) throw Object.assign(new Refused("All of Argus's eyes are busy. Try again in a minute."), { early: true });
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
