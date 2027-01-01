import type { Demo } from "./api";

export const DEMOS: Record<Demo, { name: string; about: string; bug?: string }> = {
  checkout: { name: "Broken checkout", about: "Placing an order fails", bug: "shift" },
  catalog: { name: "Laggy catalog", about: "Scrolling the product list stalls", bug: "speed" },
  overflow: { name: "Mobile overflow", about: "A page spills sideways on phones", bug: "fits" },
  shipping: { name: "Missing page", about: "A link leads to a page that won't load", bug: "loads" },
  repaired: { name: "Repaired store", about: "The same store with nothing broken" },
};

export function demoName(demo: string): string {
  return demo in DEMOS ? DEMOS[demo as Demo].name : demo;
}

const CHECKS: Record<string, string> = {
  loads: "Page loads", fits: "Page fits the screen", scroll: "Scrolls smoothly",
  names: "Controls and images have names", keyboard: "Works with the keyboard", focus: "Keyboard focus is visible",
  images: "Images load", covered: "Nothing covers a control", clipped: "Text isn't cut off",
  shift: "Content stays in place", speed: "Server answers promptly", interaction: "Menus open without freezing",
};

/** A readable name for a case key such as `fits:/catalog:mobile`. */
export function describeCase(key: string): { check: string; where: string } {
  const page = /^(loads|fits|scroll|names|keyboard|focus|images|covered|clipped|shift|speed|interaction):(.*):(\w+)$/.exec(key);
  if (page) return { check: CHECKS[page[1]!]!, where: `${page[2]} on ${page[3]}` };
  const checkout = /^checkout\.confirm\.(\w+)$/.exec(key);
  if (checkout) return { check: "Checkout confirms the order", where: `/cart on ${checkout[1]}` };
  return { check: key, where: "" };
}

const STATUS: Record<string, string> = {
  queued: "Queued",
  discovering: "Finding pages",
  testing: "Testing",
  reporting: "Writing the report",
  completed: "Completed",
  failed: "No result",
};

export function statusName(status: string): string {
  return STATUS[status] ?? status;
}

const ENDINGS: Record<string, string> = {
  finished: "Every planned check ran.",
  limit_reached: "The run reached its limit, so some pages or checks were left out.",
  cancelled: "The run was cancelled. Results up to that point are kept.",
  worker_lost: "The test worker stopped partway. Checks that never ran are marked as blocked, not failed.",
  runner_error: "The test runner had a problem of its own. This says nothing about the site.",
};

export function endingOf(reason: string | null | undefined): string {
  return ENDINGS[reason ?? ""] ?? "";
}

export function count(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function when(timestamp: string): string {
  return new Date(timestamp).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function sentenceCase(text: string): string {
  return text.charAt(0).toUpperCase() + text.slice(1).replaceAll("_", " ");
}
