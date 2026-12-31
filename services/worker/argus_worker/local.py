"""Test a website that runs on this machine, such as a build started in GitHub Actions.

The owner may list what should happen in a small JSON file. The format is in docs/DEVELOPMENT.md.
"""

import argparse
import json
import os
import time
import traceback
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit

from .html_report import Html, items, render, tag
from .planner import Target
from .policy import canonical
from .records import Case, Category, Click, Fill, Goto, Outcome, Severity, Visible
from .run import Limits, Run, explore

HOSTS = ("127.0.0.1", "localhost")
VIEWPORTS = ("desktop", "mobile")
SECONDS = 1200
SEE_MS = 5000
MAX_EXPECTATIONS = 50
MAX_LISTED = 50
REFUSED = ("Argus refused these requests, so pages may have looked different from what visitors see. "
           "The settings asset_hosts, apis and allow_page_writes can let them through. "
           "If one does not matter, such as analytics, list its host in ignore_hosts.")


class SettingsError(ValueError):
    """The owner's file has a mistake. The message says where."""


@dataclass(frozen=True)
class Settings:
    target: Target
    asset_hosts: list[str]  # Other hosts that pages load files from
    apis: list[str]  # Other servers on this machine that pages call
    page_writes: bool  # Pages may also send data by themselves
    ignore_hosts: list[str]  # Refused, but results do not depend on them, such as analytics


def read_settings(text: str, base_url: str) -> Settings:
    try:
        settings = json.loads(text)
    except ValueError as error:
        raise SettingsError(f"This is not valid JSON: {error}") from None
    _shape(settings, "The file", {}, {"expect": list, "asset_hosts": list, "apis": list, "allow_page_writes": bool,
                                    "ignore_hosts": list})
    apis = [_local_address(api) for api in settings.get("apis", [])]
    for name, host in ((n, h) for n in ("asset_hosts", "ignore_hosts") for h in settings.get(n, [])):
        if not isinstance(host, str) or not host or urlsplit(f"//{host}").netloc != host or urlsplit(f"//{host}").hostname != host:
            raise SettingsError(f"{name} takes lowercase host names such as cdn.example.com, not {host!r}")
    expect = settings.get("expect", [])
    if len(expect) > MAX_EXPECTATIONS:
        raise SettingsError(f"Only {MAX_EXPECTATIONS} expectations can be listed")
    cases = [case for number, item in enumerate(expect, 1) for case in _cases(item, f"Expectation {number}", base_url)]
    if len({c.key for c in cases}) != len(cases):
        raise SettingsError("Two expectations have the same name")
    return Settings(Target(journeys=tuple(cases)), settings.get("asset_hosts", []), apis,
                    settings.get("allow_page_writes", False), settings.get("ignore_hosts", []))


def _local_address(text: object) -> str:
    try:
        parts = urlsplit(text)
        if (parts.scheme != "http" or parts.hostname not in HOSTS or parts.path not in ("", "/") or parts.query
                or parts.fragment or parts.username is not None or parts.port == 0):
            raise ValueError
    except (ValueError, AttributeError, TypeError):
        raise SettingsError(f"{text!r} must be a server on this machine, such as http://127.0.0.1:3000") from None
    return f"http://{parts.netloc}"


def _shape(value: object, where: str, required: dict[str, type], optional: dict[str, type]) -> None:
    if not isinstance(value, dict):
        raise SettingsError(f"{where} must be a JSON object")
    known = required | optional
    if unknown := sorted(set(value) - set(known)):
        raise SettingsError(f"{where} has an unknown setting: {unknown[0]}")
    if missing := [name for name in required if name not in value]:
        raise SettingsError(f"{where} needs {missing[0]}")
    for name, kind in known.items():
        if name in value and (not isinstance(value[name], kind) or (kind is str and not value[name].strip())):
            raise SettingsError(f"{where}: {name} must be {({list: 'a list', str: 'a text', bool: 'true or false'})[kind]}")


def _cases(item: object, where: str, base_url: str) -> list[Case]:
    _shape(item, where, {"name": str, "open": str, "see": str}, {"steps": list, "on": list})
    try:
        if not item["open"].startswith("/") or item["open"].startswith("//"):
            raise ValueError
        page = canonical(item["open"], base_url)
    except ValueError:
        raise SettingsError(f"{where}: open must be a page of the site, such as /search") from None
    viewports = item.get("on", list(VIEWPORTS))
    if not viewports or any(v not in VIEWPORTS for v in viewports):
        raise SettingsError(f"{where}: on can list desktop and mobile")
    steps = tuple(_step(step, f"{where}, step {n}") for n, step in enumerate(item.get("steps", []), 1))
    return [
        Case(
            key=f"expect:{item['name'].strip()}:{viewport}",
            page=page,
            viewport=viewport,
            category=Category.FUNCTIONALITY,
            preconditions=(),
            steps=(Goto(item["open"]), *steps),
            expected=Visible("text", item["see"].strip(), SEE_MS, "The owner's settings"),
            severity=Severity.MAJOR,
            severity_reason=f"The owner expects: {item['name'].strip()}",
            writes=True,  # Listing the steps is the owner's approval, and only for this machine
        )
        for viewport in dict.fromkeys(viewports)
    ]


def _step(step: object, where: str) -> Click | Fill:
    if isinstance(step, dict) and "fill" in step:
        _shape(step, where, {"fill": str, "with": str}, {})
        return Fill(step["fill"], step["with"])
    _shape(step, where, {"click": str}, {"role": str})
    if step.get("role", "button") not in ("button", "link", "tab", "checkbox", "radio", "menuitem"):
        raise SettingsError(f"{where}: role can be button, link, tab, checkbox, radio or menuitem")
    return Click(step.get("role", "button"), step["click"])


def wait_until_up(url: str, seconds: float) -> bool:
    """Any answer will do, even an error page. The run says what is wrong with it."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    deadline = time.monotonic() + seconds
    while True:
        try:
            opener.open(url, timeout=5).close()
            return True
        except urllib.error.HTTPError:
            return True
        except OSError:
            if time.monotonic() > deadline:
                return False
            time.sleep(0.5)


def verdict(run: Run) -> tuple[int, str]:
    """0 when nothing is wrong, 1 for confirmed problems, 2 when what matters could not be checked."""
    if run.findings:
        return 1, f"Argus confirmed {len(run.findings)} problem{'s' if len(run.findings) > 1 else ''}"
    if unchecked := [r for r in run.results if r.case.key in run.scope.required_journeys and r.outcome is not Outcome.PASS]:
        return 2, f"Argus could not check {len(unchecked)} of the things you expect"
    if not run.score.pass_rate.total:
        return 2, "Argus could not check anything"
    unclear = sum(r.outcome is not Outcome.PASS for r in run.results)
    left_out = f", but {unclear} check{'s' if unclear > 1 else ''} gave no clear result" if unclear else ""
    return 0, "Argus found no problems in what it checked" + left_out


def _line(text: str) -> str:
    # One line each: page text must not start a new block here or a command in the GitHub log.
    return " ".join(text.split())


def refused(run: Run) -> list[str]:
    """Requests Argus did not let through. Pages may have looked different without them."""
    return sorted({_line(b) for r in run.results for a in r.attempts for b in a.blocked_requests})


def summarize(run: Run, headline: str) -> str:
    """HTML for GitHub's summary page. It holds no blank lines, so page text is never read as Markdown."""
    score = run.score
    unclear = [r for r in run.results if r.outcome not in (Outcome.PASS, Outcome.FAIL)]
    parts = [
        tag("h2", headline),
        tag("p", f"Verdict: {score.verdict}. {score.pass_rate.count} of {score.pass_rate.total} checks passed "
                 f"on {len(run.scope.pages)} pages."),
    ]
    if run.findings:
        parts += [tag("h3", "Problems"), items("ul", [_line(f"{f.severity.capitalize()}: {f.symptom} "
                  f"({', '.join(f.case_keys[:3])}{' and more' if len(f.case_keys) > 3 else ''})") for f in run.findings[:MAX_LISTED]])]
    if unclear:
        parts += [tag("h3", "Not checked"), items("ul", [_line(f"{r.case.key}: {r.reason}") for r in unclear[:MAX_LISTED]])]
    if blocked := refused(run):
        parts += [tag("h3", "Refused requests"), tag("p", REFUSED), items("ul", blocked[:MAX_LISTED])]
    if score.incomplete_reasons:
        parts += [tag("h3", "Why this is not a full verdict"), items("ul", [_line(r) for r in score.incomplete_reasons])]
    return "".join(Html(p) for p in parts) + "\n"


def main(argv: list[str] | None = None) -> int:
    try:
        return _main(argv)
    except Exception:
        traceback.print_exc()
        print("Argus itself failed. This says nothing about the site")
        return 3  # Python's own exit code for a crash is 1, which here means a confirmed problem


def _main(argv: list[str] | None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("url", help="where the site runs, such as http://127.0.0.1:3000")
    parser.add_argument("--settings", type=Path, help="a JSON file that lists what should happen")
    parser.add_argument("--out", type=Path, default=Path("artifacts/local"), help="an empty folder for the report")
    parser.add_argument("--page-targets", type=int, default=Limits.page_targets, help="page and viewport pairs to visit")
    parser.add_argument("--wait", type=float, default=60, help="seconds to wait for the site to answer")
    args = parser.parse_args(argv)

    try:
        base_url = _local_address(args.url)
    except SettingsError as error:
        parser.error(str(error))
    try:
        text = args.settings.read_text(encoding="utf-8-sig") if args.settings else "{}"
        settings = read_settings(text, base_url)
    except (OSError, UnicodeDecodeError, SettingsError) as error:
        parser.error(f"{args.settings}: {error}")
    if args.out.exists() and any(args.out.iterdir()):
        parser.error(f"{args.out} is not empty")
    for address in (base_url, *settings.apis):
        if not wait_until_up(address, args.wait):
            print(f"Nothing answered at {address} within {args.wait:.0f} seconds")
            return 2

    started = datetime.now(UTC)
    args.out.mkdir(parents=True, exist_ok=True)
    limits = Limits(page_targets=args.page_targets, seconds=SECONDS)
    run = explore(base_url, lambda: None, settings.target, args.out, limits=limits,
                  asset_hosts=settings.asset_hosts, apis=settings.apis, page_writes=settings.page_writes,
                  ignore_hosts=settings.ignore_hosts)
    code, headline = verdict(run)
    about = {"id": f"{started:%Y%m%dT%H%M%SZ}", "demo": base_url, "created_at": started, "parent_id": None}
    report = {"run_id": about["id"], "site": base_url} | run.as_dict()
    (args.out / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    ending = "limit_reached" if run.interrupted else "finished"
    (args.out / "report.html").write_text(render(about, report, ending, args.out), encoding="utf-8")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as file:
            file.write(summarize(run, headline))

    print(f"{headline}. Verdict: {run.score.verdict}")
    for finding in run.findings:
        print(f"- {finding.severity}: {_line(finding.symptom)}")
    for result in run.results:
        if result.outcome not in (Outcome.PASS, Outcome.FAIL):
            print(f"- not checked: {_line(result.case.key)}: {_line(result.reason)}")
    if blocked := refused(run):
        print(REFUSED)
        for request in blocked[:MAX_LISTED]:
            print(f"- refused: {request}")
    print(f"Report: {args.out / 'report.html'}")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
