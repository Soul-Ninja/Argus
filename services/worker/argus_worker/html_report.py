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
POLICY = "default-src 'none'; img-src data:; font-src data:; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
STYLE = """
:root{color-scheme:light dark;--paper:light-dark(#fff,#17151f);--ink:light-dark(#17151f,#f4f2fb);
--line:light-dark(#dcd8e6,#3f3b52);--soft:light-dark(#55516a,#bab5cd);
--fail:light-dark(#c9301c,#ff8a78);--pass:light-dark(#08754f,#4fd6a5);--unsure:light-dark(#8a5a00,#ffc42e)}
*{box-sizing:border-box}body{margin:0;font:1.0625rem/1.55 "Segoe UI",system-ui,sans-serif;background:var(--paper);
color:var(--ink);font-variant-numeric:tabular-nums}::selection{background:#ffc42e;color:#17151f}
header,main{padding:2rem max(1.25rem,calc(50vw - 34rem))}main{padding-bottom:5rem}
header{--tint:light-dark(#fff3cc,#4a3a10);background:linear-gradient(var(--tint),var(--paper))}
header[data-verdict="Release blocked"]{--tint:light-dark(#ffcfc8,#5a211a)}
header[data-verdict="Passed within scope"]{--tint:light-dark(#c9f5e0,#0d4a36)}
header>svg{display:block;width:4.5rem;margin-bottom:1.25rem}
h1,h2{font-family:Gasoek,"Arial Black",sans-serif;font-weight:400;line-height:1.05;text-wrap:balance}
h1{margin:0 0 1rem;font-size:clamp(2.25rem,6vw,4rem)}h2{margin:3.5rem 0 1rem;font-size:clamp(1.625rem,3.6vw,2.25rem)}
h3{margin:0 0 .5rem;font-size:1.25rem;line-height:1.3}p{margin:.5rem 0;max-width:70ch}p,td{overflow-wrap:anywhere}
.soft{color:var(--soft)}dl{display:flex;flex-wrap:wrap;gap:1rem 3rem;margin:1.75rem 0 0}dt{color:var(--soft)}
dd{margin:0;font-size:1.5rem;font-weight:700}
article{padding:1.5rem;border:2.5px solid var(--ink);border-radius:20px 24px 18px 26px/24px 18px 26px 20px}
article+article{margin-top:1.5rem}.wide{overflow-x:auto}table{width:100%;border-collapse:collapse}
th,td{padding:.625rem 1rem .625rem 0;text-align:left;vertical-align:top;border-bottom:1px solid var(--line)}
thead th{border-bottom:2.5px solid var(--ink)}.outcome{font-weight:700;white-space:nowrap}
.outcome::before{content:"";display:inline-block;width:.75em;height:.75em;margin-right:.5em;border:.2em solid;border-radius:50%}
.fail{color:var(--fail)}.fail::before{background:currentColor}.pass{color:var(--pass)}
.error,.inconclusive,.blocked{color:var(--unsure)}.blocked::before,.error::before{border-radius:0}
.shots{display:flex;flex-wrap:wrap;gap:1.5rem;align-items:start}figure{margin:1rem 0 0;max-width:100%}
img{display:block;max-width:100%;max-height:26rem;border:2.5px solid light-dark(#17151f,#6d6885);border-radius:14px}
figcaption{margin-top:.375rem}
@media print{h2,h3{break-after:avoid}figure,tr{break-inside:avoid}}
"""


FONT = base64.b64encode((Path(__file__).parent / "fonts" / "gasoek.woff2").read_bytes()).decode()
EYE = """<svg viewBox="0 0 64 64" aria-hidden="true"><circle cx="32" cy="32" r="27" fill="#fff" stroke="#17151f" stroke-width="8"/>
<circle cx="36" cy="35" r="14" fill="#17151f"/><circle cx="41" cy="29" r="4.5" fill="#fff"/></svg>"""


class Html(str):
    """Text that is already markup. Everything else is escaped."""


def tag(element: str, *children: object, **attributes: str) -> Html:
    inside = "".join(c if isinstance(c, Html) else escape(str(c)) for c in children)
    names = "".join(f' {key.rstrip("_").replace("_", "-")}="{escape(value)}"' for key, value in attributes.items())
    return Html(f"<{element}{names}>" + ("" if element in ("img", "meta") else f"{inside}</{element}>"))


def items(name: str, texts: list) -> Html:
    return tag(name, *(tag("li", text) for text in texts))


def table(headings: list[str], rows: list[tuple]) -> Html:
    head = tag("thead", tag("tr", *(tag("th", h, scope="col") for h in headings)))
    body = tag("tbody", *(tag("tr", *(tag("td", cell) for cell in row)) for row in rows))
    return tag("div", tag("table", head, body), class_="wide", tabindex="0", role="region", aria_label=f"Table of {headings[0].lower()}s")


def render(run: dict, report: dict, reason: str, folder: Path) -> str:
    score, results = report["score"], {c["case"]["key"]: c for c in report["cases"]}
    top = [
        Html(EYE),
        tag("h1", f"Argus report: {score['verdict']}"),
        tag("p", f"Tested: {run['demo']}. Started {_time(run['created_at'])}. Run {run['id']}.", class_="soft"),
        tag("p", ENDINGS[reason]),
    ]
    if run["parent_id"]:
        top.append(tag("p", f"This is a retest of selected checks from run {run['parent_id']}."))
    overall = "Not scored" if score["overall"] is None else f"{score['overall']:.0f} of 100"
    figures = [("Score", overall + (" (provisional)" if score["provisional"] else ""))]
    figures += [(name, f"{score[k]['count']} of {score[k]['total']}") for name, k in
                (("Checks passed", "pass_rate"), ("Pages covered", "page_coverage"), ("Checks covered", "case_coverage"))]
    top.append(tag("dl", *(tag("div", tag("dt", name), tag("dd", value)) for name, value in figures)))
    body = []
    if score["incomplete_reasons"]:
        body += [tag("h2", "Why this is not a full verdict"), items("ul", score["incomplete_reasons"])]
    if report.get("comparison"):
        rows = [(c["change"].capitalize(), _name(results[c["case"]]), f"{c['before']}, then {c['after']}")
                for c in report["comparison"]]
        body += [tag("h2", "Compared with the earlier run"), table(["Change", "Check", "Outcome"], rows)]

    body.append(tag("h2", f"Confirmed problems: {len(report['findings'])}"))
    for finding in report["findings"]:
        affected = [results[key] for key in finding["case_keys"]]
        body.append(tag(
            "article",
            tag("h3", f"{finding['severity'].capitalize()}: {finding['severity_reason']}"),
            tag("p", finding["symptom"]),
            tag("p", "Affected: " + "; ".join(_name(r) for r in affected)),
            tag("p", "Steps to reproduce:"),
            items("ol", [a["summary"] for a in affected[0]["attempts"][0]["actions"]]),
            tag("div", *(_shot(r, folder) for r in affected), class_="shots"),
        ))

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
        table(["Outcome", "Check", "Details"], [(_outcome(c), _name(c), c["reason"]) for c in ordered]),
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
        tag("style", Html(f"@font-face{{font-family:Gasoek;src:url(data:font/woff2;base64,{FONT})}}{STYLE}")),
    )
    return "<!doctype html>\n" + tag("html", head, tag("body", tag("header", *top, data_verdict=score["verdict"]), tag("main", *body)), lang="en")


def _time(moment: datetime) -> str:
    return f"{moment:%Y-%m-%d %H:%M %Z}"


def _outcome(result: dict) -> Html:
    return tag("span", result["outcome"].capitalize(), class_=f"outcome {result['outcome']}")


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
