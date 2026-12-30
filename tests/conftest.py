import os
import threading
import time
from uuid import uuid4

import psycopg
import pytest
import uvicorn
from argus_api.main import app
from argus_worker import devdb
from argus_worker.jobs import work_once
from argus_worker.storage import Storage


@pytest.fixture(scope="session")
def database(tmp_path_factory):
    if server := os.environ.get("ARGUS_TEST_SERVER"):
        # A temporary database on a running server is as isolated, and quicker than a new cluster.
        name = f"argus_test_{uuid4().hex}"
        with psycopg.connect(server, autocommit=True) as db:
            db.execute(f"create database {name}")
            try:
                yield server.rsplit("/", 1)[0] + f"/{name}"
            finally:
                db.execute(f"drop database {name} with (force)")
        return
    data = tmp_path_factory.mktemp("db")
    try:
        yield devdb.start(data)
    finally:
        devdb.stop(data)


@pytest.fixture
def storage(database, tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", database)
    monkeypatch.setenv("ARTIFACT_ROOT", str(tmp_path))
    with Storage(database) as storage:
        with storage._transaction() as db:
            db.execute("truncate sessions, runs, events, artifacts, origins")
        yield storage


@pytest.fixture
def api_url(storage):
    """The API behind a real server."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=0, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        assert thread.is_alive()
        time.sleep(0.05)
    yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    server.should_exit = True
    thread.join(10)


@pytest.fixture
def worker(storage, tmp_path):
    """Call it to have one queued run executed in the background."""
    threads = []

    def start():
        thread = threading.Thread(target=work_once, args=(storage, tmp_path))
        thread.start()
        threads.append(thread)

    yield start
    for thread in threads:
        thread.join(60)
