"""Check that a visitor controls a website. The site is untrusted, and so is its DNS.

Every connection goes to an address that was just checked to be public, with no second lookup in
between. A check sends no cookies or credentials, never leaves the origin and has a hard time limit.
"""

import http.client
import ipaddress
import re
import socket
import ssl
import threading
import time
from html.parser import HTMLParser
from typing import Literal
from urllib.parse import urljoin, urlsplit

import certifi
import dns.exception
import dns.resolver
import idna

Method = Literal["meta", "dns", "file"]
META_NAME = "argus-verification"
DNS_LABEL = "_argus-challenge"
FILE_PATH = "/.well-known/argus-verification.txt"
PORT = 443
SECONDS = 10
MAX_PAGE = 512 * 1024
MAX_FILE = 1024
MAX_REDIRECTS = 3
LOCAL_SUFFIXES = ("localhost", "local", "internal", "test", "invalid", "example", "onion", "home.arpa")
# Ranges that can carry a private IPv4 address inside a public-looking IPv6 one.
TUNNELS = [ipaddress.ip_network(n) for n in ("2001::/23", "2002::/16")]
GLOBAL_IPV6 = ipaddress.ip_network("2000::/3")
HEAD_TAGS = {"html", "head", "meta", "title", "link", "script", "style", "base", "noscript", "template"}
OPAQUE_TAGS = {"title", "script", "style", "noscript", "template"}


class NotVerified(Exception):
    """The proof was not found. The message is safe to show."""


def normalize(address: str) -> str:
    """The HTTPS origin of an address someone typed. Raises ValueError with a message to show."""
    address = address.strip()
    if "://" not in address:
        address = f"https://{address}"
    if re.search(r"[\s\\\x00-\x1f\x7f]", address):
        raise ValueError("Enter a website address such as https://shop.example.com")
    try:
        parts = urlsplit(address)
        host, port = parts.hostname or "", parts.port
    except ValueError:
        raise ValueError("Enter a website address such as https://shop.example.com") from None
    if parts.scheme != "https":
        raise ValueError("Only https:// websites can be verified")
    if parts.username is not None or parts.password is not None:
        raise ValueError("Remove the user name and password from the address")
    if port not in (None, 443):
        raise ValueError("Only websites on the standard HTTPS port can be verified")
    try:
        host = idna.encode(host.removesuffix("."), uts46=True).decode().lower()
    except idna.IDNAError:
        host = ""
    # A last label with a digit first is an IP address in one of its many spellings, never a real domain.
    if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z][a-z0-9-]*", host):
        raise ValueError("Enter a public domain name, not an IP address or a local name")
    if host.endswith(tuple(f".{suffix}" for suffix in LOCAL_SUFFIXES)):
        raise ValueError("Enter a public domain name, not an IP address or a local name")
    return f"https://{host}"


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast:
        return False
    return ip.version == 4 or (ip in GLOBAL_IPV6 and not any(ip in tunnel for tunnel in TUNNELS))


def resolver() -> dns.resolver.Resolver:
    return dns.resolver.Resolver()


def tls_context() -> ssl.SSLContext:
    # Not the system store: on Windows, Python sees only the roots this computer happened to need before.
    return ssl.create_default_context(cafile=certifi.where())


def verify(origin: str, token: str, method: Method) -> None:
    """Return when the proof is in place, otherwise raise NotVerified."""
    deadline = time.monotonic() + SECONDS
    host = urlsplit(origin).hostname
    addresses = _public_addresses(host, deadline)  # Checked for DNS proofs too: a private site can't be tested
    if method == "dns":
        found = _txt(f"{DNS_LABEL}.{host}", deadline)
        if f"{META_NAME}={token}" not in found:
            raise NotVerified(
                "The DNS record has a different value" if found
                else "The DNS record wasn't found. New records can take a while to appear"
            )
    elif method == "file":
        status, _headers, body = _get(host, addresses, FILE_PATH, MAX_FILE, deadline)
        if status != 200:
            raise NotVerified(f"The file wasn't found. The site answered with status {status}")
        if body.decode("utf-8-sig", "replace").strip() != token:
            raise NotVerified("The file has different content")
    else:
        found = _MetaTags.read(_home_page(origin, host, addresses, deadline))
        if token not in found:
            raise NotVerified(
                "The meta tag has a different value" if found
                else "The meta tag wasn't found in the head of the home page"
            )


def _left(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise NotVerified("The site took too long to answer")
    return left


def _public_addresses(host: str, deadline: float) -> list[str]:
    addresses: list[str] = []
    for kind in ("A", "AAAA"):
        try:
            answer = resolver().resolve(f"{host}.", kind, lifetime=min(5, _left(deadline)), search=False)
            addresses += [record.address for record in answer]
        except dns.exception.DNSException:
            continue
    # One message for both, so a check can't be used to learn which internal names exist.
    if not addresses or not all(is_public(address) for address in addresses):
        raise NotVerified("No public website was found at this address")
    return addresses


def _txt(name: str, deadline: float) -> list[str]:
    try:
        answer = resolver().resolve(f"{name}.", "TXT", lifetime=min(5, _left(deadline)), search=False)
    except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
        return []
    except dns.exception.DNSException:
        raise NotVerified("The site's DNS didn't answer. Try again in a moment") from None
    return [b"".join(record.strings).decode("utf-8", "replace").strip() for record in answer]


class _PinnedConnection(http.client.HTTPSConnection):
    """Connects to a checked address, while TLS still has to prove the site's own name."""

    def __init__(self, host: str, address: str, deadline: float):
        self._tls = tls_context()
        super().__init__(host, PORT, timeout=min(5, _left(deadline)), context=self._tls)
        self._address, self._deadline, self._watchdog = address, deadline, None

    def connect(self) -> None:
        raw = socket.create_connection((self._address, PORT), self.timeout)
        try:
            self.sock = self._tls.wrap_socket(raw, server_hostname=self.host, do_handshake_on_connect=False)
        except BaseException:
            raw.close()
            raise
        # A socket timeout restarts with every byte, so a site that trickles data needs a hard stop.
        self._watchdog = threading.Timer(_left(self._deadline), _cut, [self.sock])
        self._watchdog.daemon = True
        self._watchdog.start()
        self.sock.do_handshake()

    def finish(self) -> None:
        # Not in close(), which http.client calls before the body has been read.
        if self._watchdog:
            self._watchdog.cancel()
        self.close()


def _cut(sock: socket.socket) -> None:
    try:
        socket.socket.shutdown(sock, socket.SHUT_RDWR)
    except OSError:
        pass  # Already closed


def _get(
    host: str, addresses: list[str], path: str, limit: int, deadline: float
) -> tuple[int, http.client.HTTPMessage, bytes]:
    """One request with no redirects. Reads at most `limit` bytes of the body."""
    for address in addresses[:4]:
        connection = _PinnedConnection(host, address, deadline)
        try:
            connection.request("GET", path, headers={"User-Agent": "Argus-Verification", "Connection": "close"})
            response = connection.getresponse()
            body = response.read(limit)
            _left(deadline)  # The hard stop can look like a short body
            return response.status, response.headers, body
        except ssl.SSLCertVerificationError:
            raise NotVerified("The site's HTTPS certificate isn't valid") from None
        except (OSError, http.client.HTTPException, ValueError):
            _left(deadline)  # Out of time, or try the next address
        finally:
            connection.finish()
    raise NotVerified("The site didn't answer")


def _home_page(origin: str, host: str, addresses: list[str], deadline: float) -> str:
    url = f"{origin}/"
    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        status, headers, body = _get(host, addresses, path, MAX_PAGE, deadline)
        if status in (301, 302, 303, 307, 308):
            try:
                url = urljoin(url, headers.get("Location", ""))
                same = normalize(url) == origin
            except ValueError:
                same = False
            if not same:
                raise NotVerified("The home page redirects to another address. Verify that address instead")
            continue
        if status != 200:
            raise NotVerified(f"The home page answered with status {status}")
        if headers.get_content_type() != "text/html":
            raise NotVerified("The home page isn't an HTML page")
        return body.decode("utf-8", "replace")
    raise NotVerified("The home page redirects too many times")


class _MetaTags(HTMLParser):
    """Reads tags from the head only, because visitors' own content can appear in the body."""

    def __init__(self) -> None:
        super().__init__()
        self.values: list[str] = []
        self._inside: str | None = None
        self._done = False

    @classmethod
    def read(cls, page: str) -> list[str]:
        parser = cls()
        parser.feed(page)
        return parser.values

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._done or self._inside:
            return
        if tag not in HEAD_TAGS:
            self._done = True  # Browsers open the body here, with or without a body tag
        elif tag in OPAQUE_TAGS:
            self._inside = tag
        elif tag == "meta":
            # The first of a repeated attribute counts, as in browsers
            values = dict(reversed(attrs))
            if (values.get("name") or "").lower() == META_NAME:
                self.values.append((values.get("content") or "").strip())

    def handle_endtag(self, tag: str) -> None:
        if tag == self._inside:
            self._inside = None
        elif not self._inside and tag in ("head", "body", "html"):
            self._done = True

    def handle_data(self, data: str) -> None:
        if not self._inside and data.strip("\ufeff \t\r\n\f"):
            self._done = True
