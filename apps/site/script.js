const $ = (selector, root = document) => root.querySelector(selector);
const all = (selector, root = document) => [...root.querySelectorAll(selector)];
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
document.documentElement.classList.add("js");

/** Calls back with true or false as an element comes into and out of view. */
function watch(element, callback, margin = "0px") {
  new IntersectionObserver((entries) => callback(entries.at(-1).isIntersecting), { rootMargin: margin }).observe(element);
}

// Eyes in headings and buttons follow the pointer.
const letters = all(".o");
let pointer = null;
let pending = false;
addEventListener("pointermove", (event) => {
  pointer = { x: event.clientX, y: event.clientY, at: performance.now() };
  if (pending || still || event.pointerType === "touch") return;
  pending = true;
  requestAnimationFrame(() => {
    pending = false;
    const boxes = letters.map((letter) => letter.getBoundingClientRect());
    letters.forEach((letter, i) => {
      const box = boxes[i];
      if (box.bottom < 0 || box.top > innerHeight) return;
      const dx = pointer.x - box.x - box.width / 2, dy = pointer.y - box.y - box.height / 2;
      const reach = Math.min(1, Math.hypot(dx, dy) / 90) / (Math.hypot(dx, dy) || 1) * 32;
      letter.style.setProperty("--x", `${(dx * reach).toFixed(0)}%`);
      letter.style.setProperty("--y", `${(dy * reach).toFixed(0)}%`);
    });
  });
}, { passive: true });

// Headings are set down word by word. The words stay ordinary text.
all("main h2, .last").forEach((heading) => {
  let i = 0;
  const words = [[]];
  for (const node of [...heading.childNodes]) {
    if (node.nodeType !== 3) { words.at(-1).push(node); continue; }
    node.data.split(/([ \n]+)/).forEach((part) => {
      if (/^[ \n]+$/.test(part)) words.push([]);
      else if (part) words.at(-1).push(part);
    });
  }
  heading.replaceChildren(...words.filter((w) => w.length).flatMap((word) => {
    const span = document.createElement("span");
    span.className = "w";
    span.style.setProperty("--i", i++);
    span.append(...word);
    return [span, " "];
  }));
  if (still) return;
  heading.classList.add("waiting");
  const seen = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    heading.classList.remove("waiting");
    seen.disconnect();
  }, { rootMargin: "0px 0px -12% 0px" });
  seen.observe(heading);
});

const KINDS = ["loads", "fits", "covered", "keyboard", "focus", "names", "images", "clipped", "shift", "speed", "interaction"];
if ($("#scene")) { hero(); film(); lab(); tail(); setup(); }

function hero() {
  const CAUGHT = {
    loads: "A page that isn't there. Argus opens every link it finds.",
    fits: "Too wide. Argus checks that each page fits a phone.",
    covered: "Hiding under something. Argus makes sure every button can be pressed.",
    keyboard: "It skipped a stop. Argus tabs through every control.",
    focus: "Its light is out. Argus checks that you can see where the keyboard is.",
    names: "No name given. Argus finds buttons a screen reader can't announce.",
    images: "Holes in its wings. Argus notices pictures that didn't load.",
    clipped: "Half of it is missing. Argus finds text that is cut off.",
    shift: "It won't sit still. Argus measures pages that jump while loading.",
    speed: "Too slow. Argus times how long the server takes to answer.",
    interaction: "Frozen solid. Argus opens menus and notices when the page stops.",
  };
  // Where each bug lives, in the drawing's own units. walk: from, to, y. fly: middle, reach. hop: from, to, y.
  const HOMES = {
    wide: {
      scale: 1.15, jar: [1170, 424, 27, 0.62],
      bugs: { covered: ["walk", 300, 380, 117, 7], fits: ["walk", 535, 625, 116, 9], keyboard: ["hop", 800, 960, 112, 15], names: ["walk", 905, 965, 292, 5], interaction: ["sit", 1070, 0, 118], clipped: ["walk", 1255, 1285, 118, 4], loads: ["fly", 1000, 20, 40, 46], images: ["fly", 640, -50, 210, 60], focus: ["fly", 1420, 300, 60, 90], shift: ["hop", 1650, 1760, 560, 12], speed: ["walk", 380, 1500, 575, 6] },
    },
    tall: {
      scale: 0.9, jar: [398, 620, 20, 0.45],
      bugs: { covered: ["walk", 262, 318, 48, 6], fits: ["walk", 455, 520, 47, 7], keyboard: ["hop", 130, 230, 390, 12], names: ["walk", 200, 236, 521, 4], interaction: ["sit", 318, 0, 393], clipped: ["walk", 458, 476, 393, 3], loads: ["fly", 372, 250, 12, 60], images: ["fly", 430, -40, 110, 30], focus: ["fly", 700, 420, 22, 60], shift: ["hop", 700, 738, 732, 9], speed: ["walk", 260, 700, 746, 5] },
    },
  };
  const NS = "http://www.w3.org/2000/svg";
  const scenes = ["wide", "tall"].map((kind) => {
    const svg = $(`.live.${kind}`), { bugs, scale, jar } = HOMES[kind];
    const eyes = all(".eyes > g", svg).map((g) => {
      const [x, y, size] = g.getAttribute("transform").match(/-?[\d.]+/g).map(Number);
      return { x, y, size, lid: g.firstChild, pupil: g.firstChild.lastChild, ox: 0, oy: 0 };
    });
    const live = KINDS.map((id, i) => {
      const g = document.createElementNS(NS, "g");
      g.setAttribute("class", "bug");
      g.innerHTML = `<g class="body"><use href="art/bugs.svg#${id}" x="-70" y="-62" width="140" height="70"/></g><circle cy="-22" r="46" fill="transparent"/>`;
      g.addEventListener("click", () => take(id));
      $(".bugs", svg).append(g);
      return { id, g, home: bugs[id], t: i * 1.7, x: 0, y: 0 };
    });
    return { svg, eyes, live, scale, jar };
  });
  const taken = [];
  const hunt = $("#hunt"), button = $("#catch");

  function take(id) {
    if (taken.includes(id)) return;
    taken.push(id);
    const now = performance.now();
    for (const scene of scenes) {
      const bug = scene.live.find((b) => b.id === id);
      const [x, y, step, size] = scene.jar, n = taken.length - 1;
      Object.assign(bug, { from: [bug.x, bug.y, now], to: [x + (n % 2 ? 9 : -9), y - n * step, size] });
      bug.g.classList.add("caught");
      bug.g.parentNode.append(bug.g);
    }
    const left = KINDS.length - taken.length;
    hunt.textContent = `${CAUGHT[id]} ${left ? `${left} to go.` : "That was the last one."}`;
    button.textContent = left ? "Catch another" : "Let them out";
    if (still) draw(now + 5000);
  }
  button.addEventListener("click", () => {
    const next = KINDS.find((id) => !taken.includes(id));
    if (next) return take(next);
    taken.length = 0;
    for (const scene of scenes) for (const bug of scene.live) { bug.to = null; bug.g.classList.remove("caught"); }
    hunt.textContent = "And they're off again.";
    button.textContent = "Catch one";
    if (still) draw(performance.now());
  });

  function place(bug, scale, now, delta) {
    if (bug.to) {
      const k = Math.min(1, (now - bug.from[2]) / 750), ease = 1 - (1 - k) ** 3;
      bug.x = bug.from[0] + (bug.to[0] - bug.from[0]) * ease;
      bug.y = bug.from[1] + (bug.to[1] - bug.from[1]) * ease - Math.sin(k * Math.PI) * 170;
      const size = scale + (bug.to[2] - scale) * ease;
      bug.g.setAttribute("transform", `translate(${bug.x.toFixed(1)} ${bug.y.toFixed(1)}) rotate(${(k * 360).toFixed(0)}) scale(${size.toFixed(2)})`);
      return;
    }
    const [how, a, b, c, d] = bug.home;
    bug.t += delta;
    let turn = 0, side = 1;
    if (how === "walk" || how === "hop") {
      // There and back. The first half goes right, the second left.
      const lap = (bug.t * d / (b - a)) % 2;
      bug.x = a + (b - a) * (lap < 1 ? lap : 2 - lap);
      side = lap < 1 ? 1 : -1;
      if (how === "walk") { bug.y = c; turn = Math.sin(bug.t * 9) * 2.5; }
      else { const jump = Math.max(0, Math.sin(bug.t * 3)); bug.y = c - jump * 44; bug.t -= jump ? 0 : delta * 0.8; }
    } else if (how === "fly") {
      bug.x = a + Math.sin(bug.t * 0.5) * c;
      bug.y = b + Math.sin(bug.t * 1.1) * d;
      side = Math.cos(bug.t * 0.5) > 0 ? 1 : -1;
      turn = Math.sin(bug.t * 5) * 5;
    } else { bug.x = a; bug.y = c; turn = bug.t % 3 < 0.5 ? Math.sin(bug.t * 50) * 2 : 0; }
    bug.g.setAttribute("transform", `translate(${bug.x.toFixed(1)} ${bug.y.toFixed(1)}) rotate(${turn.toFixed(1)}) scale(${(side * scale).toFixed(2)} ${scale})`);
  }

  function look({ svg, eyes, live, jar }, now) {
    let at = null;
    if (pointer && now - pointer.at < 2500) {
      const box = svg.getBoundingClientRect(), view = svg.viewBox.baseVal;
      if (pointer.y < box.bottom + 200) at = { x: view.x + (pointer.x - box.x) / box.width * view.width, y: view.y + (pointer.y - box.y) / box.height * view.height };
    }
    const loose = live.filter((bug) => !bug.to);
    eyes.forEach((eye, i) => {
      // With nothing else to watch, each eye keeps to its own nearby bug.
      const on = at || (loose.length ? loose.reduce((best, bug) => Math.hypot(bug.x - eye.x, bug.y - eye.y) < Math.hypot(best.x - eye.x, best.y - eye.y) ? bug : best, loose[i % loose.length]) : { x: jar[0], y: 300 });
      const dx = on.x - eye.x, dy = on.y - 20 - eye.y, far = Math.hypot(dx, dy) || 1, reach = Math.min(1, far / 80) * 4.2 / far;
      eye.ox += (dx * reach - eye.ox) * 0.3;
      eye.oy += (dy * reach - eye.oy) * 0.3;
      const moved = `translate(${eye.ox.toFixed(1)} ${eye.oy.toFixed(1)})`;
      if (moved !== eye.moved) eye.pupil.setAttribute("transform", eye.moved = moved);
    });
  }

  let last = 0, frame = 0, running = 0;
  const shown = () => scenes.find((scene) => getComputedStyle(scene.svg).display !== "none");
  let scene = shown();
  addEventListener("resize", () => { scene = shown(); if (still) draw(performance.now()); });
  function draw(now) {
    const delta = Math.min(0.05, (now - last) / 1000);
    last = now;
    for (const bug of scene.live) place(bug, scene.scale, now, delta);
    if (still) for (let i = 0; i < 20; i++) look(scene, now);
    else if (frame++ % 2) look(scene, now);
  }
  function loop(now) { draw(now); running = requestAnimationFrame(loop); }
  draw(performance.now());
  if (still) return;
  watch($("#scene"), (visible) => {
    cancelAnimationFrame(running);
    if (visible) running = requestAnimationFrame(loop);
  });

  // The word wakes up, one eye after another. From then on the eyes blink, but never all at once.
  for (const { eyes } of scenes) eyes.forEach((eye) => {
    eye.lid.classList.add("shut");
    setTimeout(() => eye.lid.classList.remove("shut"), 250 + eye.x * 0.5 + Math.random() * 500);
  });
  setInterval(() => {
    if (document.hidden) return;
    const eye = scene.eyes[Math.floor(Math.random() * scene.eyes.length)];
    eye.lid.classList.add("shut");
    setTimeout(() => eye.lid.classList.remove("shut"), 130);
  }, 420);
}

function film() {
  const stage = $(".stage"), steps = all(".script li"), shots = all(".shot");
  function show(name) {
    stage.dataset.scene = name;
    steps.forEach((step) => step.classList.toggle("on", step.dataset.scene === name));
    shots.forEach((shot) => shot.classList.toggle("on", shot.dataset.scene === name));
    replay(name === "shop");
  }
  const middle = new IntersectionObserver((entries) => {
    const entry = entries.findLast((e) => e.isIntersecting);
    if (entry) show(entry.target.dataset.scene);
  }, { rootMargin: matchMedia("(max-width: 44rem)").matches ? "-72% 0px -27% 0px" : "-50% 0px -49% 0px" });
  steps.forEach((step) => middle.observe(step));

  // The replay uses pictures from the sample store and the places Argus pressed.
  const BEATS = [
    ["Open /", 60, 40, 89.4, 54.2],
    ["Click “Add Field Notebook to cart”", 89.4, 54.2, 26, 64.5],
    ["Fill “Email for receipt”", 26, 64.5, 12.4, 75.4],
    ["Click “Checkout”", 12.4, 75.4, 12.4, 75.4],
  ];
  const pictures = all(".player .screen img"), marks = all(".beats li"), hand = $(".hand"), play = $(".play");
  let beat = 0, timer = 0, paused = still, active = false;
  function tick() {
    const [text, , , x, y] = BEATS[beat];
    pictures.forEach((picture, i) => picture.classList.toggle("on", i === beat));
    marks.forEach((mark, i) => mark.classList.toggle("done", i <= beat));
    $(".doing").textContent = text;
    hand.style.setProperty("--hx", `${x}%`);
    hand.style.setProperty("--hy", `${y}%`);
    hand.classList.remove("press");
    if (beat < 3) setTimeout(() => hand.classList.add("press"), 1050);
  }
  function next() {
    clearTimeout(timer);
    if (paused || !active) return;
    timer = setTimeout(() => { beat = (beat + 1) % BEATS.length; tick(); next(); }, beat === 3 ? 3200 : 1500);
  }
  function replay(on) {
    if (on && !active) { beat = still ? 3 : 0; tick(); }
    active = on;
    next();
  }
  play.addEventListener("click", () => {
    paused = !paused;
    play.classList.toggle("paused", paused);
    play.setAttribute("aria-label", paused ? "Play the replay" : "Pause the replay");
    if (!paused) { beat = (beat + 1) % BEATS.length; tick(); }
    next();
  });
  play.classList.toggle("paused", paused);
  if (paused) play.setAttribute("aria-label", "Play the replay");
  show("wake");
}

/** Small pages with one real fault each. Every judge looks at the page it was given, like Argus does. */
function lab() {
  const wait = (ms) => new Promise((done) => setTimeout(done, ms));
  const LINES = '<div class="ln"></div><div class="ln"></div><div class="ln s"></div>';
  const shop = '<div class="top"><b>Paper &amp; Co.</b></div>';
  const phone = (inside) => `<div class="mini"><div class="in">${inside}</div></div>`;
  const good = (text) => [false, text];
  const bad = (text) => [true, text];
  /** Moves a ring over what the Tab key would reach. */
  async function tab(page, alive, seen = () => {}) {
    const stops = all("a, button, [role=button]", page).filter((e) => e.matches("a, button") || e.hasAttribute("tabindex"));
    for (const stop of stops) {
      if (!alive()) return stops;
      stop.classList.add("ring");
      seen(stop);
      await wait(still ? 0 : 480);
      stop.classList.remove("ring");
    }
    return stops;
  }
  const controls = (fault) => phone(`${shop}<button type="button" tabindex="-1" class="btn">Add to cart</button>${fault}<button type="button" tabindex="-1" class="btn">Checkout</button>${LINES}`);

  const PAGES = {
    loads: {
      html: () => `<div class="mini wide"><div class="addr">/shipping</div><div class="in"><b>…</b>${LINES}</div></div>`,
      async judge(page, broken) {
        // A real request to this website: one address exists and the other never did.
        const answer = await fetch(broken ? "/shipping-that-never-was" : "/", { method: "HEAD" });
        $("b", page).textContent = answer.ok ? "Shipping" : "Page not found";
        if (!answer.ok) all(".ln", page).forEach((line) => line.remove());
        return [!answer.ok, `The page responded with HTTP ${answer.status}`];
      },
    },
    fits: {
      html: (broken) => `<div class="mini slide"><div class="in">${shop}<p class="banner" style="width:${broken ? "22rem" : "100%"}">Free shipping${broken ? " on every demo order" : ""}</p>${LINES}<button type="button" tabindex="-1" class="btn">Add to cart</button>${LINES}</div></div>`,
      async judge(page, broken, alive) {
        const extra = page.scrollWidth - page.clientWidth;
        if (extra > 1) (async () => {
          for (let i = 0; i < 3 && alive(); i++) for (const left of [extra, 0]) { page.scrollTo({ left, behavior: still ? "auto" : "smooth" }); await wait(900); }
        })();
        return extra > 1 ? bad(`The page is ${extra} px wider than its ${page.clientWidth} px viewport. The widest element is p "${$(".banner", page).textContent}"`) : good(`The page fits its ${page.clientWidth} px viewport`);
      },
    },
    covered: {
      html: (broken) => `<div class="mini"><div class="in">${shop}${LINES}<div class="pole"></div><button type="button" tabindex="-1" class="btn">Choose a time</button></div><div class="notice" style="transform:translateY(${broken ? "0" : "62%"})">${broken ? "We moved! Visit our new shop on Mill Lane from Monday." : "We moved to Mill Lane."}</div></div>`,
      async judge(page) {
        await wait(still ? 0 : 550);
        const button = $(".btn", page), box = button.getBoundingClientRect();
        const reached = [[0.5, 0.5], [0.2, 0.25], [0.8, 0.25], [0.2, 0.75], [0.8, 0.75]].some(([h, v]) => {
          const hit = document.elementFromPoint(box.x + box.width * h, box.y + box.height * v);
          return !hit || !page.contains(hit) || button.contains(hit);
        });
        return reached ? good("The page has no control hidden behind something else") : bad(`Covered by something else: button "${button.textContent}"`);
      },
    },
    keyboard: {
      html: (broken) => controls(`<span role="button" class="lnk"${broken ? "" : ' tabindex="-1"'}>Size guide</span>`),
      async judge(page, broken, alive) {
        const stops = await tab(page, alive);
        const missed = all("[role=button]", page).filter((e) => !stops.includes(e));
        return missed.length ? bad(`Not reachable with Tab: span "${missed[0].textContent}"`) : good("The page has every control reachable with the Tab key");
      },
    },
    focus: {
      html: (broken) => controls(`<button type="button" tabindex="-1" class="btn${broken ? " noring" : ""}">Browse the catalog</button>`),
      async judge(page, broken, alive) {
        const plain = [];
        await tab(page, alive, (stop) => { if (getComputedStyle(stop).outlineStyle === "none") plain.push(stop); });
        return plain.length ? bad(`No visible focus on: button "${plain[0].textContent}"`) : good("The page has a visible change on the focused control");
      },
    },
    names: {
      html: (broken) => phone(`<div class="top"><b>Paper &amp; Co.</b><button type="button" tabindex="-1" class="btn"${broken ? "" : ' aria-label="Search"'}><svg width="18" height="18" viewBox="0 0 18 18" fill="none" stroke="#fff" stroke-width="2.5" stroke-linecap="round"><circle cx="7.5" cy="7.5" r="5"/><path d="m11.5 11.5 4.5 4.5"/></svg></button></div>${LINES}<p>A screen reader says:</p><p class="bubble"></p>`),
      async judge(page) {
        const button = $(".btn", page), name = button.getAttribute("aria-label") || button.textContent.trim();
        $(".bubble", page).textContent = name ? `“${name}, button”` : "“Button”";
        return name ? good("The page has a name on every control and image") : bad("Without a name: button");
      },
    },
    images: {
      html: (broken) => phone(`${shop}<img class="pic" src="${broken ? "art/notebok.svg" : "art/cow.svg"}" alt="The shop's cow">${LINES}<button type="button" tabindex="-1" class="btn">Say hello</button>`),
      async judge(page) {
        const image = $("img", page);
        await image.decode().catch(() => {});
        return image.naturalWidth ? good("The page has every image loaded") : bad(`Did not load: img "${image.alt}"`);
      },
    },
    clipped: {
      html: (broken) => phone(`${shop}<p class="note" style="height:${broken ? "4.5rem" : "auto"}">Returns are free for thirty days. Keep the receipt, pack the notebook flat and bring it to any of our shops, or send it back by post.</p>${LINES}`),
      async judge(page) {
        const box = $(".note", page);
        return box.scrollHeight > box.clientHeight + 4 ? bad('Text is cut off in: p "Returns are free for thirty days…"') : good("The page has no text cut off");
      },
    },
    shift: {
      html: (broken) => phone(`${shop}<div class="push" style="height:${broken ? "0" : "4.5rem"}"><span>Summer sale, this week only</span></div><p>Pick a size before you order.</p><button type="button" tabindex="-1" class="btn">Add to cart</button>${LINES}${LINES}`),
      async judge(page, broken) {
        const text = $(".in > p", page), before = text.getBoundingClientRect().y;
        await wait(900);
        $(".push", page).style.height = "4.5rem";
        const moved = text.getBoundingClientRect().y - before, { height } = page.getBoundingClientRect();
        // The moved share of the page, times how far it moved.
        const score = moved ? Math.min(1, (height - 70) / height) * moved / height : 0;
        return [score > 0.1, `Content moved by a shift score of ${score.toFixed(2)}, ${score > 0.1 ? "over" : "within"} the limit of 0.1`];
      },
    },
    speed: {
      html: () => `<div class="mini wide"><div class="addr">/stock</div><div class="bar2"><i></i></div><div class="in"></div></div>`,
      async judge(page, broken) {
        const start = performance.now(), ms = broken ? 3000 : 200;
        $("i", page).animate([{ transform: "scaleX(0)" }, { transform: "scaleX(0.9)" }], { duration: ms, easing: "ease-out", fill: "forwards" });
        await wait(ms);
        const took = (performance.now() - start) / 1000;
        $(".in", page).innerHTML = `<b>In stock today</b>${LINES}${LINES}`;
        return [took > 1.8, `The server took ${took.toFixed(1)} s to answer (limit 1.8 s, lab reading)`];
      },
    },
    interaction: {
      html: () => phone(`<div class="top"><b>Paper &amp; Co.</b><button type="button" tabindex="-1" class="btn">Menu</button></div><div class="spin"></div>${LINES}`),
      async judge(page, broken) {
        await wait(still ? 0 : 900);
        const button = $(".btn", page), start = performance.now();
        button.classList.add("ring");
        // The page only acts frozen here, so your browser doesn't have to be.
        $(".spin", page).style.animationPlayState = broken ? "paused" : "running";
        await wait(broken ? 1100 : 60);
        $(".spin", page).style.animationPlayState = "running";
        $(".top", page).insertAdjacentHTML("afterend", '<div class="pop">Notebooks<br>Mugs<br>Lamps</div>');
        return performance.now() - start > 500 ? bad('Froze for over 500 ms when opened: "Menu"') : good("The page has menus that open without freezing");
      },
    },
  };

  const picks = all(".tray button"), dish = $(".dish"), says = $("#says"), glass = $(".glass"), sides = all(".says .switch button");
  let kind = "fits", broken = true, round = 0;
  async function show() {
    const mine = ++round, alive = () => mine === round;
    picks.forEach((pick) => {
      const on = pick.value === kind;
      pick.setAttribute("aria-checked", String(on));
      pick.tabIndex = on ? 0 : -1;
      if (on) glass.className = `glass ${pick.className}`;
    });
    sides.forEach((side) => side.setAttribute("aria-pressed", String((side.value === "broken") === broken)));
    dish.innerHTML = PAGES[kind].html(broken);
    delete says.dataset.found;
    says.textContent = "Looking…";
    const page = dish.firstChild;
    if (!still) page.animate([{ transform: "translateY(24px) rotate(2deg)", opacity: 0 }, { transform: "none", opacity: 1 }], { duration: 450, easing: "cubic-bezier(0.16, 1, 0.3, 1)" });
    await wait(still ? 0 : 650);
    if (!alive()) return;
    let result;
    try { result = await PAGES[kind].judge(page, broken, alive); } catch { result = [undefined, "This check needs a connection. Try again in a moment"]; }
    if (!alive()) return;
    if (result[0] !== undefined) says.dataset.found = String(result[0]);
    says.textContent = `${result[1]}.`;
  }
  function choose(value) { kind = value; broken = true; show(); }
  picks.forEach((pick, i) => {
    pick.addEventListener("click", () => choose(pick.value));
    pick.addEventListener("keydown", (event) => {
      const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
      if (!step) return;
      event.preventDefault();
      const next = picks[(i + step + picks.length) % picks.length];
      next.focus();
      choose(next.value);
    });
  });
  sides.forEach((side) => side.addEventListener("click", () => { broken = side.value === "broken"; show(); }));
  const first = new IntersectionObserver(([entry]) => {
    if (!entry.isIntersecting) return;
    first.disconnect();
    show();
  }, { rootMargin: "0px 0px -20% 0px" });
  first.observe(dish);
}

function tail() {
  const fan = $(".fan"), feathers = all(".f"), faults = feathers.filter((f) => f.classList.contains("failed"));
  const note = $("#note"), buttons = all(".tail .switch button");
  let broken = true;
  function rest() {
    note.innerHTML = broken
      ? "<strong>108 passed.</strong> The two red feathers saw that nobody could check out, on a phone and on a desktop."
      : "<strong>All 110 passed.</strong> The same checks on the store after we fixed its checkout.";
  }
  fan.addEventListener("pointerover", (event) => {
    const feather = event.target.closest(".f");
    if (!feather) return;
    note.innerHTML = `<strong>${broken && faults.includes(feather) ? "Failed" : "Passed"}.</strong> `;
    note.append(`${feather.dataset.check}.`);
  });
  fan.addEventListener("pointerleave", rest);
  buttons.forEach((button) => button.addEventListener("click", () => {
    broken = button.value === "broken";
    buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
    faults.forEach((f) => f.classList.toggle("failed", broken));
    rest();
  }));
  if (still) return;

  // The tail opens as it scrolls into view.
  let near = false, queued = false, open = -1;
  function unfold() {
    queued = false;
    const box = fan.getBoundingClientRect();
    const seen = Math.min(1, Math.max(0, (innerHeight - box.top) / (innerHeight * 0.35 + box.height * 0.75)));
    const next = +(1 - (1 - seen) ** 2.2).toFixed(3);
    if (next !== open) fan.style.setProperty("--open", open = next);
  }
  const ask = () => { if (near && !queued) { queued = true; requestAnimationFrame(unfold); } };
  watch(fan, (visible) => { near = visible; ask(); }, "10%");
  addEventListener("scroll", ask, { passive: true });
  addEventListener("resize", ask);
  unfold();

  watch($(".escape"), (visible) => visible && $(".escape").classList.add("on"), "0px 0px -15% 0px");
}

function setup() {
  /** Plain YAML text when that is safe, and quoted text when it is not. */
  const yaml = (text) => (/^[A-Za-z./][\w ./&:=@-]*$/.test(text) && !/:( |$)| $/.test(text) && !/^(true|false|null|yes|no|on|off)$/i.test(text) ? text : JSON.stringify(text));
  const local = (text) => { try { return ["127.0.0.1", "localhost"].includes(new URL(text).hostname); } catch { return false; } };
  const files = {
    workflow: ({ build, start, url }) => `name: Argus
on: [push, pull_request]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
${build ? `      - run: ${yaml(build)}\n` : ""}      - uses: Soul-Ninja/Argus@main
        with:
          start: ${yaml(start)}
          url: ${yaml(url)}
          settings: argus.json`,
    settings: ({ name, open, fill, with: text, click, see }) => JSON.stringify({
      expect: [{ name, open, steps: [...(fill ? [{ fill, with: text }] : []), ...(click ? [{ click }] : [])], see }],
    }, null, 2),
  };
  for (const [id, write] of Object.entries(files)) {
    const box = $(`#${id}`), inputs = all("input", box), pre = $("pre", box);
    box.addEventListener("input", (event) => {
      const values = Object.fromEntries(inputs.map((input) => [input.name, input.value.trim()]));
      const text = write(values), typed = event.target.value.trim();
      const shown = id === "workflow" ? yaml(typed) : JSON.stringify(typed).slice(1, -1);
      // Mark what the last key press changed.
      const label = id === "workflow" ? (event.target.name === "build" ? "run: " : `${event.target.name}: `) : `"${event.target.name}": "`;
      const at = typed ? text.indexOf(label + shown) + label.length : -1;
      if (at < label.length) pre.textContent = text;
      else {
        const mark = document.createElement("mark");
        mark.textContent = shown;
        pre.replaceChildren(text.slice(0, at), mark, text.slice(at + shown.length));
      }
      if (id === "workflow") $("#url-hint").textContent = local(values.url) ? "" : "Argus tests the copy that runs on GitHub's machine, so start with http://127.0.0.1 or http://localhost.";
    });
  }
  all(".copy").forEach((button) => button.addEventListener("click", async () => {
    const label = button.dataset.label ??= button.textContent;
    try {
      await navigator.clipboard.writeText($("pre", button.closest(".file")).textContent);
      button.textContent = "Copied";
    } catch {
      button.textContent = "Select the text and copy it";
    }
    setTimeout(() => { button.textContent = label; }, 2000);
  }));
}
