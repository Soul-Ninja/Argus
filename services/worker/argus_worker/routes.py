"""Work out a Next.js site's addresses from its repository's file names. No file is ever opened."""

import re
from collections.abc import Iterable, Sequence

from .policy import is_template

CONFIG = re.compile(r"(?:(.+)/)?next\.config\.(?:js|mjs|cjs|ts|mts)")
PAGE = re.compile(r"(?:src/)?(?:app/(?P<app>(?:.+/)?)page|pages/(?P<pages>.+))\.(?:tsx|ts|jsx|js|mdx|md)")
SEGMENT = re.compile(r"[\w.~-]+|\[[\w-]+\]|\[\.{3}[\w-]+\]|\[\[\.{3}[\w-]+\]\]")
MAX_ROUTES = 200


def find_routes(files: Iterable[str], folder: str = "") -> list[dict[str, str]]:
    """Each route and the file behind it. Raises ValueError with a message to show."""
    files = list(files)
    apps = sorted(m[1] or "" for m in map(CONFIG.fullmatch, files) if m)
    if folder not in apps:
        if folder or len(apps) != 1:
            names = ", ".join(app or "the top folder" for app in apps[:10])
            raise ValueError(f"Choose the folder of one Next.js app: {names}" if apps else "No Next.js app was found")
        [folder] = apps
    root = f"{folder}/" if folder else ""
    routes: dict[str, str] = {}
    for file in sorted(files):
        match = PAGE.fullmatch(file.removeprefix(root)) if file.startswith(root) else None
        if match and (route := _route(match)) and len(routes) < MAX_ROUTES:
            routes.setdefault(route, file)
    return [{"route": route, "file": file} for route, file in routes.items()]


def _route(match: re.Match) -> str | None:
    if match["pages"]:
        parts = match["pages"].split("/")
        if parts[0] in ("api", "_app", "_document", "_error", "404", "500"):
            return None
        parts = parts[:-1] if parts[-1] == "index" else parts
    else:
        parts = (match["app"] or "").split("/")[:-1]
        # Private folders have no address, and an intercepting route shares one with the page it covers.
        if any(p.startswith(("_", "(.")) for p in parts):
            return None
        parts = [p for p in parts if not re.fullmatch(r"\(.+\)|@.+", p)]  # Groups and slots add nothing
    return "/" + "/".join(parts) if all(SEGMENT.fullmatch(p) for p in parts) else None


def match_route(page: str, routes: Sequence[str]) -> str | None:
    """The most specific route that would serve a page."""
    path = page.split("?")[0].split("#")[0]

    def pattern(route: str) -> str:
        parts = []
        for part in route.split("/")[1:]:
            parts.append(r"(?:/.+)?" if part.startswith("[[") else "/.+" if part.startswith("[...")
                         else "/[^/]+" if part.startswith("[") else "/" + re.escape(part))
        return "".join(parts)

    def rank(route: str) -> list[int]:
        return [3 if p.startswith("[[") else 2 if p.startswith("[...") else 1 if p.startswith("[") else 0
                for p in route.split("/")]

    fits = [r for r in routes if re.fullmatch(pattern(r), "" if path == "/" and r != "/" else path)]
    return min(fits, key=rank, default=None)


def locate(repository: dict, report: dict) -> dict:
    """Where the code behind each page probably is. Kept apart from what the browser observed."""
    files = {r["route"]: r["file"] for r in repository["routes"]}
    pages, unmatched, missing = [], [], []
    for page in report["inventory"]["pages"]:
        route = match_route(page["url"], list(files))
        if page["status"] == "not_deployed":
            missing.append(page["url"])
        elif route:
            pages.append({"page": page["url"], "route": route, "file": files[route]})
        elif files and page["status"] in ("loaded", "selected"):
            unmatched.append(page["url"])
    return {k: repository[k] for k in ("name", "commit", "problem")} | {
        "pages": pages, "unmatched": unmatched, "missing": missing}


def unvisited_patterns(routes: Sequence[str], pages: Iterable[str]) -> list[str]:
    """Route patterns that no page of the run stands for."""
    seen = {match_route(page, routes) for page in pages}
    return [r for r in routes if is_template(r) and r not in seen]
