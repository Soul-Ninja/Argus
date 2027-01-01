const wall = document.querySelector(".wall");
const eyes = [...wall.querySelectorAll("svg")];
const faults = eyes.filter((eye) => eye.classList.contains("failed"));
const note = document.querySelector("#note");
const still = matchMedia("(prefers-reduced-motion: reduce)");
let broken = true;

/** Turn every eye towards a point on the page, or straight ahead without one. */
function look(point) {
  const seen = eyes.map((eye) => eye.getBoundingClientRect());
  eyes.forEach((eye, i) => {
    const box = seen[i];
    const dx = point ? point.x - box.x - box.width / 2 : 0;
    const dy = point ? point.y - box.y - box.height / 2 : 0;
    const reach = Math.min(1, Math.hypot(dx, dy) / box.width) / (Math.hypot(dx, dy) || 1);
    eye.style.setProperty("--x", `${(dx * reach * 6).toFixed(1)}px`);
    eye.style.setProperty("--y", `${(dy * reach * 2.6).toFixed(1)}px`);
  });
}

/** With nothing else to watch, the eyes rest on the failed check. */
function rest() {
  const box = broken ? faults[0].getBoundingClientRect() : null;
  look(box && { x: box.x + box.width / 2, y: box.y + box.height / 2 });
  note.innerHTML = broken
    ? "<strong>Each eye is one check from a real run.</strong> 108 passed. The two red ones saw that nobody could check out."
    : "<strong>The same 110 checks on the fixed store.</strong> All of them passed.";
}

let waiting = false;
wall.addEventListener("pointermove", (event) => {
  const eye = event.target.closest("svg");
  if (eye) note.textContent = `${eye.dataset.check}: ${broken && faults.includes(eye) ? "failed" : "passed"}`;
  if (waiting || still.matches || event.pointerType === "touch") return;
  waiting = true;
  requestAnimationFrame(() => {
    waiting = false;
    look({ x: event.clientX, y: event.clientY });
  });
});
wall.addEventListener("pointerleave", rest);
addEventListener("resize", rest);

const buttons = document.querySelectorAll(".switch button");
buttons.forEach((button) => button.addEventListener("click", () => {
  broken = button.value === "broken";
  buttons.forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
  faults.forEach((eye) => eye.classList.toggle("failed", broken));
  rest();
}));

// Argus slept with some eyes open, so they never all close at once.
setInterval(() => {
  if (still.matches || document.hidden) return;
  const eye = eyes[Math.floor(Math.random() * eyes.length)];
  eye.style.setProperty("--open", "0.06");
  setTimeout(() => eye.style.removeProperty("--open"), 150);
}, 700);

document.querySelectorAll(".copy").forEach((button) => button.addEventListener("click", async () => {
  const label = button.dataset.label ??= button.textContent;
  try {
    await navigator.clipboard.writeText(button.parentElement.querySelector("pre").textContent);
    button.textContent = "Copied";
  } catch {
    button.textContent = "Select the text and copy it";
  }
  setTimeout(() => { button.textContent = label; }, 2000);
}));

rest();
