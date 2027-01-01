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
const links = ["https://example.org/#top", "https://example.org/a", "https://example.org/a/", "https://example.org/logout", "https://other.org/b",
  "https://example.org/file.pdf", "mailto:a@example.org", "https://example.org/private/c", "https://example.org/b?x=1#y", "https://example.org/c"];
assert.deepEqual(choose(links, home, rules, 2).map(String), ["https://example.org/a", "https://example.org/b?x=1"]);
