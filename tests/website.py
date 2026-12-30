"""A hostile-capable HTTPS website and its DNS on loopback, reached through the real ownership checker."""

import socket
import ssl
import threading
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import dns.message
import dns.resolver
import dns.rrset
import trustme
from argus_api import ownership
from argus_worker import network

HOST = "shop.argus-check.com"
ORIGIN = f"https://{HOST}"


class Website:
    def __init__(self) -> None:
        self.pages: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.records = {(HOST, "A"): ["127.0.0.1"]}
        self.requests: list[tuple[str, dict[str, str]]] = []
        self.drip = False  # Send one byte at a time, forever
        self.port = 0

    def page(self, path: str, body: str, status: int = 200, **headers: str) -> None:
        self.pages[path] = (status, {"Content-Type": "text/html"} | headers, body.encode())


@contextmanager
def serve(monkeypatch, certificate_for: str = HOST):
    site, authority, stop = Website(), trustme.CA(), threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            site.requests.append((self.path, dict(self.headers)))
            status, headers, body = site.pages.get(self.path, (404, {}, b""))
            self.send_response(status)
            for name, value in headers.items():
                self.send_header(name, value)
            self.end_headers()
            try:
                while site.drip and not stop.wait(0.1):
                    self.wfile.write(b" ")
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *_args: object) -> None:
            pass

    web = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    web.handle_error = lambda *_: None  # Refused certificates are expected here
    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    authority.issue_cert(certificate_for).configure_cert(tls)
    web.socket = tls.wrap_socket(web.socket, server_side=True, do_handshake_on_connect=False)
    site.port = web.server_port
    names = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    names.bind(("127.0.0.1", 0))
    names.settimeout(0.2)

    def answer() -> None:
        while not stop.is_set():
            try:
                packet, sender = names.recvfrom(4096)
            except OSError:
                continue
            query = dns.message.from_wire(packet)
            question = query.question[0]
            kind = dns.rdatatype.to_text(question.rdtype)
            reply = dns.message.make_response(query)
            if values := site.records.get((question.name.to_text(omit_final_dot=True), kind)):
                reply.answer.append(dns.rrset.from_text(question.name, 0, "IN", kind, *values))
            names.sendto(reply.to_wire(), sender)

    def resolver() -> dns.resolver.Resolver:
        local = dns.resolver.Resolver(configure=False)
        local.nameservers, local.port = ["127.0.0.1"], names.getsockname()[1]
        return local

    def tls_context() -> ssl.SSLContext:
        context = ssl.create_default_context()
        authority.configure_trust(context)
        return context

    really_public = network.is_public
    monkeypatch.setattr(ownership, "PORT", web.server_port)
    monkeypatch.setattr(network, "resolver", resolver)
    monkeypatch.setattr(ownership, "tls_context", tls_context)
    # Only the fixture's own address is excused. Every other private address is still refused.
    monkeypatch.setattr(network, "is_public", lambda a: a == "127.0.0.1" or really_public(a))
    threads = [threading.Thread(target=t, daemon=True) for t in (web.serve_forever, answer)]
    for thread in threads:
        thread.start()
    try:
        yield site
    finally:
        stop.set()
        web.shutdown()
        web.server_close()
        threads[1].join()
        names.close()
