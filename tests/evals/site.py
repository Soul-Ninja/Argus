"""The frontend-v1 benchmark site: 15 pages, each with one seeded fault and a clean twin.

Both builds have the same addresses, titles and wording, so nothing but the fault tells them apart.
Clean twins keep the risky feature and do it properly, such as a wide table in its own scroll area.
"""

import threading
import time
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

STYLE = """body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#1d2521}header,main{max-width:760px;margin:auto;padding:16px}
nav{display:flex;flex-wrap:wrap;gap:4px 14px}a{color:#17573f}input,button{font:inherit;padding:8px;max-width:100%;box-sizing:border-box}
table{border-collapse:collapse}td{padding:8px 14px;border:1px solid #ccc;white-space:nowrap}"""
FILLER = "".join(f"<p>Paragraph {n}. The workshop is open on weekdays and every order is packed by hand.</p>" for n in range(1, 41))
SUBMIT = """<script>document.querySelector("form").addEventListener("submit", async (event) => {
event.preventDefault();
const response = await fetch(location.pathname, {method: "POST"});
document.querySelector("[role=status]").innerHTML = response.ok ? await response.text() : "Something went wrong.";
});</script>"""
BUSY = "const busy = (ms) => { const end = performance.now() + ms; while (performance.now() < end) {} };"
ROW = "<tr>" + "".join(f"<td>Column {n} value</td>" for n in range(1, 9)) + "</tr>"
CODE = "WORKSHOP" * 25
PICTURE = b'<svg xmlns="http://www.w3.org/2000/svg" width="320" height="200"><rect width="320" height="200" fill="#cde"/></svg>'


def form(label: str, button: str) -> str:
    return f'<form><label>{label} <input name="value" required></label> <button>{button}</button></form><div role="status"></div>{SUBMIT}'


def results(query: str, seeded: bool) -> str:
    found = [p for p in ("Desk Lamp", "Enamel Mug", "Field Notebook") if query and query.lower() in p.lower()]
    items = "".join(f"<li>{p}</li>" for p in found) if not seeded else ""
    shown = f"<h2>Results</h2><ul>{items}</ul>" if items else "<p>No products match.</p>" if query else ""
    return f'<form><label>Find a product <input name="q" value="{escape(query)}"></label> <button>Search</button></form>{shown}'


# Address: title, clean body, seeded body
PAGES: dict[str, tuple[str, str, str]] = {
    # Functional and request-related. The server decides the answers to the first three.
    "/order": ("Order", form("Name", "Place order"), form("Name", "Place order")),
    "/newsletter": ("Newsletter", form("Email", "Subscribe"), form("Email", "Subscribe")),
    "/search": ("Search", "", ""),
    "/guides": ("Guides", '<p><a href="/guides/care">Care guide</a></p>', '<p><a href="/guides/caer">Care guide</a></p>'),
    "/gallery": ("Gallery", '<img src="/images/bench.svg" alt="The workshop bench" width="320" height="200">',
                 '<img src="/images/bnech.svg" alt="The workshop bench" width="320" height="200">'),
    # Performance
    "/journal": ("Journal", FILLER + '<script>document.addEventListener("scroll", () => {}, {passive: true})</script>',
                 FILLER + f'<script>{BUSY} document.addEventListener("scroll", () => busy(120))</script>'),
    "/live": ("Live orders", FILLER + "<script>setInterval(() => {}, 250)</script>",
              FILLER + f"<script>{BUSY} setInterval(() => busy(150), 250)</script>"),
    "/details": ("Details", """<button type="button" onclick="this.nextElementSibling.hidden = false">Show details</button>
                 <p hidden>Made from oak.</p>""",
                 f"""<script>{BUSY}</script><button type="button" onclick="busy(900); this.nextElementSibling.hidden = false">Show details</button>
                 <p hidden>Made from oak.</p>"""),
    "/offers": ("Offers", '<div id="offer" style="height: 220px"></div>' + FILLER,
                '<div id="offer"></div>' + FILLER),
    "/stock": ("Stock", "<p>Twelve lamps are in stock.</p>", "<p>Twelve lamps are in stock.</p>"),
    # Layout
    "/visit": ("Visit", '<p style="max-width: 640px; background: #dfe9e0">Open house every Saturday</p>',
               '<p style="width: 640px; background: #dfe9e0">Open house every Saturday</p>'),
    "/sizes": ("Sizes", f'<div style="overflow-x: auto" tabindex="0" role="region" aria-label="Sizes"><table>{ROW * 4}</table></div>',
               f"<table>{ROW * 4}</table>"),
    "/warranty": ("Warranty", f'<p>Your code: <span style="overflow-wrap: anywhere">{CODE}</span></p>',
                  f"<p>Your code: <span>{CODE}</span></p>"),
    "/pickup": ("Pickup", """<button type="button">Choose a time</button>
                <p style="background: #fde9b8; padding: 20px">Closed on public holidays</p>""",
                """<button type="button">Choose a time</button>
                <p style="background: #fde9b8; padding: 20px; position: relative; top: -70px">Closed on public holidays</p>"""),
    "/returns": ("Returns", f'<div style="width: 260px">{FILLER[:400]}</div>',
                 f'<div style="width: 260px; height: 40px; overflow: hidden">{FILLER[:400]}</div>'),
}
LATE_OFFER = """<script>setTimeout(() => {
const banner = document.createElement("p");
banner.textContent = "Two for one this week";
banner.style.cssText = "margin: 0; height: 220px; background: #dfe9e0";
document.querySelector("#offer").append(banner);
}, 700)</script>"""


class Site:
    """One build on a loopback port. Use as a context manager."""

    def __init__(self, seeded: bool):
        self.seeded = seeded
        site = self

        class Handler(_Handler):
            pass

        Handler.site = site
        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def __enter__(self) -> "Site":
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()


class _Handler(BaseHTTPRequestHandler):
    site: Site

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/":
            self._page("Workshop", "<p>Handmade things for your desk.</p>")
        elif url.path == "/guides/care":
            self._page("Care guide", "<p>Oil the wood twice a year.</p>")
        elif url.path == "/images/bench.svg":
            self._send(200, PICTURE, "image/svg+xml")
        elif url.path == "/favicon.ico":
            self._send(204)
        elif url.path in PAGES:
            title, clean, seeded = PAGES[url.path]
            body = seeded if self.site.seeded else clean
            if url.path == "/search":
                body = results(parse_qs(url.query).get("q", [""])[0], self.site.seeded)
            if url.path == "/offers":
                body += LATE_OFFER
            if url.path == "/stock" and self.site.seeded:
                time.sleep(3)
            self._page(title, body)
        else:
            self._page("Not found", "<p>This page does not exist.</p>", 404)

    def do_POST(self) -> None:
        self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/order":
            self._send(500) if self.site.seeded else self._send(200, b"<h2>Order received</h2>")
        elif self.path == "/newsletter":
            self._send(200, b"" if self.site.seeded else b"<h2>You are subscribed</h2>")
        else:
            self._send(404)

    def _page(self, title: str, body: str, status: int = 200) -> None:
        links = "".join(f'<a href="{path}">{PAGES[path][0]}</a>' for path in PAGES)
        self._send(status, (
            f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{title}</title><style>{STYLE}</style><header><nav>{links}</nav></header>"
            f"<main><h1>{title}</h1>{body}</main></html>").encode())

    def _send(self, status: int, body: bytes = b"", kind: str = "text/html; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        pass
