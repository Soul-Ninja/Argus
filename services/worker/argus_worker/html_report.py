"""One HTML file with a run's verdict and evidence. It needs no server, scripts or network."""

import base64
from datetime import datetime
from html import escape
from pathlib import Path

from .records import Outcome

ENDINGS = {
    "finished": "Every planned check ran.",
    "limit_reached": "The run reached its limit, so some pages or checks were left out.",
    "cancelled": "The run was cancelled. Results up to that point are kept.",
    "worker_lost": "The test worker stopped partway. Checks that never ran are blocked, not failed.",
    "runner_error": "The test runner had a problem of its own. This says nothing about the site.",
}
ORDER = [Outcome.FAIL, Outcome.ERROR, Outcome.INCONCLUSIVE, Outcome.BLOCKED, Outcome.PASS]
# Even if escaping ever failed, nothing in the file could run or load.
POLICY = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
STYLE = """
:root{color-scheme:light dark;--line:light-dark(#d5dad7,#3b423f);--soft:light-dark(#56605b,#a9b2ad)}
body{margin:0 auto;max-width:64rem;padding:2rem 1.25rem 4rem;font:1rem/1.5 "Segoe UI",system-ui,sans-serif;
background:light-dark(#f9fbf9,#111614);color:light-dark(#1b211e,#eaeeeb);font-variant-numeric:tabular-nums}
h1,h2,h3{line-height:1.25;margin:0 0 .5rem}h1{font-size:1.75rem}h2{font-size:1.25rem;margin-top:2.5rem}
h3{font-size:1rem;margin-top:1.5rem}p{margin:.5rem 0;max-width:70ch}p,td{overflow-wrap:anywhere}
.soft{color:var(--soft)}table{width:100%;border-collapse:collapse}
th,td{padding:.5rem .75rem .5rem 0;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
.shots{display:flex;flex-wrap:wrap;gap:1.5rem;align-items:start}figure{margin:1rem 0 0;max-width:100%}
img{display:block;max-width:100%;max-height:24rem;border:1px solid var(--line)}
@media print{h2,h3{break-after:avoid}figure,tr{break-inside:avoid}}
"""


class Html(str):
    """Text that is already markup. Everything else is escaped."""


def tag(element: str, *children: object, **attributes: str) -> Html:
    inside = "".join(c if isinstance(c, Html) else escape(str(c)) for c in children)
    names = "".join(f' {key.rstrip("_")}="{escape(value)}"' for key, value in attributes.items())
    return Html(f"<{element}{names}>" + ("" if element in ("img", "meta") else f"{inside}</{element}>"))


def items(name: str, texts: list) -> Html:
    return tag(name, *(tag("li", text) for text in texts))


def table(headings: list[str], rows: list[tuple]) -> Html:
    head = tag("thead", tag("tr", *(tag("th", h, scope="col") for h in headings)))
    return tag("table", head, tag("tbody", *(tag("tr", *(tag("td", cell) for cell in row)) for row in rows)))


def render(run: dict, report: dict, reason: str, folder: Path) -> str:
    score, results = report["score"], {c["case"]["key"]: c for c in report["cases"]}
    body = [
        tag("h1", f"Argus report: {score['verdict']}"),
        tag("p", f"Tested: {run['demo']}. Started {_time(run['created_at'])}. Run {run['id']}.", class_="soft"),
        tag("p", ENDINGS[reason]),
    ]
    if run["parent_id"]:
        body.append(tag("p", f"This is a retest of selected checks from run {run['parent_id']}."))
    overall = "Not scored" if score["overall"] is None else f"{score['overall']:.0f} of 100"
    body.append(
        table(
            ["Score", "Checks passed", "Pages covered", "Checks covered"],
            [(overall + (" (provisional)" if score["provisional"] else ""),
              *(f"{score[k]['count']} of {score[k]['total']}" for k in ("pass_rate", "page_coverage", "case_coverage")))],
        )
    )
    if score["incomplete_reasons"]:
        body += [tag("h2", "Why this is not a full verdict"), items("ul", score["incomplete_reasons"])]
    if report.get("comparison"):
        rows = [(c["change"].capitalize(), _name(results[c["case"]]), f"{c['before']}, then {c['after']}")
                for c in report["comparison"]]
        body += [tag("h2", "Compared with the earlier run"), table(["Change", "Check", "Outcome"], rows)]

    body.append(tag("h2", f"Confirmed problems: {len(report['findings'])}"))
    for finding in report["findings"]:
        affected = [results[key] for key in finding["case_keys"]]
        body += [
            tag("h3", f"{finding['severity'].capitalize()}: {finding['severity_reason']}"),
            tag("p", finding["symptom"]),
            tag("p", "Affected: " + "; ".join(_name(r) for r in affected)),
            tag("p", "Steps to reproduce:"),
            items("ol", [a["summary"] for a in affected[0]["attempts"][0]["actions"]]),
            tag("div", *(_shot(r, folder) for r in affected), class_="shots"),
        ]

    if code := report.get("code"):
        body += [
            tag("h2", "Likely code locations"),
            tag("p", f"Guessed from file names in {code['name']} at commit {code['commit'] or 'unknown'}. "
                     "The browser did not confirm them, and the site may run a different version."),
            table(["Page", "File"], [(p["page"], p["file"]) for p in code["pages"]]),
        ]
        if code["problem"]:
            body.append(tag("p", code["problem"]))
        for key, text in (("missing", "In the repository, but not on the site"),
                          ("unmatched", "On the site, but not in the repository")):
            if code[key]:
                body.append(tag("p", f"{text}: {', '.join(code[key])}"))

    ordered = sorted(report["cases"], key=lambda c: ORDER.index(c["outcome"]))
    inventory = report["inventory"]
    pages = [(p["url"], p["status"].replace("_", " "), p["reason"] or "") for p in inventory["pages"]]
    pages += [(url, "skipped", why) for url, why in inventory["skipped"].items()]
    pages += [(route, "unresolved", "No concrete address was found") for route in inventory["templates"]]
    body += [
        tag("h2", "All checks"),
        table(["Outcome", "Check", "Details"], [(c["outcome"].capitalize(), _name(c), c["reason"]) for c in ordered]),
        tag("h2", "Pages"),
        table(["Page", "Result", "Reason"], pages),
        tag("p", "Results cover only the pages found in this run. Form entries are covered in screenshots.", class_="soft"),
    ]
    head = tag(
        "head",
        tag("meta", charset="utf-8"),
        Html(f'<meta http-equiv="Content-Security-Policy" content="{escape(POLICY)}">'),
        tag("meta", name="viewport", content="width=device-width"),
        tag("title", f"Argus report: {score['verdict']}"),
        tag("style", Html(STYLE)),
    )
    return "<!doctype html>\n" + tag("html", head, tag("body", *body), lang="en")


def _time(moment: datetime) -> str:
    return f"{moment:%Y-%m-%d %H:%M %Z}"


def _name(result: dict) -> str:
    case = result["case"]
    return f"{case['expected']['check']}, {case['page']} on {case['viewport']}"


def _shot(result: dict, folder: Path) -> Html:
    name = result["attempts"][0]["screenshot"]
    if not name or not (folder / name).is_file():
        return Html("")
    data = base64.b64encode((folder / name).read_bytes()).decode()
    place = f"{result['case']['page']} on {result['case']['viewport']}"
    return tag("figure", tag("img", src=f"data:image/png;base64,{data}", alt=f"{place} when the check failed"),
               tag("figcaption", place, class_="soft"))
