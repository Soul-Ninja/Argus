"""Runs, leases, events and artifact records in PostgreSQL.

A worker may write to a run only while its lease token is current, so a worker that stalls
and wakes up after its run was taken away cannot change the result.
"""

import hashlib
import secrets
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

MIGRATIONS = Path(__file__).parent / "migrations"
ACTIVE = ["discovering", "testing", "reporting"]
FINAL = {"completed", "failed"}
LEASE_SECONDS = 30
KEEP_DAYS = 7
MAX_ACTIVE_PER_SESSION = 2
MAX_DAILY_PER_SESSION = 50
MAX_SESSIONS_PER_VISITOR = 20  # A day. People behind one address share these three, so they are roomier
MAX_ACTIVE_PER_VISITOR = 4
MAX_DAILY_PER_VISITOR = 100
MAX_QUEUED = 20
MAX_DAILY = 500  # Everyone together, which bounds the disk space that evidence can take
MAX_ORIGINS_PER_SESSION = 10
CHALLENGE_HOURS = 72
CHECK_SECONDS = 5
ORIGIN = "*, expires_at <= now() as expired"  # Judged by one clock, the database's
CONTENT_TYPES = {".png": "image/png", ".json": "application/json", ".html": "text/html; charset=utf-8",
                 ".ts": "text/plain; charset=utf-8"}


class LostLease(Exception):
    """This worker no longer owns the run."""


class Conflict(Exception):
    """The request contradicts an earlier one."""


class QuotaExceeded(Exception):
    """Too many runs, websites or checks."""


class Storage:
    def __init__(self, url: str, *, max_size: int = 10):
        self._pool = ConnectionPool(
            url, min_size=1, max_size=max_size, open=False, kwargs={"row_factory": dict_row}
        )

    def __enter__(self) -> "Storage":
        self._pool.open(wait=True, timeout=10)
        try:
            self._migrate()
        except BaseException:
            self._pool.close()
            raise
        return self

    def __exit__(self, *_exc: object) -> None:
        self._pool.close()

    @contextmanager
    def _transaction(self):
        with self._pool.connection() as connection:
            yield connection

    def _migrate(self) -> None:
        with self._transaction() as db:
            db.execute("select pg_advisory_xact_lock(727001)")  # The API and worker may start together
            db.execute("create table if not exists migrations (name text primary key)")
            done = {row["name"] for row in db.execute("select name from migrations")}
            for path in sorted(MIGRATIONS.glob("*.sql")):
                if path.name not in done:
                    db.execute(path.read_text(encoding="utf-8"))
                    db.execute("insert into migrations values (%s)", [path.name])

    # Sessions

    def create_session(self, visitor: bytes) -> str:
        token = secrets.token_urlsafe(32)
        with self._transaction() as db:
            _lock_visitor(db, visitor)
            started = db.execute(
                "select count(*) as n from sessions where visitor = %s and created_at > now() - interval '1 day'",
                [visitor],
            ).fetchone()["n"]
            if started >= MAX_SESSIONS_PER_VISITOR:
                raise QuotaExceeded("Too many sessions were started from this network today. Try again tomorrow")
            db.execute(
                """insert into sessions (token_hash, visitor, expires_at)
                   values (%s, %s, now() + make_interval(days => %s))""",
                [_hash(token), visitor, KEEP_DAYS],
            )
        return token

    def find_session(self, token: str) -> UUID | None:
        with self._transaction() as db:
            row = db.execute(
                "select id from sessions where token_hash = %s and expires_at > now()", [_hash(token)]
            ).fetchone()
        return row and row["id"]

    # GitHub

    def start_github(self, session_id: UUID) -> str:
        """A single-use value that ties GitHub's answer to the browser that asked."""
        state = secrets.token_urlsafe(32)
        with self._transaction() as db:
            db.execute(
                """update sessions set github_state = %s, github_state_until = now() + interval '15 minutes'
                   where id = %s""",
                [_hash(state), session_id],
            )
        return state

    def finish_github(self, session_id: UUID, state: str) -> bool:
        with self._transaction() as db:
            return db.execute(
                """update sessions set github_state = null
                   where id = %s and github_state = %s and github_state_until > now() returning id""",
                [session_id, _hash(state)],
            ).fetchone() is not None

    def set_repositories(self, session_id: UUID, repositories: dict[str, int] | None) -> None:
        """Remember what may be read. None disconnects and forgets everything read before."""
        with self._transaction() as db:
            db.execute(
                "update sessions set github_repositories = %s where id = %s",
                [None if repositories is None else Jsonb(repositories), session_id],
            )
            if repositories is None:
                db.execute(
                    "update runs set repository = null, report = report - 'code' where session_id = %s", [session_id])

    def repositories(self, session_id: UUID) -> dict[str, int] | None:
        with self._transaction() as db:
            return db.execute(
                "select github_repositories as r from sessions where id = %s", [session_id]).fetchone()["r"]

    # Websites and proof that the visitor controls them

    def add_origin(self, session_id: UUID, origin: str) -> dict:
        """Issue a challenge. A current one is returned unchanged, and an expired one is replaced."""
        with self._transaction() as db:
            db.execute("select 1 from sessions where id = %s for update", [session_id])
            others = db.execute(
                "select count(*) as n from origins where session_id = %s and origin <> %s", [session_id, origin]
            ).fetchone()["n"]
            if others >= MAX_ORIGINS_PER_SESSION:
                raise QuotaExceeded(f"Only {MAX_ORIGINS_PER_SESSION} websites can be kept. Remove one first")
            db.execute(
                """insert into origins (session_id, origin, token, expires_at)
                   values (%s, %s, %s, now() + make_interval(hours => %s))
                   on conflict (session_id, origin) do update
                   set token = excluded.token, created_at = now(), expires_at = excluded.expires_at
                   where origins.verified_at is null and origins.expires_at <= now()""",
                [session_id, origin, secrets.token_urlsafe(32), CHALLENGE_HOURS],
            )
            return db.execute(
                f"select {ORIGIN} from origins where session_id = %s and origin = %s", [session_id, origin]
            ).fetchone()

    def list_origins(self, session_id: UUID) -> list[dict]:
        with self._transaction() as db:
            return db.execute(
                f"select {ORIGIN} from origins where session_id = %s order by created_at desc, id", [session_id]
            ).fetchall()

    def get_origin(self, origin_id: UUID, session_id: UUID) -> dict | None:
        with self._transaction() as db:
            return db.execute(
                f"select {ORIGIN} from origins where id = %s and session_id = %s", [origin_id, session_id]
            ).fetchone()

    def remove_origin(self, origin_id: UUID) -> None:
        with self._transaction() as db:
            db.execute("delete from origins where id = %s", [origin_id])

    def allow_origin_check(self, session_id: UUID) -> None:
        """Space out a session's checks, so they can't be used to flood a website."""
        with self._transaction() as db:
            allowed = db.execute(
                """update sessions set origin_checked_at = now()
                   where id = %s and (origin_checked_at is null
                                      or origin_checked_at <= now() - make_interval(secs => %s))
                   returning id""",
                [session_id, CHECK_SECONDS],
            ).fetchone()
        if allowed is None:
            raise QuotaExceeded("Wait a few seconds before checking again")

    def verify_origin(self, origin_id: UUID, token: str, method: str) -> dict | None:
        """Bind the origin, unless its challenge expired, changed or was removed during the check."""
        with self._transaction() as db:
            return db.execute(
                f"""update origins set verified_at = now(), method = %s
                   where id = %s and token = %s and verified_at is null and expires_at > now() returning {ORIGIN}""",
                [method, origin_id, token],
            ).fetchone()

    # Requests from the owner

    def create_run(
        self,
        session_id: UUID,
        demo: str,
        page_targets: int,
        *,
        key: str | None = None,
        parent_id: UUID | None = None,
        case_keys: list[str] | None = None,
        asset_hosts: list[str] | None = None,
        repository: dict | None = None,
    ) -> dict:
        asset_hosts = asset_hosts or []
        with self._transaction() as db:
            visitor = db.execute(
                "select visitor from sessions where id = %s for update", [session_id]).fetchone()["visitor"]
            if key:
                run = db.execute(
                    "select * from runs where session_id = %s and idempotency_key = %s", [session_id, key]
                ).fetchone()
                if run:
                    if (run["demo"], run["page_targets"], run["parent_id"], run["case_keys"], run["asset_hosts"]) != (
                        demo, page_targets, parent_id, case_keys, asset_hosts
                    ):
                        raise Conflict("This idempotency key was used for a different request")
                    return run
            _lock_visitor(db, visitor)
            counts = db.execute(
                """select count(*) filter (where session_id = %(session)s and finished_at is null) as active,
                          count(*) filter (where session_id = %(session)s and recent) as daily,
                          count(*) filter (where visitor = %(visitor)s and finished_at is null) as visitor_active,
                          count(*) filter (where visitor = %(visitor)s and recent) as visitor_daily,
                          count(*) filter (where status = 'queued') as queued,
                          count(*) filter (where recent) as everyone
                   from (select runs.*, visitor, runs.created_at > now() - interval '1 day' as recent
                         from runs join sessions on sessions.id = session_id
                         where finished_at is null or runs.created_at > now() - interval '1 day') as runs""",
                {"session": session_id, "visitor": visitor},
            ).fetchone()
            if counts["active"] >= MAX_ACTIVE_PER_SESSION:
                raise QuotaExceeded(f"Only {MAX_ACTIVE_PER_SESSION} runs can be active at once")
            if counts["visitor_active"] >= MAX_ACTIVE_PER_VISITOR:
                raise QuotaExceeded("Too many runs are active from this network. Wait for one to finish")
            if counts["daily"] >= MAX_DAILY_PER_SESSION or counts["visitor_daily"] >= MAX_DAILY_PER_VISITOR:
                raise QuotaExceeded("The daily run limit was reached")
            if counts["everyone"] >= MAX_DAILY:
                raise QuotaExceeded("Argus has reached its limit for today. Try again tomorrow")
            if counts["queued"] >= MAX_QUEUED:
                raise QuotaExceeded("The queue is full. Try again later")
            run = db.execute(
                """insert into runs (session_id, demo, page_targets, idempotency_key, parent_id, case_keys, asset_hosts, repository)
                   values (%s, %s, %s, %s, %s, %s, %s, %s) returning *""",
                [session_id, demo, page_targets, key, parent_id, case_keys, asset_hosts,
                 Jsonb(repository) if repository else None],
            ).fetchone()
            _append(db, run["id"], "run.queued", {})
            return run

    def get_run(self, run_id: UUID, session_id: UUID | None = None) -> dict | None:
        """With a session, a run that belongs to someone else looks the same as a missing one."""
        with self._transaction() as db:
            return db.execute(
                "select * from runs where id = %s and (%s::uuid is null or session_id = %s)",
                [run_id, session_id, session_id],
            ).fetchone()

    def list_runs(self, session_id: UUID, limit: int = 50) -> list[dict]:
        """Newest first. A report stored while a run is active is only a fallback, so it is left out."""
        with self._transaction() as db:
            return db.execute(
                """select id, parent_id, demo, page_targets, status, completion_reason, cancel_requested,
                          created_at, started_at, finished_at,
                          case when finished_at is not null then report->'score'->>'verdict' end as verdict,
                          case when finished_at is not null
                               then (report->'score'->>'overall')::float8 end as score
                   from runs where session_id = %s order by created_at desc, id limit %s""",
                [session_id, limit],
            ).fetchall()

    def cancel(self, run_id: UUID) -> None:
        with self._transaction() as db:
            run = db.execute("select * from runs where id = %s for update", [run_id]).fetchone()
            if run["finished_at"] or run["cancel_requested"]:
                return
            db.execute("update runs set cancel_requested = true where id = %s", [run_id])
            _append(db, run_id, "run.cancel_requested", {})
            if run["status"] == "queued":
                _finish(db, run_id, None, "cancelled")

    def events_after(self, run_id: UUID, sequence: int) -> tuple[list[dict], bool]:
        """Events in order, and whether the run is over and these are the last ones."""
        with self._transaction() as db:
            # Read the status first: the final event commits together with the final status.
            status = db.execute("select status from runs where id = %s", [run_id]).fetchone()["status"]
            events = db.execute(
                "select * from events where run_id = %s and sequence > %s order by sequence limit 500",
                [run_id, sequence],
            ).fetchall()
        return events, status in FINAL and len(events) < 500

    def artifacts(self, run_id: UUID, name: str | None = None) -> list[dict]:
        with self._transaction() as db:
            return db.execute(
                """select * from artifacts where run_id = %s and expires_at > now()
                   and (%s::text is null or name = %s) order by name""",
                [run_id, name, name],
            ).fetchall()

    def revoke_evidence(self, run_id: UUID) -> None:
        """Expire a finished run's artifacts now and drop what its cases observed."""
        with self._transaction() as db:
            run = db.execute("select finished_at from runs where id = %s for update", [run_id]).fetchone()
            if run["finished_at"] is None:
                raise Conflict("Evidence can be deleted once the run has ended")
            db.execute("update artifacts set expires_at = now() where run_id = %s and expires_at > now()", [run_id])
            _drop_attempts(db, "id = %s", run_id)

    def drop_expired_attempts(self) -> None:
        """Forget what the cases of old runs observed, whether or not their files are still there."""
        with self._transaction() as db:
            _drop_attempts(db, "finished_at <= now() - make_interval(days => %s)", KEEP_DAYS)

    def forget_artifacts(self, run_id: UUID) -> None:
        with self._transaction() as db:
            db.execute("delete from artifacts where run_id = %s", [run_id])

    # Work, guarded by the lease

    def claim(self) -> dict | None:
        with self._transaction() as db:
            run = db.execute(
                """update runs set status = 'discovering', started_at = now(), lease_token = %s,
                          lease_until = now() + make_interval(secs => %s)
                   where id = (select id from runs where status = 'queued'
                               order by created_at limit 1 for update skip locked)
                   returning *""",
                [uuid4(), LEASE_SECONDS],
            ).fetchone()
            if run:
                _append(db, run["id"], "run.started", {})
            return run

    def renew(self, run_id: UUID, token: UUID) -> bool:
        """Extend the lease and return whether the owner asked to cancel."""
        with self._transaction() as db:
            row = db.execute(
                """update runs set lease_until = now() + make_interval(secs => %s)
                   where id = %s and lease_token = %s returning cancel_requested""",
                [LEASE_SECONDS, run_id, token],
            ).fetchone()
        if row is None:
            raise LostLease
        return row["cancel_requested"]

    def emit(self, run_id: UUID, token: UUID, kind: str, payload: dict, status: str | None = None) -> None:
        with self._owned(run_id, token) as db:
            if status:
                db.execute("update runs set status = %s where id = %s", [status, run_id])
            _append(db, run_id, kind, payload)

    def checkpoint(self, run_id: UUID, token: UUID, report: dict) -> None:
        with self._owned(run_id, token) as db:
            db.execute("update runs set report = %s where id = %s", [Jsonb(report), run_id])

    def add_artifacts(self, run_id: UUID, token: UUID, folder: Path) -> None:
        with self._owned(run_id, token) as db:
            _add_artifacts(db, run_id, folder)

    def finish(self, run_id: UUID, token: UUID, report: dict | None, reason: str) -> None:
        with self._owned(run_id, token) as db:
            _finish(db, run_id, report, reason)

    def take_expired(self) -> dict | None:
        """Take over a run whose worker vanished. Its work is reported, never replayed."""
        with self._transaction() as db:
            return db.execute(
                """update runs set lease_token = %s, lease_until = now() + make_interval(secs => %s)
                   where id = (select id from runs where status = any(%s) and lease_until < now()
                               limit 1 for update skip locked)
                   returning *""",
                [uuid4(), LEASE_SECONDS, ACTIVE],
            ).fetchone()

    def expired_artifacts(self) -> list[dict]:
        with self._transaction() as db:
            return db.execute("select run_id, name from artifacts where expires_at <= now()").fetchall()

    def forget_artifact(self, run_id: UUID, name: str) -> None:
        with self._transaction() as db:
            db.execute("delete from artifacts where run_id = %s and name = %s", [run_id, name])

    @contextmanager
    def _owned(self, run_id: UUID, token: UUID):
        with self._transaction() as db:
            row = db.execute(
                "select 1 from runs where id = %s and lease_token = %s and finished_at is null for update",
                [run_id, token],
            ).fetchone()
            if row is None:
                raise LostLease
            yield db


def _hash(token: str) -> bytes:
    return hashlib.sha256(token.encode()).digest()


def _lock_visitor(db: Connection, visitor: bytes | None) -> None:
    # Requests sent at once from one address are counted one after another.
    if visitor:
        db.execute("select pg_advisory_xact_lock(727002, %s)", [int.from_bytes(visitor[:4], signed=True)])


def _append(db: Connection, run_id: UUID, kind: str, payload: dict) -> None:
    # Updating the run row serializes writers, so sequences have no gaps or duplicates.
    row = db.execute(
        "update runs set last_sequence = last_sequence + 1 where id = %s returning last_sequence", [run_id]
    ).fetchone()
    db.execute(
        "insert into events (run_id, sequence, kind, payload) values (%s, %s, %s, %s)",
        [run_id, row["last_sequence"], kind, Jsonb(payload)],
    )


def _drop_attempts(db: Connection, which: str, value: object) -> None:
    # Outcomes and the inventory stay, so a run can still be read and retested.
    db.execute(
        f"""update runs set report = jsonb_set(report, '{{cases}}', (
                select jsonb_agg(item || '{{"attempts": []}}' order by position)
                from jsonb_array_elements(report->'cases') with ordinality as cases (item, position)))
            where {which} and jsonb_path_exists(report, '$.cases[*].attempts[*]')""",
        [value],
    )


def _finish(db: Connection, run_id: UUID, report: dict | None, reason: str) -> None:
    status = "completed" if report else "failed"
    db.execute(
        """update runs set status = %s, completion_reason = %s, report = %s, finished_at = now(),
                  lease_token = null, lease_until = null where id = %s""",
        [status, reason, Jsonb(report) if report else None, run_id],
    )
    verdict = report["score"]["verdict"] if report else None
    _append(db, run_id, "run.finished", {"status": status, "reason": reason, "verdict": verdict})


def _add_artifacts(db: Connection, run_id: UUID, folder: Path) -> None:
    known = {r["name"] for r in db.execute("select name from artifacts where run_id = %s", [run_id])}
    for path in folder.rglob("*"):
        name = path.relative_to(folder).as_posix()
        if name in known or path.suffix not in CONTENT_TYPES or not path.is_file():
            continue
        content = path.read_bytes()
        db.execute(
            """insert into artifacts (run_id, name, content_type, size, sha256, expires_at)
               values (%s, %s, %s, %s, %s, now() + make_interval(days => %s))""",
            [run_id, name, CONTENT_TYPES[path.suffix], len(content),
             hashlib.sha256(content).hexdigest(), KEEP_DAYS],
        )
