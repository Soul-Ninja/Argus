"""Read-only access to the repositories a visitor chose, through a GitHub App. Optional.

The visitor signs in once so GitHub can say which repositories they may read. That token is not
kept. Later reads use a token made for one repository, limited to reading, which is not kept either.
"""

import hashlib
import hmac
import os
import time
from pathlib import Path
from urllib.parse import quote, urlencode

import httpx2
import jwt
from argus_worker.routes import find_routes

WEB, API = "https://github.com", "https://api.github.com"
SETTINGS = ("GITHUB_APP_CLIENT_ID", "GITHUB_APP_CLIENT_SECRET", "GITHUB_APP_PRIVATE_KEY_FILE", "GITHUB_APP_SLUG")
MAX_PAGES = 10
transport: httpx2.BaseTransport | None = None  # Tests replace GitHub here


class GitHubError(Exception):
    """GitHub refused or did not answer. The message is safe to show."""


def configured() -> bool:
    return all(os.environ.get(name, "").strip() for name in SETTINGS)


def _setting(name: str) -> str:
    return os.environ[name].strip()  # A pasted value easily brings a space along


def install_url() -> str:
    return f"{WEB}/apps/{quote(_setting('GITHUB_APP_SLUG'))}/installations/new"


def authorize_url(state: str) -> str:
    challenge = jwt.utils.base64url_encode(hashlib.sha256(_verifier(state).encode()).digest()).decode()
    return f"{WEB}/login/oauth/authorize?" + urlencode({
        "client_id": _setting("GITHUB_APP_CLIENT_ID"), "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })


def _verifier(state: str) -> str:
    return hmac.new(_setting("GITHUB_APP_CLIENT_SECRET").encode(), state.encode(), "sha256").hexdigest()


def _call(method: str, url: str, token: str | None = None, **options) -> dict:
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10", "User-Agent": "Argus"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        with httpx2.Client(timeout=10, transport=transport) as client:
            response = client.request(method, url, headers=headers, **options)
        if response.status_code in (404, 409, 422):
            raise LookupError
        response.raise_for_status()
        return response.json()
    except (httpx2.HTTPError, ValueError):
        raise GitHubError("GitHub didn't answer as expected. Try again later") from None


def readable_repositories(code: str, state: str) -> dict[str, int]:
    """The repositories this person can read among those they gave to the app."""
    try:
        token = _call("POST", f"{WEB}/login/oauth/access_token", data={
            "client_id": _setting("GITHUB_APP_CLIENT_ID"), "client_secret": _setting("GITHUB_APP_CLIENT_SECRET"),
            "code": code, "code_verifier": _verifier(state),
        }).get("access_token")
        if not token:
            raise GitHubError("GitHub did not accept the sign-in. Try connecting again")
        found: dict[str, int] = {}
        for installation in _pages("/user/installations", "installations", token):
            path = f"/user/installations/{int(installation['id'])}/repositories"
            found |= {r["full_name"]: installation["id"] for r in _pages(path, "repositories", token)}
        return found
    except (LookupError, TypeError):
        raise GitHubError("GitHub didn't answer as expected. Try again later") from None


def _pages(path: str, key: str, token: str) -> list[dict]:
    items: list[dict] = []
    for page in range(1, MAX_PAGES + 1):
        batch = _call("GET", f"{API}{path}", token, params={"per_page": 100, "page": page})[key]
        items += batch
        if len(batch) < 100:
            break
    return items


def snapshot(name: str, installation: int, ref: str, folder: str) -> dict:
    """Pin a commit and list its routes. Raises LookupError when the branch or commit does not exist."""
    now = int(time.time())
    key = Path(_setting("GITHUB_APP_PRIVATE_KEY_FILE")).read_text(encoding="utf-8")
    app = jwt.encode({"iat": now - 60, "exp": now + 300, "iss": _setting("GITHUB_APP_CLIENT_ID")}, key, "RS256")
    try:
        token = _call("POST", f"{API}/app/installations/{installation}/access_tokens", app, json={
            "repositories": [name.split("/")[1]], "permissions": {"contents": "read", "metadata": "read"},
        })["token"]
    except LookupError:
        raise GitHubError("Argus may no longer read this repository. Check the app's access on GitHub") from None
    commit = _call("GET", f"{API}/repos/{name}/commits/{quote(ref, safe='')}", token)
    try:
        tree = _call("GET", f"{API}/repos/{name}/git/trees/{commit['commit']['tree']['sha']}", token,
                     params={"recursive": "1"})
    except LookupError:
        raise GitHubError("Argus could not list this repository's files") from None
    problem, routes = None, []
    try:
        routes = find_routes((f["path"] for f in tree["tree"] if f["type"] == "blob"), folder)
    except ValueError as error:
        problem = str(error)
    if tree["truncated"]:
        problem = problem or "The repository is too large to list completely, so some routes may be missing"
    return {"commit": commit["sha"], "routes": routes, "problem": problem}
