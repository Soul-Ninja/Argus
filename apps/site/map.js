/** A branching map of a website. Pages hang from the page that led to them, and each test draws its way between them. */
const WIDTH = 208, HEIGHT = 196, ACROSS = 84, DOWN = 32, ROWS = 5, DEEPEST = 2;

function makeMap(root, pick) {
  const svg = (tag, attributes = {}) => { const e = document.createElementNS("http://www.w3.org/2000/svg", tag); for (const [k, v] of Object.entries(attributes)) e.setAttribute(k, v); return e; };
  const stage = document.createElement("div"), lines = svg("svg", { "aria-hidden": "true" }), list = document.createElement("ul");
  stage.className = "stage-map";
  stage.append(lines, list);
  root.replaceChildren(stage);
  let nodes = new Map(), hops = new Map(), moved = false, view = { x: 0, y: 0, scale: 1 }, chosen = null;

  const tools = document.createElement("div");
  tools.className = "map-tools";
  for (const [name, path, act] of [["Zoom out", "M5 12h14", () => zoom(0.8)], ["Zoom in", "M12 5v14M5 12h14", () => zoom(1.25)], ["Show everything", "M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5", () => { moved = false; fit(); }]]) {
    const button = document.createElement("button"), icon = svg("svg", { viewBox: "0 0 24 24", "aria-hidden": "true" });
    button.type = "button";
    button.title = name;
    button.setAttribute("aria-label", name);
    icon.append(svg("path", { d: path }));
    button.append(icon);
    button.addEventListener("click", act);
    tools.append(button);
  }
  root.append(tools);

  const place = () => { stage.style.transform = `translate(${view.x}px, ${view.y}px) scale(${view.scale})`; stage.style.setProperty("--z", Math.min(1.7, Math.max(1, 0.85 / view.scale))); };
  function zoom(by, at = { x: root.clientWidth / 2, y: root.clientHeight / 2 }) {
    const scale = Math.min(1.6, Math.max(0.25, view.scale * by)), real = scale / view.scale;
    view = { scale, x: at.x - (at.x - view.x) * real, y: at.y - (at.y - view.y) * real };
    moved = true;
    place();
  }
  function fit() {
    if (!nodes.size || !root.clientWidth) return;
    const all = [...nodes.values()], left = Math.min(...all.map((n) => n.x)), top = Math.min(...all.map((n) => n.y));
    const wide = Math.max(...all.map((n) => n.x)) + WIDTH - left, high = Math.max(...all.map((n) => n.y)) + HEIGHT - top;
    const scale = Math.min(1, (root.clientWidth - 56) / wide, (root.clientHeight - 72) / high);
    view = { scale, x: (root.clientWidth - wide * scale) / 2 - left * scale, y: (root.clientHeight - high * scale) / 2 - top * scale };
    place();
  }
  root.addEventListener("wheel", (event) => {
    if (!event.ctrlKey && !event.metaKey) return; // Plain scrolling still moves the page
    event.preventDefault();
    const box = root.getBoundingClientRect();
    zoom(Math.exp(-event.deltaY / 300), { x: event.clientX - box.x, y: event.clientY - box.y });
  }, { passive: false });
  root.addEventListener("pointerdown", (event) => {
    if (event.button || event.target.closest("button")) return;
    const from = { x: event.clientX - view.x, y: event.clientY - view.y };
    root.setPointerCapture(event.pointerId);
    root.classList.add("held");
    const move = (e) => { view.x = e.clientX - from.x; view.y = e.clientY - from.y; moved = true; place(); };
    root.addEventListener("pointermove", move);
    root.addEventListener("lostpointercapture", () => { root.removeEventListener("pointermove", move); root.classList.remove("held"); }, { once: true });
  });
  new ResizeObserver(() => { if (!moved) fit(); }).observe(root);

  /** Every second column sits lower, so branches to it pass between the pages in front. */
  function arrange() {
    const levels = [];
    for (const node of nodes.values()) (levels[node.depth] ??= []).push(node);
    let x = 0;
    for (const level of levels) {
      if (!level) continue;
      const columns = Math.ceil(level.length / ROWS), each = Math.ceil(level.length / columns), step = HEIGHT + DOWN;
      level.forEach((node, i) => {
        const column = i % columns, row = Math.floor(i / columns), rows = Math.min(each, Math.ceil((level.length - column) / columns));
        node.x = x + column * (WIDTH + ACROSS);
        node.y = (row - (columns > 1 ? (each - 1) / 2 : (rows - 1) / 2)) * step + (column % 2 ? HEIGHT + DOWN / 2 - MIDDLE : 0);
      });
      x += columns * (WIDTH + ACROSS);
    }
    for (const node of nodes.values()) node.item.style.cssText = `translate: ${node.x}px ${node.y}px; --depth: ${node.depth}`;
    for (const node of nodes.values()) if (node.branch) node.branch.setAttribute("d", way(nodes.get(node.from), node));
    for (const hop of hops.values()) hop.path.setAttribute("d", way(hop.a, hop.b));
    if (!moved) fit();
  }
  const MIDDLE = 64; // The height of the middle of the picture
  function way(a, b) {
    const ay = a.y + MIDDLE, by = b.y + MIDDLE;
    if (b.x > a.x) {
      // Turns right after the first page, then runs straight to the second one.
      const from = a.x + WIDTH, turn = from + ACROSS * 0.85;
      return `M${from} ${ay}C${from + ACROSS * 0.5} ${ay} ${turn - ACROSS * 0.5} ${by} ${turn} ${by}L${b.x} ${by}`;
    }
    if (b.x < a.x) {
      const to = b.x + WIDTH;
      return `M${a.x} ${ay + 14}C${a.x - ACROSS * 0.7} ${ay + 14} ${to + ACROSS * 0.7} ${by + 14} ${to} ${by + 14}`;
    }
    const side = a.x + WIDTH;
    return `M${side} ${ay}C${side + ACROSS * 0.7} ${ay} ${side + ACROSS * 0.7} ${by} ${side} ${by}`;
  }

  const element = (tag, className, text = "") => Object.assign(document.createElement(tag), { className, textContent: text });
  /** Addresses that only differ in a long number or code are the same kind of page. */
  const kindOf = (path) => path.split("?")[0].replace(/\/(\d+|[0-9a-f-]{32,}|(?=[^/]*\d)(?=[^/]*[A-Z])[\w-]{12,})(?=\/|$)/g, "/:id");
  const find = (path) => nodes.get(path) ?? nodes.get(kindOf(path)) ?? [...nodes.values()].find((n) => kindOf(n.path) === kindOf(path) && !n.path.includes("?"));

  function page(path, from) {
    const known = find(path);
    if (known && (from === undefined || nodes.has(path))) return known;
    const key = path, parent = from ? find(from) : null;
    const item = document.createElement("li"), button = element("button", "node"), shot = element("span", "node-shot"), phone = element("span", "node-phone"), dots = element("span", "node-dots"), bugs = element("span", "node-bugs");
    button.type = "button";
    const state = element("span", "node-state"), chips = element("span", "node-chips");
    shot.append(dots);
    button.append(bugs, shot, phone, element("b", "", key), state);
    item.append(chips, button);
    button.addEventListener("click", () => pick(key));
    list.append(item);
    const first = nodes.values().next().value, up = parent ?? first;
    const node = { path: key, item, button, shot, phone, dots, state, chips, bugs, x: 0, y: 0, depth: up ? Math.min(DEEPEST, up.depth + 1) : 0, from: up?.path };
    nodes.set(key, node);
    if (up) { node.branch = svg("path", { class: "branch", pathLength: 1 }); lines.prepend(node.branch); }
    arrange();
    return node;
  }

  return {
    page, find, fit,
    /** The page a test is on, which may be one that the first look did not open. */
    at(path, from) { return find(path) ?? page(kindOf(path), from); },
    picture(node, kind, source) {
      const box = kind === "phone" ? node.phone : node.shot;
      let image = box.querySelector("img");
      if (!image) box.prepend(image = Object.assign(new Image(), { alt: "", draggable: false }));
      image.src = source;
    },
    state(node, content, busy = false) { node.state.replaceChildren(content); node.button.classList.toggle("busy", busy); },
    /** Where a test pressed something. */
    dot(node, x, y) {
      if (x === null || x === undefined || node.dots.children.length > 60) return;
      const dot = document.createElement("i");
      dot.style.cssText = `left: ${Math.min(98, Math.max(2, x * 100))}%; top: ${Math.min(97, Math.max(3, y * 100))}%`;
      node.dots.append(dot);
    },
    chip(test, node, text) {
      list.querySelector(`[data-chip="${CSS.escape(test)}"]`)?.remove();
      if (!node) return;
      const chip = element("span", "", text);
      chip.dataset.chip = test;
      node.chips.append(chip);
    },
    hop(test, a, b) {
      if (a === b) return;
      const key = `${test} ${a.path} ${b.path}`;
      if (hops.has(key)) return;
      const path = svg("path", { class: "hop active", d: way(a, b) });
      lines.append(path);
      hops.set(key, { test, a, b, path });
    },
    /** A finished test keeps its way in the colour of its result. */
    settle(test, verdict) { for (const hop of hops.values()) if (hop.test === test) hop.path.setAttribute("class", `hop ${verdict}`); },
    forget(test) { for (const [key, hop] of hops) if (hop.test === test) { hop.path.remove(); hops.delete(key); } },
    trace(test) {
      root.classList.toggle("tracing", !!test);
      const on = new Set();
      for (const hop of hops.values()) {
        hop.path.classList.toggle("lit", hop.test === test);
        if (hop.test === test) on.add(hop.a).add(hop.b);
      }
      return on;
    },
    light(pages) { for (const node of nodes.values()) node.button.classList.toggle("lit", pages.has(node)); },
    choose(path) {
      chosen = path ? find(path) : null;
      for (const node of nodes.values()) node.button.setAttribute("aria-pressed", String(node === chosen));
    },
    clear() { nodes = new Map(); hops = new Map(); moved = false; chosen = null; list.replaceChildren(); lines.replaceChildren(); root.classList.remove("tracing"); },
  };
}
