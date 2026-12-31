"""The HTTP API. It records requests and serves results; only the worker runs a browser."""

import asyncio
import hmac
import ipaddress
import secrets
import threading
from collections import Counter
from collections.abc import AsyncIterable, AsyncIterator, Iterator
from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import UUID

from argus_worker.devdb import database_url
from argus_worker.jobs import artifact_root, compare, delete_evidence
from argus_worker.records import Outcome
from argus_worker.storage import FINAL, KEEP_DAYS, Conflict, QuotaExceeded, Storage
from fastapi import APIRouter, Cookie, Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, ConfigDict, Field

from . import github, ownership

COOKIE = "argus_session"
POLL_SECONDS = 0.5
checks = threading.BoundedSemaphore(4)  # Slow websites must not use up the threads that serve everyone
MAX_STREAMS_PER_SESSION, MAX_STREAMS = 10, 200  # Each open stream reads the database twice a second
streams: Counter[UUID] = Counter()
# shortcut: limits per address start afresh when the API restarts and differ between processes.
# Share this key through a setting once more than one API process runs.
visitor_key = secrets.token_bytes(32)
Demo = Literal["repaired", "checkout", "catalog", "overflow", "shipping"]
CaseKey = Annotated[str, Field(min_length=1, max_length=500)]


def get_storage() -> Iterator[Storage]:
    with Storage(database_url()) as storage:
        yield storage


StorageDep = Annotated[Storage, Depends(get_storage, scope="lifespan")]


def get_session(storage: StorageDep, argus_session: Annotated[str | None, Cookie()] = None) -> UUID:
    session = storage.find_session(argus_session) if argus_session else None
    if session is None:
        raise HTTPException(401, "Start a session first")
    return session


SessionDep = Annotated[UUID, Depends(get_session)]


def get_owned_run(run_id: UUID, session: SessionDep, storage: StorageDep) -> dict:
    run = storage.get_run(run_id, session)
    if run is None:
        raise HTTPException(404, "Run not found")
    return run


RunDep = Annotated[dict, Depends(get_owned_run)]


def get_visitor(request: Request) -> bytes:
    """Who counts as one visitor: an IPv4 address, or the IPv6 network that one customer gets."""
    host = request.client.host if request.client else ""
    try:
        address = ipaddress.ip_address(host)
        if address.version == 6:
            mapped = address.ipv4_mapped
            host = str(mapped or ipaddress.ip_network((int(address), 64), strict=False))
    except ValueError:
        pass  # Not a network address, as in tests
    return hmac.digest(visitor_key, host.encode(), "sha256")


async def limit_streams(session: SessionDep) -> AsyncIterator[None]:
    if streams[session] >= MAX_STREAMS_PER_SESSION or streams.total() >= MAX_STREAMS:
        raise HTTPException(429, "Too many live views are open. Close one and reload")
    streams[session] += 1
    try:
        yield
    finally:
        streams[session] -= 1
        if not streams[session]:
            del streams[session]


IdempotencyKey = Annotated[str | None, Header(min_length=1, max_length=200)]


def get_owned_origin(origin_id: UUID, session: SessionDep, storage: StorageDep) -> dict:
    origin = storage.get_origin(origin_id, session)
    if origin is None:
        raise HTTPException(404, "Website not found")
    return origin


OriginDep = Annotated[dict, Depends(get_owned_origin)]


class RunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    demo: Demo
    page_targets: int = Field(50, ge=1, le=50)


class RepositoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=200, description="One of the connected repositories, as owner/name")
    ref: str = Field("HEAD", pattern=r"^[\w][\w./-]{0,199}$", description="A branch, tag or commit")
    folder: str = Field("", max_length=200, description="Where the Next.js app is, if the repository has several")


class GitHubView(BaseModel):
    configured: bool
    connected: bool
    repositories: list[str]
    install_url: str | None


class SignIn(BaseModel):
    url: str


class SiteRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    page_targets: int = Field(50, ge=1, le=50)
    asset_hosts: list[Annotated[str, Field(max_length=500)]] = Field(
        [], max_length=10, description="Other hosts the site loads images, styles, fonts, scripts or data from"
    )
    repository: RepositoryRequest | None = None


class RetestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    case_keys: list[CaseKey] = Field(min_length=1, max_length=200)
    demo: Demo | None = Field(None, description="The build to test. Defaults to the parent's build")


class OriginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    address: str = Field(min_length=1, max_length=500)


class VerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: ownership.Method


class Proof(BaseModel):
    """What to publish. Any one of these is enough."""

    meta_tag: str
    dns_name: str
    dns_value: str
    file_url: str
    file_content: str


class OriginView(BaseModel):
    id: UUID
    origin: str
    status: Literal["pending", "expired", "verified"]
    method: ownership.Method | None
    verified_at: datetime | None
    expires_at: datetime
    proof: Proof | None = Field(description="Present while the challenge is pending")


class Count(BaseModel):
    count: int
    total: int
    percent: float | None


class Finding(BaseModel):
    symptom: str
    severity: str
    severity_reason: str
    case_keys: list[str]


class Change(BaseModel):
    case: str
    before: Outcome | None
    after: Outcome | None
    change: Literal["resolved", "persistent", "new", "unchanged", "unverified"]


class CodeLocation(BaseModel):
    page: str
    route: str
    file: str


class Code(BaseModel):
    """Guesses from file names. Nothing here was confirmed by the browser."""

    name: str
    commit: str | None
    problem: str | None
    pages: list[CodeLocation]
    missing: list[str] = Field(description="In the repository, but not on the site")
    unmatched: list[str] = Field(description="On the site, but not in the repository")


class Summary(BaseModel):
    verdict: str
    score: float | None
    provisional: bool
    incomplete_reasons: list[str]
    outcomes: dict[Outcome, int]
    page_coverage: Count
    case_coverage: Count
    pass_rate: Count
    pages: dict[str, int]
    findings: list[Finding]
    comparison: list[Change] | None = None
    code: Code | None = None


class RunState(BaseModel):
    id: UUID
    parent_id: UUID | None
    demo: str = Field(description="A demo store's name, or the origin of a website")
    page_targets: int
    status: str
    completion_reason: str | None
    cancel_requested: bool
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None


class RunView(RunState):
    summary: Summary | None = None


class RunListItem(RunState):
    verdict: str | None
    score: float | None


class ArtifactView(BaseModel):
    name: str
    content_type: str
    size: int
    sha256: str
    expires_at: datetime


class EventView(BaseModel):
    run_id: UUID
    sequence: int
    kind: str
    timestamp: datetime
    payload: dict


def view(run: dict) -> RunView:
    summary = None
    # While a run is active its stored report is only a fallback for a lost worker.
    if run["status"] in FINAL and (report := run["report"]):
        score = report["score"]
        pages: dict[str, int] = {}
        for page in report["inventory"]["pages"]:
            pages[page["status"]] = pages.get(page["status"], 0) + 1
        summary = Summary(
            **{k: score[k] for k in ("verdict", "provisional", "incomplete_reasons", "outcomes",
                                     "page_coverage", "case_coverage", "pass_rate")},
            score=score["overall"],
            pages=pages,
            findings=report["findings"],
            comparison=report.get("comparison"),
            code=report.get("code"),
        )
    return RunView(**{k: run[k] for k in RunView.model_fields if k != "summary"}, summary=summary)


def read_repository(wanted: RepositoryRequest | None, connected: dict[str, int] | None) -> dict | None:
    """A failure at GitHub is noted in the report. The website is tested either way."""
    if wanted is None:
        return None
    if not connected or wanted.name not in connected:
        raise HTTPException(409, "Connect this repository first")
    try:
        found = github.snapshot(wanted.name, connected[wanted.name], wanted.ref, wanted.folder.strip("/"))
    except LookupError:
        raise HTTPException(422, "This branch or commit was not found in the repository") from None
    except github.GitHubError as error:
        found = {"commit": None, "routes": [], "problem": str(error)}
    return {"name": wanted.name} | found


def origin_view(row: dict) -> OriginView:
    status = "verified" if row["verified_at"] else "expired" if row["expired"] else "pending"
    record = f"{ownership.META_NAME}={row['token']}"
    proof = Proof(
        meta_tag=f'<meta name="{ownership.META_NAME}" content="{row["token"]}">',
        dns_name=f"{ownership.DNS_LABEL}.{row['origin'].removeprefix('https://')}",
        dns_value=record,
        file_url=row["origin"] + ownership.FILE_PATH,
        file_content=row["token"],
    )
    return OriginView(
        **{k: row[k] for k in ("id", "origin", "method", "verified_at", "expires_at")},
        status=status,
        proof=proof if status == "pending" else None,
    )


router = APIRouter(prefix="/v1")


@router.post("/session", status_code=204)
def start_session(
    request: Request,
    response: Response,
    storage: StorageDep,
    visitor: Annotated[bytes, Depends(get_visitor)],
    argus_session: Annotated[str | None, Cookie()] = None,
) -> None:
    """Give this browser a private demo session. An existing one is kept."""
    if argus_session and storage.find_session(argus_session):
        return
    response.set_cookie(
        COOKIE,
        storage.create_session(visitor),
        max_age=KEEP_DAYS * 86400,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https",
    )


@router.get("/github")
def read_github(session: SessionDep, storage: StorageDep) -> GitHubView:
    repositories, configured = storage.repositories(session), github.configured()
    return GitHubView(
        configured=configured,
        connected=repositories is not None,
        repositories=sorted(repositories or {}),
        install_url=github.install_url() if configured else None,
    )


@router.post("/github/connect")
def connect_github(session: SessionDep, storage: StorageDep) -> SignIn:
    """Where to send the browser to sign in. Connecting again refreshes the repositories."""
    if not github.configured():
        raise HTTPException(503, "GitHub is not set up on this server")
    return SignIn(url=github.authorize_url(storage.start_github(session)))


@router.get("/github/callback", response_class=HTMLResponse)
def github_callback(request: Request) -> HTMLResponse:
    """GitHub sends the browser here. The strict session cookie is missing until our own page moves it on."""
    answer = urlencode({k: request.query_params.get(k, "")[:500] for k in ("code", "state")})
    return HTMLResponse(
        f'<!doctype html><title>Argus</title><meta http-equiv="refresh" content="0;url=/v1/github/finish?{answer}">',
        headers={"Referrer-Policy": "no-referrer", "Cache-Control": "no-store"},
    )


@router.get("/github/finish", response_class=RedirectResponse)
def finish_github(session: SessionDep, storage: StorageDep, state: str, code: str = "") -> RedirectResponse:
    result = "failed"
    if github.configured() and storage.finish_github(session, state) and code:
        try:
            storage.set_repositories(session, github.readable_repositories(code, state))
            result = "connected"
        except github.GitHubError:
            pass
    return RedirectResponse(f"/sites?github={result}", 303, headers={"Referrer-Policy": "no-referrer"})


@router.delete("/github", status_code=204)
def disconnect_github(session: SessionDep, storage: StorageDep) -> None:
    """Forget the repositories and every route list read from them."""
    storage.set_repositories(session, None)


@router.post("/origins")
def add_origin(body: OriginRequest, session: SessionDep, storage: StorageDep) -> OriginView:
    """Issue an ownership challenge. Asking again returns the current one until it expires."""
    try:
        origin = ownership.normalize(body.address)
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return origin_view(storage.add_origin(session, origin))


@router.get("/origins")
def list_origins(session: SessionDep, storage: StorageDep) -> list[OriginView]:
    return [origin_view(row) for row in storage.list_origins(session)]


@router.post("/origins/{origin_id}/verify")
def verify_origin(body: VerifyRequest, origin: OriginDep, storage: StorageDep) -> OriginView:
    """Look for the proof now. A verified website can be tested until this session ends."""
    if origin["verified_at"]:
        return origin_view(origin)
    if origin["expired"]:
        raise HTTPException(409, "This challenge has expired. Get a new one")
    storage.allow_origin_check(origin["session_id"])
    if not checks.acquire(blocking=False):
        raise HTTPException(429, "Too many websites are being checked. Try again in a moment")
    try:
        ownership.verify(origin["origin"], origin["token"], body.method)
    except ownership.NotVerified as error:
        raise HTTPException(409, str(error)) from None
    finally:
        checks.release()
    if verified := storage.verify_origin(origin["id"], origin["token"], body.method):
        return origin_view(verified)
    # Something else changed it during the check. Only another successful check may stand.
    current = storage.get_origin(origin["id"], origin["session_id"])
    if current and current["verified_at"]:
        return origin_view(current)
    raise HTTPException(409, "This challenge changed during the check. Reload and try again")


@router.delete("/origins/{origin_id}", status_code=204)
def remove_origin(origin: OriginDep, storage: StorageDep) -> None:
    storage.remove_origin(origin["id"])


@router.post("/origins/{origin_id}/runs", status_code=202)
def test_origin(
    body: SiteRunRequest, origin: OriginDep, storage: StorageDep, idempotency_key: IdempotencyKey = None
) -> RunView:
    """Test a website that this session has verified."""
    if not origin["verified_at"]:
        raise HTTPException(409, "Verify this website before testing it")
    try:
        hosts = [ownership.normalize(host).removeprefix("https://") for host in body.asset_hosts]
    except ValueError as error:
        raise HTTPException(422, str(error)) from None
    return view(storage.create_run(
        origin["session_id"], origin["origin"], body.page_targets, key=idempotency_key, asset_hosts=hosts,
        repository=read_repository(body.repository, storage.repositories(origin["session_id"]))))


@router.post("/runs", status_code=202)
def create_run(
    body: RunRequest, session: SessionDep, storage: StorageDep, idempotency_key: IdempotencyKey = None
) -> RunView:
    return view(storage.create_run(session, body.demo, body.page_targets, key=idempotency_key))


@router.get("/runs")
def list_runs(session: SessionDep, storage: StorageDep) -> list[RunListItem]:
    """The 50 newest runs of this session."""
    return [RunListItem(**run) for run in storage.list_runs(session)]


@router.get("/runs/{run_id}")
def read_run(run: RunDep) -> RunView:
    return view(run)


@router.post("/runs/{run_id}/cancel", status_code=202)
def cancel_run(run: RunDep, storage: StorageDep) -> RunView:
    storage.cancel(run["id"])
    return view(storage.get_run(run["id"]))


@router.post("/runs/{run_id}/retest", status_code=202)
def retest_run(
    body: RetestRequest, run: RunDep, storage: StorageDep, idempotency_key: IdempotencyKey = None
) -> RunView:
    if run["status"] != "completed":
        raise HTTPException(409, "Only a completed run can be retested")
    known = {case["case"]["key"] for case in run["report"]["cases"]}
    if unknown := sorted(set(body.case_keys) - known):
        raise HTTPException(422, f"Not cases of this run: {', '.join(unknown[:5])}")
    if run["demo"].startswith("https://"):
        if body.demo:
            raise HTTPException(422, "A website can't be retested against a demo store")
        if not any(o["origin"] == run["demo"] and o["verified_at"] for o in storage.list_origins(run["session_id"])):
            raise HTTPException(409, "Verify this website again before testing it")
    child = storage.create_run(
        run["session_id"],
        body.demo or run["demo"],
        run["page_targets"],
        key=idempotency_key,
        parent_id=run["id"],
        case_keys=list(dict.fromkeys(body.case_keys)),
        asset_hosts=run["asset_hosts"],
        repository=run["repository"],
    )
    return view(child)


@router.get("/runs/{run_id}/comparison")
def compare_runs(run: RunDep, storage: StorageDep, earlier: UUID) -> list[Change]:
    """What changed since an earlier full run that had the same scope."""
    before = storage.get_run(earlier, run["session_id"])
    if before is None:
        raise HTTPException(404, "Run not found")
    if run["status"] != "completed" or before["status"] != "completed":
        raise HTTPException(409, "Only completed runs can be compared")
    if run["parent_id"] or before["parent_id"]:
        raise HTTPException(409, "A retest covers only selected checks, so it can't be compared with other runs")
    if run["demo"] != before["demo"] and any(r["demo"].startswith("https://") for r in (run, before)):
        raise HTTPException(409, "A website can only be compared with its own runs")
    if run["page_targets"] != before["page_targets"]:
        raise HTTPException(409, "These runs were asked to cover different amounts of the store")
    if before["created_at"] >= run["created_at"]:
        raise HTTPException(409, "Choose a run that started before this one")
    return [Change(**change) for change in compare(before["report"], run["report"], include_missing=True)]


@router.get("/runs/{run_id}/events", response_class=EventSourceResponse, dependencies=[Depends(limit_streams)])
async def stream_events(
    run: RunDep, storage: StorageDep, last_event_id: Annotated[int, Header(ge=0)] = 0
) -> AsyncIterable[ServerSentEvent]:
    """Replay events after Last-Event-ID, then follow the run until it ends."""
    sequence = last_event_id
    while True:
        events, last = await run_in_threadpool(storage.events_after, run["id"], sequence)
        for event in events:
            sequence = event["sequence"]
            data = EventView(timestamp=event["created_at"], **{k: event[k] for k in ("run_id", "sequence", "kind", "payload")})
            yield ServerSentEvent(data=data, event=event["kind"], id=str(sequence))
        if last:
            return
        await asyncio.sleep(POLL_SECONDS)


@router.get("/runs/{run_id}/artifacts")
def list_artifacts(run: RunDep, storage: StorageDep) -> list[ArtifactView]:
    return [ArtifactView(**{k: a[k] for k in ArtifactView.model_fields}) for a in storage.artifacts(run["id"])]


@router.delete("/runs/{run_id}/artifacts", status_code=204)
def delete_artifacts(run: RunDep, storage: StorageDep) -> None:
    """Delete a finished run's evidence for good. Its verdict and findings stay."""
    delete_evidence(storage, artifact_root(), run["id"])


@router.get("/runs/{run_id}/artifacts/{name:path}", response_class=FileResponse)
def download_artifact(name: str, run: RunDep, storage: StorageDep) -> FileResponse:
    # Only a name already recorded for this run reaches the file system.
    found = storage.artifacts(run["id"], name)
    path = artifact_root() / str(run["id"]) / name
    if not found or not path.is_file():
        raise HTTPException(404, "Artifact not found")
    return FileResponse(
        path,
        media_type=found[0]["content_type"],
        filename=path.name,
        headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"},
    )


app = FastAPI(title="Argus", version="0.1.0", max_body_size=65536)
app.include_router(router)


@app.exception_handler(Conflict)
def conflict(_request: Request, error: Conflict) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 409)


@app.exception_handler(QuotaExceeded)
def quota_exceeded(_request: Request, error: QuotaExceeded) -> JSONResponse:
    return JSONResponse({"detail": str(error)}, 429)


@app.get("/health")
def health(storage: StorageDep) -> dict[str, str]:
    storage.find_session("")
    return {"status": "ok"}
