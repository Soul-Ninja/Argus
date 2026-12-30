"""Run by hand with `uv run python -m demo_store.server [--fault checkout] [--port 8000]`."""

import argparse
import json
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PRODUCTS = {
    "notebook": ("Field Notebook", 12),
    "mug": ("Enamel Mug", 18),
    "lamp": ("Desk Lamp", 46),
}

FAULTS = {
    "checkout": "Checkout returns an error instead of a confirmation",
    "catalog": "Scrolling the catalog blocks the main thread",
    "overflow": "The home page banner is wider than a phone screen",
    "shipping": "The footer links to a page that does not exist",
    "names": "The search button on the home page has only an icon",
    "keyboard": "The size guide on the home page opens only with a mouse",
    "focus": "The home page hides the focus ring of its catalog link",
}

LAYOUT = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | Demo Store</title>
<style>
body {{ font: 16px/1.5 system-ui, sans-serif; color: #1d2521; background: #f6f7f4; margin: 0 }}
header, main {{ max-width: 720px; margin: auto; padding: 20px }}
header {{ display: flex; flex-wrap: wrap; gap: 8px 20px; align-items: center }}
nav {{ flex-basis: 100% }}
footer {{ max-width: 720px; margin: auto; padding: 20px }}
.banner {{ background: #dfe9e0; padding: 14px; border-radius: 6px }}
a {{ color: #17573f }}
ul {{ list-style: none; padding: 0 }}
li {{ display: flex; justify-content: space-between; align-items: center; padding: 14px 0; border-bottom: 1px solid #d5dad3 }}
button {{ font: inherit; color: #fff; background: #17573f; border: 0; border-radius: 6px; padding: 10px 16px; cursor: pointer }}
input {{ font: inherit; display: block; margin: 6px 0 16px; padding: 9px; width: 280px; max-width: 100%; box-sizing: border-box }}
[role=alert]:not(:empty) {{ color: #8c1d18; background: #fbe9e7; padding: 12px; border-radius: 6px }}
</style>
</head>
<body>
<header>
<a href="/">Demo Store</a>
<a href="/catalog">Catalog</a>
<a href="/cart">Cart ({count})</a>
<button type="button" aria-expanded="false" id="menu">Menu</button>
</header>
<main>{body}</main>
<footer><a href="/shipping">Shipping</a> · <a href="https://example.com/">Partner site</a></footer>
<script>{menu}</script>
</body>
</html>"""

# The About link exists only after the menu is opened.
MENU = """
document.querySelector("#menu").addEventListener("click", (event) => {
  const open = event.target.getAttribute("aria-expanded") === "true";
  event.target.setAttribute("aria-expanded", String(!open));
  if (open) {
    document.querySelector("nav").remove();
    return;
  }
  const nav = document.createElement("nav");
  const link = document.createElement("a");
  link.href = "/about";
  link.textContent = "About";
  nav.append(link);
  event.target.after(nav);
});"""

SLOW_SCROLL = """
<script>
document.addEventListener("scroll", () => {
  const until = performance.now() + 120;
  while (performance.now() < until) {}
});
</script>"""

CHECKOUT = """
<form id="checkout">
<label>Email for receipt <input name="email" type="email" required></label>
<button>Checkout</button>
</form>
<p role="alert"></p>
<script>
document.querySelector("#checkout").addEventListener("submit", async (event) => {
  event.preventDefault();
  const alert = document.querySelector("[role=alert]");
  alert.textContent = "";
  const response = await fetch("/api/checkout", {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({email: event.target.email.value}),
  });
  if (!response.ok) {
    alert.textContent = "We could not place your order. Please try again.";
    throw new Error("Checkout failed with status " + response.status);
  }
  const order = await response.json();
  const heading = document.createElement("h1");
  heading.textContent = "Order confirmed";
  const detail = document.createElement("p");
  detail.textContent = "Order number " + order.order;
  document.querySelector("main").replaceChildren(heading, detail);
  document.querySelector("header a[href='/cart']").textContent = "Cart (0)";
});
</script>"""


class DemoStore:
    """One in-memory cart on a loopback port. Use as a context manager."""

    def __init__(self, *, fault: str | None = None, port: int = 0):
        if fault is not None and fault not in FAULTS:
            raise ValueError(f"Unknown fault {fault}")
        self.fault = fault
        self.requests: list[tuple[str, str]] = []
        self.reset()
        store = self

        class Handler(_Handler):
            pass

        Handler.store = store
        self._server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.url = f"http://127.0.0.1:{self._server.server_port}"

    def reset(self) -> None:
        self.cart: list[str] = []

    def serve_forever(self) -> None:
        self._server.serve_forever()

    def __enter__(self) -> "DemoStore":
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._server.shutdown()
        self._server.server_close()


class _Handler(BaseHTTPRequestHandler):
    store: DemoStore

    def do_GET(self) -> None:
        self.store.requests.append(("GET", self.path))
        url = urlsplit(self.path)
        match url.path.rstrip("/") or "/":
            case "/":
                self._home()
            case "/catalog":
                self._catalog(by_price="sort=price" in url.query)
            case "/cart":
                self._cart()
            case "/about":
                self._page("About", "<h1>About us</h1><p>A small store used to test Argus.</p>")
            case "/shipping" if self.store.fault != "shipping":
                self._page("Shipping", "<h1>Shipping</h1><p>Orders leave within two days.</p>")
            case "/shop":
                self._send(302, headers={"Location": "/catalog"})
            case "/leave":
                self._send(302, headers={"Location": "http://external.test/"})
            case "/sitemap.xml":
                urls = "".join(f"<url><loc>{self.store.url}{p}</loc></url>" for p in ("/", "/shop"))
                self._send(200, f"<urlset>{urls}</urlset>".encode(), {"Content-Type": "application/xml"})
            case "/favicon.ico":
                self._send(204)
            case _:
                self._page("Not found", "<h1>Page not found</h1>", status=404)

    def _home(self) -> None:
        items = "".join(
            f"<li><span>{escape(name)} · ${price}</span>"
            f'<form method="post" action="/cart"><button name="product" value="{key}" '
            f'aria-label="Add {escape(name)} to cart">Add to cart</button></form></li>'
            for key, (name, price) in PRODUCTS.items()
        )
        width = ' style="width: 620px"' if self.store.fault == "overflow" else ""
        ring = ' style="outline: none"' if self.store.fault == "focus" else ""
        label = "" if self.store.fault == "names" else ' aria-label="Search"'
        reach = "" if self.store.fault == "keyboard" else ' tabindex="0"'
        self._page(
            "Products",
            f'<h1>Products</h1><p class="banner"{width}>Free shipping on every demo order</p><ul>{items}</ul>'
            f'<p><a href="/catalog/?utm_source=home"{ring}>Browse the full catalog</a></p>'
            f'<button type="button"{label}><svg width="16" height="16"><circle cx="8" cy="8" r="5"/></svg></button> '
            f'<span role="button" class="size-guide"{reach}>Size guide</span>',
        )

    def _catalog(self, by_price: bool) -> None:
        items = [(f"Item {n:02}", 5 + n * 7 % 60) for n in range(1, 81)]
        if by_price:
            items.sort(key=lambda item: item[1])
        rows = "".join(f"<li>{name}<span>${price}</span></li>" for name, price in items)
        slow = SLOW_SCROLL if self.store.fault == "catalog" else ""
        self._page(
            "Catalog",
            '<h1 id="top">Catalog</h1><p><a href="/catalog?sort=price">Sort by price</a></p>'
            f'<ul>{rows}</ul><p><a href="/catalog#top">Back to top</a></p>{slow}',
        )

    def _cart(self) -> None:
        if not self.store.cart:
            self._page("Cart", "<h1>Your cart</h1><p>Your cart is empty.</p>")
            return
        lines = [PRODUCTS[key] for key in self.store.cart]
        items = "".join(f"<li>{escape(name)}<span>${price}</span></li>" for name, price in lines)
        total = sum(price for _, price in lines)
        self._page("Cart", f"<h1>Your cart</h1><ul>{items}</ul><p>Total ${total}</p>{CHECKOUT}")

    def do_POST(self) -> None:
        self.store.requests.append(("POST", self.path))
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.path == "/cart":
            product = parse_qs(body.decode()).get("product", [""])[0]
            if product not in PRODUCTS:
                self._send(400)
                return
            self.store.cart.append(product)
            self._send(303, headers={"Location": "/cart"})
        elif self.path == "/api/checkout":
            # The submitted email is synthetic and deliberately ignored.
            if self.store.fault == "checkout":
                self._json(500, {"error": "checkout_unavailable"})
            elif not self.store.cart:
                self._json(409, {"error": "empty_cart"})
            else:
                self.store.reset()
                self._json(200, {"order": "DEMO-1"})
        elif self.path == "/__fixture/reset":
            self.store.reset()
            self._send(204)
        else:
            self._send(404)

    def _page(self, title: str, body: str, status: int = 200) -> None:
        html = LAYOUT.format(title=title, count=len(self.store.cart), body=body, menu=MENU)
        self._send(status, html.encode(), {"Content-Type": "text/html; charset=utf-8"})

    def _json(self, status: int, value: dict) -> None:
        self._send(status, json.dumps(value).encode(), {"Content-Type": "application/json"})

    def _send(self, status: int, body: bytes = b"", headers: dict | None = None) -> None:
        self.send_response(status)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.send_header("Cache-Control", "no-store")
        if status != 204:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Serve the demo store")
    parser.add_argument("--fault", choices=FAULTS, help="serve the store with one seeded fault")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    demo = DemoStore(fault=args.fault, port=args.port)
    print(f"{args.fault or 'repaired'} store at {demo.url}", flush=True)
    try:
        demo.serve_forever()
    except KeyboardInterrupt:
        pass
