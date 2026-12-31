"""Rules enforced outside the planner. A planner proposes; this module decides."""

import re
from collections.abc import Collection
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlencode, urljoin, urlsplit

TRACKING = re.compile(r"utm_\w+|gclid|fbclid|msclkid")
TEMPLATE = re.compile(r":\w+|\{\w+\}|<\w+>|\[{1,2}(?:\.{3})?\w+\]{1,2}")
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
ASSETS = {"stylesheet", "script", "image", "font", "media", "fetch", "xhr"}  # Never pages or frames


class PolicyError(Exception):
    """A proposed action was refused."""


@dataclass(frozen=True)
class Control:
    id: str  # "<revision>.<index>", valid only for the observation that issued it
    index: int
    name: str
    expanded: bool | None


@dataclass(frozen=True)
class Observation:
    revision: int
    page: str
    controls: tuple[Control, ...]
    links: tuple[str, ...]


@dataclass(frozen=True)
class Press:
    control_id: str


def origin(url: str) -> tuple[str, str, int | None]:
    parts = urlsplit(url)
    port = parts.port or {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, (parts.hostname or "").lower(), port


def canonical(href: str, base_url: str) -> str:
    """Name a page by path, meaningful query and hash route. Raises ValueError when out of scope."""
    url = urljoin(base_url, href)
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ValueError("Not a web page")
    if origin(url) != origin(base_url):
        raise ValueError("Outside the approved origin")
    path = parts.path.rstrip("/") or "/"
    query = urlencode(
        [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.fullmatch(k)]
    )
    fragment = f"#{parts.fragment}" if parts.fragment.startswith(("/", "!/")) else ""
    return path + (f"?{query}" if query else "") + fragment


def is_template(page: str) -> bool:
    return any(TEMPLATE.fullmatch(part) for part in unquote(page.split("?")[0]).split("/"))


def request_violation(
    url: str, method: str, base_url: str, writes: bool, kind: str = "document",
    asset_hosts: Collection[str] = (), apis: Collection[str] = (),
) -> str | None:
    """Why the browser may not send this request, or None."""
    if urlsplit(url).scheme in ("data", "blob", "about"):
        return None
    if origin(url) != origin(base_url) and not (kind in ASSETS and origin(url) in map(origin, apis)):
        scheme, host, port = origin(url)
        if (scheme, port) == ("https", 443) and host in asset_hosts and kind in ASSETS and method in SAFE_METHODS:
            return None
        return "outside the approved origin"
    if method not in SAFE_METHODS and not writes:
        return "writes are not approved"
    return None


def check_press(action: object, observation: Observation) -> Control:
    """During discovery only controls that reveal content may be pressed."""
    if not isinstance(action, Press):
        raise PolicyError(f"Unsupported action {type(action).__name__}")
    control = next((c for c in observation.controls if c.id == action.control_id), None)
    if control is None:
        raise PolicyError(f"Stale or unknown control {action.control_id}")
    if control.expanded is not False:
        raise PolicyError(f'"{control.name}" is not a closed menu or disclosure')
    return control
