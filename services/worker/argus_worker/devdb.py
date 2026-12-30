"""A private PostgreSQL for local development, separate from any installed server.

It uses the PostgreSQL programs already on this machine, listens on loopback only and keeps
its data and generated password in the ignored `.data` directory.
"""

import argparse
import os
import secrets
import shutil
import socket
import subprocess
from pathlib import Path

DATA = Path(__file__).resolve().parents[3] / ".data"


def database_url() -> str:
    if url := os.environ.get("DATABASE_URL"):
        return url
    try:
        return (DATA / "database-url").read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        raise SystemExit("Set DATABASE_URL, or run `uv run argus-db start`") from None


def program(name: str) -> str:
    if found := shutil.which(name):
        return found
    installed = Path(os.environ.get("PROGRAMFILES", "/nonexistent"), "PostgreSQL").glob(f"*/bin/{name}.exe")
    if newest := max(installed, key=lambda p: float(p.parts[-3]), default=None):
        return str(newest)
    raise SystemExit(f"{name} was not found. Install PostgreSQL, or set DATABASE_URL")


def _run(*command: str | Path) -> int:
    # Output goes to files or nowhere: a started server would keep inherited pipes open.
    return subprocess.run(
        [str(c) for c in command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    ).returncode


def start(data: Path) -> str:
    """Create the cluster if needed, start it and return its URL."""
    cluster, saved = data / "postgres", data / "database-url"
    if not saved.exists():
        data.mkdir(parents=True, exist_ok=True)
        password, password_file = secrets.token_urlsafe(24), data / "password"
        password_file.write_text(password, encoding="utf-8")
        try:
            if _run(program("initdb"), "-D", cluster, "-U", "argus", "-E", "UTF8", "--locale=C",
                    "--auth=scram-sha-256", f"--pwfile={password_file}"):
                raise SystemExit(f"initdb failed for {cluster}")
        finally:
            password_file.unlink()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        with (cluster / "postgresql.conf").open("a", encoding="utf-8") as config:
            config.write(f"\nlisten_addresses = '127.0.0.1'\nport = {port}\nunix_socket_directories = ''\n")
        saved.write_text(f"postgresql://argus:{password}@127.0.0.1:{port}/postgres", encoding="utf-8")
    if _run(program("pg_ctl"), "status", "-D", cluster):
        if _run(program("pg_ctl"), "start", "-w", "-D", cluster, "-l", data / "postgres.log"):
            raise SystemExit(f"PostgreSQL did not start. See {data / 'postgres.log'}")
    return saved.read_text(encoding="utf-8").strip()


def stop(data: Path) -> None:
    _run(program("pg_ctl"), "stop", "-w", "-m", "fast", "-D", data / "postgres")


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage the private development database")
    parser.add_argument("action", choices=["start", "stop"])
    if parser.parse_args().action == "start":
        start(DATA)
        print("The development database is running")
    else:
        stop(DATA)
        print("The development database is stopped")


if __name__ == "__main__":
    main()
