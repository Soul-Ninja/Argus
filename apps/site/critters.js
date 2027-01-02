/** Bugs that come out while a test runs. At other times one walks along the bug jar now and then, and nowhere else. */
(() => {
  // Speed is in pixels a second. Colours are for the drops when one is squashed.
  const WALKERS = { fits: [46, "#8fd14f"], covered: [58, "#ff5b45"], keyboard: [88, "#8fd14f"], names: [74, "#ffc42e"], clipped: [34, "#ff5b45"], shift: [96, "#ff5b45"], speed: [15, "#ffc42e"] };
  const FLIERS = { images: [70, "#ff86c8"], focus: [110, "#9b6bff"], loads: [44, "#a9dcff"] };
  const calm = matchMedia("(prefers-reduced-motion: reduce)");
  const layer = Object.assign(document.createElement("div"), { className: "critters" });
  layer.setAttribute("aria-hidden", "true");
  document.body.append(layer);
  const any = (list) => list[Math.floor(Math.random() * list.length)], between = (a, b) => a + Math.random() * (b - a);
  const busy = () => "testing" in document.body.dataset;

  function make(kind, colour, box) {
    const bug = document.createElement("span");
    bug.className = "critter";
    bug.innerHTML = `<svg viewBox="-70 -62 140 70"><use href="art/bugs.svg#${kind}" x="-70" y="-62" width="140" height="70"/></svg>`;
    bug.addEventListener("click", (event) => {
      // Whatever can be used below a bug matters more than the bug.
      const below = document.elementsFromPoint(event.clientX, event.clientY).find((e) => !layer.contains(e))?.closest("a, button, input, textarea, select, label, summary");
      event.stopPropagation();
      if (below) { if (below.matches("input:not([type=checkbox], [type=radio]), textarea")) below.focus(); else below.click(); }
      if (!bug.classList.contains("squashed")) squash(bug, colour, box);
    });
    return bug;
  }
  function squash(bug, colour, box) {
    for (const move of bug.getAnimations()) move.pause();
    bug.classList.add("squashed");
    for (let i = 0; i < 7; i++) {
      const drop = document.createElement("i"), angle = between(Math.PI * 1.05, Math.PI * 1.95), far = between(14, 38);
      drop.style.cssText = `background: ${colour}; --dx: ${(Math.cos(angle) * far).toFixed(0)}px; --dy: ${(Math.sin(angle) * far).toFixed(0)}px; --s: ${between(0.5, 1.3).toFixed(2)}`;
      bug.append(drop);
    }
    setTimeout(() => box.remove(), 900);
  }

  /** Comes up from behind the top edge of a box, walks a while and goes down again. */
  function walk() {
    const ledges = [...document.querySelectorAll(busy() ? ".desk, .jar, #home table, .setting" : ".jar")].filter((e) => e.checkVisibility({ visibilityProperty: true, opacityProperty: true })).map((e) => e.getBoundingClientRect()).filter((r) => r.width > 220 && r.top > 48 && r.top < innerHeight - 20);
    if (!ledges.length) return busy() ? fly() : undefined;
    const ledge = any(ledges), kind = any(Object.keys(WALKERS)), [speed, colour] = WALKERS[kind];
    const box = document.createElement("div"), bug = make(kind, colour, box), room = ledge.width - 84;
    box.className = "ledge";
    box.style.cssText = `left: ${ledge.left + scrollX}px; top: ${ledge.top + scrollY - 60}px; width: ${ledge.width}px`;
    box.append(bug);
    layer.append(box);
    const from = between(0.05, 0.6) * room, right = Math.random() < 0.5 || from < 120, far = Math.min(between(120, 340), right ? room - from : from), to = right ? from + far : from - far;
    const at = (x, y) => `translate(${x}px, ${y}px) scaleX(${right ? 1 : -1})`, time = (far / speed) * 1000, whole = time + 1900;
    bug.animate([
      { transform: at(from, 46), easing: "cubic-bezier(0.2, 1.3, 0.4, 1)" }, { transform: at(from, 0), offset: 450 / whole },
      { transform: at(from, 0), offset: 1050 / whole }, { transform: at(to, 0), offset: (1050 + time) / whole },
      { transform: at(to, 0), offset: (1500 + time) / whole, easing: "ease-in" }, { transform: at(to, 46) },
    ], { duration: whole, fill: "both" }).finished.then(() => box.remove(), () => {});
  }
  /** Crosses the window in a wavy line. */
  function fly() {
    const kind = any(Object.keys(FLIERS)), [speed, colour] = FLIERS[kind], box = document.createElement("div"), bug = make(kind, colour, box);
    box.className = "air";
    bug.classList.add(`flies-${kind}`);
    box.append(bug);
    layer.append(box);
    const right = Math.random() < 0.5, wide = innerWidth + 180, start = between(0.15, 0.7) * innerHeight, steps = 9;
    bug.animate(Array.from({ length: steps + 1 }, (_, i) => {
      const x = -90 + (right ? i / steps : 1 - i / steps) * wide, y = start + Math.sin(i * 1.9) * between(18, 64);
      return { transform: `translate(${x}px, ${y}px) scaleX(${right ? 1 : -1})`, easing: "ease-in-out" };
    }), { duration: (wide / speed) * 1000, fill: "both" }).finished.then(() => box.remove(), () => {});
  }

  // When a test ends, the ones that are out leave at once: walkers duck behind their edge and fliers go up and away.
  new MutationObserver(() => {
    if (busy()) return;
    for (const bug of layer.querySelectorAll(".critter")) {
      const box = bug.parentElement;
      bug.animate({ translate: box.className === "air" ? "0 -100vh" : "0 64px" }, { duration: 350, easing: "ease-in", fill: "forwards" }).finished.then(() => box.remove(), () => {});
    }
  }).observe(document.body, { attributeFilter: ["data-testing"] });

  function next() {
    const wait = busy() ? between(1800, 4200) : between(12_000, 26_000);
    setTimeout(() => {
      if (!calm.matches && !document.hidden && layer.children.length < (busy() ? 5 : 1)) (busy() && Math.random() < 0.28 ? fly : walk)();
      next();
    }, wait);
  }
  next();
})();
