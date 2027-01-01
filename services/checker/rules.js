/** What may be visited. Kept apart from the worker so that it can be tested without a browser. */

const BLOCKED_NAMES = /(^|\.)(localhost|local|internal|intranet|lan|home|corp|test|example|invalid|onion|arpa)$/;
// A link that ends a session or removes something is never followed.
export const RISKY = /log-?_?out|sign-?_?out|delete|remove|unsubscribe|cancel|destroy/i;
const FILE = /\.(pdf|zip|gz|rar|7z|dmg|exe|msi|apk|jpe?g|png|gif|webp|avif|svg|ico|mp[34]|webm|mov|wav|csv|xlsx?|docx?|pptx?|xml|json|txt|rss|atom|ics)$/i;

export class Refused extends Error {}

/** The website's own protection said no. Its owner can let Argus in with a pass. */
export class Blocked extends Refused {
  constructor(message, by) { super(message); this.by = by; }
}

/** The address as the visitor typed it, made exact. Throws Refused with a reason for the visitor. */
export function readAddress(text) {
  let typed = String(text ?? "").trim();
  if (!typed || typed.length > 500) throw new Refused("Paste the address of a website, such as example.org.");
  if (!/^[a-z][a-z0-9+.-]*:\/\//i.test(typed)) typed = `https://${typed}`;
  let url;
  try { url = new URL(typed); } catch { throw new Refused("That doesn't look like a website address."); }
  const why = refuse(url);
  if (why) throw new Refused(why);
  url.hash = "";
  return url;
}

/** Why an address may not be visited, or nothing when it may. */
export function refuse(url) {
  if (!["http:", "https:"].includes(url.protocol)) return "Argus only opens http and https addresses.";
  if (url.username || url.password) return "Leave the user name and password out of the address.";
  if (url.port) return "Argus only opens websites on the usual ports.";
  const host = url.hostname.replace(/\.$/, "");
  // URL has already turned every spelling of an IPv4 address into dots and numbers.
  if (host.startsWith("[") || /^[\d.]+$/.test(host)) return "Use the website's name instead of a number address.";
  if (!host.includes(".") || BLOCKED_NAMES.test(host)) return "That address isn't on the public internet. To test a site on your own computer, use the GitHub Action.";
  return null;
}

/** True for an address that belongs to the public internet. */
export function isPublic(ip) {
  if (ip.includes(":")) return /^[23][0-9a-f]{3}:/i.test(ip) && !/^(2001:0?0?0?0?:|2001:0?[01][0-9a-f]{2}:|2001:0?db8:|2002:)/i.test(ip);
  const [a, b, c] = ip.split(".").map(Number);
  return !(a === 0 || a === 10 || a === 127 || a >= 224 || (a === 100 && b >= 64 && b < 128) || (a === 169 && b === 254)
    || (a === 172 && b >= 16 && b < 32) || (a === 192 && b === 168) || (a === 192 && b === 0 && (c === 0 || c === 2))
    || (a === 198 && (b === 18 || b === 19)) || (a === 198 && b === 51 && c === 100) || (a === 203 && b === 0 && c === 113));
}

/** The same website, whether or not it is written with www. */
export function sameSite(a, b) {
  const plain = (url) => url.hostname.replace(/^www\./, "");
  return plain(a) === plain(b);
}

/** Reads robots.txt the way search engines do: the longest matching rule wins, and Allow wins a tie. */
export function robots(text) {
  const groups = [];
  let agents = null, open = false;
  for (const raw of text.slice(0, 200_000).split(/\r?\n/)) {
    const [, name, value] = raw.replace(/#.*/, "").match(/^\s*([a-z-]+)\s*:\s*(.*?)\s*$/i) ?? [];
    if (!name) continue;
    const key = name.toLowerCase();
    if (key === "user-agent") {
      if (!open) groups.push(agents = { names: [], rules: [] });
      agents.names.push(value.toLowerCase());
      open = true;
    } else if (agents && (key === "allow" || key === "disallow")) {
      open = false;
      if (value) agents.rules.push({ allow: key === "allow", path: value });
    } else open = false;
  }
  const named = groups.filter((g) => g.names.includes("argus"));
  const rules = (named.length ? named : groups.filter((g) => g.names.includes("*"))).flatMap((g) => g.rules);
  return (path) => {
    let best = null;
    for (const rule of rules) {
      if (!fits(rule.path, path)) continue;
      if (!best || rule.path.length > best.path.length || (rule.path.length === best.path.length && rule.allow)) best = rule;
    }
    return !best || best.allow;
  };
}

/** `*` stands for anything and a last `$` for the end. Written without RegExp, since the pattern is a stranger's. */
function fits(pattern, path) {
  const end = pattern.endsWith("$");
  const parts = (end ? pattern.slice(0, -1) : pattern).split("*");
  if (!path.startsWith(parts[0])) return false;
  let at = parts[0].length;
  for (const part of parts.slice(1)) {
    const found = path.indexOf(part, at);
    if (found < 0) return false;
    at = found + part.length;
  }
  return !end || at === path.length || (parts.length > 1 && path.endsWith(parts.at(-1)));
}

/** The pages still to visit. One from each part of the website comes first, then the others as a reader meets them. */
export function choose(links, home, allowed, taken) {
  const key = (url) => url.pathname.replace(/\/(index\.(html?|php))?$/, ""), part = (url) => url.pathname.split("/")[1];
  const seen = new Set(taken.map(key)), parts = new Set(taken.map(part)), first = [], later = [];
  for (const link of links) {
    let url;
    try { url = new URL(link); } catch { continue; }
    if (url.origin !== home.origin || seen.has(key(url)) || FILE.test(key(url)) || RISKY.test(url.pathname + url.search) || !allowed(url.pathname + url.search)) continue;
    seen.add(key(url));
    url.hash = "";
    (parts.has(part(url)) ? later : first).push(url);
    parts.add(part(url));
  }
  return [...first, ...later];
}
