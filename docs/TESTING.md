# Test outcomes, scoring and release gates

## What the GitHub Action reports

argus-test exits 0 when nothing is wrong, 1 when a problem is confirmed and 2 when an expectation could not be checked, nothing could be checked, the settings are wrong or the site never answered. It exits 3 when Argus itself fails. GitHub marks 1, 2 and 3 as failed, and the log says which it was. A capped or otherwise partial run can exit 0, and the summary then lists what is missing. It also lists refused requests, since a page can look broken, or a check can pass on an error message, only because Argus refused something.

An expectation passes when its text becomes visible within five seconds. Choose text that is not there before the steps, or the check proves nothing. A step that finds no control, or several with the same name, leaves the expectation unchecked and never counts as a failure of the site. A failure is replayed once in a new browser, but data on the site's server is not reset in between.

## Define success before acting

A case needs a stable identifier, page and viewport, one primary category, preconditions, steps, expected observable result and source for that expectation. Use explicit owner requirements, fixture contracts or unambiguous interface semantics. If they conflict, record the uncertainty. A successful click alone proves no business outcome.

| Final outcome | Rule |
| --- | --- |
| Pass | Observed state satisfies the assertion |
| Fail | Evidence contradicts a known expectation and safe replay confirms it, or a deterministic trace establishes the failure |
| Inconclusive | Expectation unclear, evidence insufficient or replay inconsistent |
| Blocked | Missing permission, prerequisite, fixture or remaining budget |
| Error | Runner, model or instrumentation prevented evaluation |

The runner replays a contradicted expectation once, after a fixture reset and in a new browser context. Both attempts must contradict it to record a fail. An action that cannot be completed is inconclusive, an unreachable target or failed reset is blocked, and a browser crash is an error. When policy refused a request during an attempt that did not pass, the case is blocked, because the refusal may have caused the result.

Scroll cases compare the median long-task time of three samples with a declared budget. Each sample starts from a fresh navigation and must scroll the same distance. Otherwise the metric is unavailable and the case is inconclusive.

Accessibility has three cases per page. They do not certify compliance.

- **Names**, on both viewports. Every visible control and image has an accessible name. An image with an empty alt is decorative and passes. Minor.
- **Keyboard**, on desktop. Pressing Tab reaches every visible enabled control. Radio buttons, parts of grouped widgets such as tabs and menus, a second link to the same address, and controls behind an open dialog are not expected. Major.
- **Focus**, on desktop. Each control that Tab reaches looks different while focused, itself or right around it. Minor.

A page with more than 300 stops, or one that stops responding, is inconclusive. Frames are not tested. The same fault with the same controls on several pages is one finding.

Six more cases hold for any page. Their limits come from web.dev guidance, not from the owner.

- **Speed**, on desktop. The server answers within 1.8 seconds. One prompt answer passes. A slow one is measured three times and the median counts. Minor.
- **Shift**, on both viewports. Content moving in the first two seconds after loading scores at most 0.1. Minor.
- **Images**, on desktop. Every visible image that has finished loading has a picture. Lazy images that have not loaded are not judged. Minor.
- **Clipped**, on both viewports. No whole line of text lies below the edge of a box that cannot be scrolled. Line clamps, and boxes beside a control that expands them, are deliberate. Minor.
- **Covered**, on both viewports. Some part of each control can be pressed once it is scrolled into view. A floating bar with its own button, such as a cookie notice, can be put away and is ignored. Major.
- **Interaction**, where discovery opened something. Closed menus and disclosures open without freezing the page for over 500 ms. Other buttons are never pressed, because nothing says they are safe. Minor.

Checks that only look at a page share one visit while they pass. A failure always gets its own replay in a new browser context. Keyboard, focus, interaction, scroll and journey cases never share.

Record retries as attempts. Count each case once. Mark unstable cases inconclusive and retain all attempts. Group related failures by symptom and supporting evidence. Never equate failed case count with unique bugs.

## Proposed scoring v1

Freeze scope rules and required journeys before running. Keep newly discovered in-scope targets in the denominator, including budget-blocked ones. Record exclusions with reasons. Dynamic templates without concrete URLs remain visible separately. Unresolved in-scope routes prevent a complete verdict unless explicitly excluded by the owner.

- **Page coverage** = distinct pages with a conclusive check on every required viewport / discovered in-scope concrete pages.
- **Case coverage** = (pass + fail) / all planned cases including blocked, inconclusive and errors. Register planned cases before executing them. Track pages with no plan separately.
- **Pass rate** = pass / (pass + fail). Show raw counts alongside percentages. A zero denominator displays N/A.
- **Category score** = 100 × category pass rate. Assign each case to exactly one category.
- **Overall score** = weighted mean of available category scores. Use functionality 40, navigation 15, responsive and visual 20, performance 15, accessibility 10. Renormalize over scored categories. Show missing categories and mark the score provisional for incomplete runs. No conclusive cases means no score.
- Keep severity as a separate release gate. Avoid penalizing the same bug twice. Compare unrounded values and display one decimal.

Apply the first matching verdict.

1. **Release blocked** if any confirmed critical or major bug exists, or a required critical journey fails. Show incomplete coverage separately if applicable.
2. **Incomplete** if cancelled, truncated, unscored, missing required journeys or categories, unresolved routes, or either coverage measure is below 100%.
3. **Needs fixes** if any confirmed failure remains.
4. **Passed within scope** when all planned checks pass and coverage is complete.

Critical means a core journey is unusable or user state is lost. Major means substantial impairment with a workaround. Minor means a localized issue with limited impact. Record why the severity was chosen.

### Worked fixture

Ten pages, nine fully checked. Of 24 planned cases, 18 pass, 2 fail and 4 are blocked. Page coverage is 90%, case coverage 83.3% and pass rate 90%. Functionality passes 8/10, navigation 5/5 and visual 5/5. The provisional score is (40×80 + 15×100 + 20×100) / 75 = 89.3. With only minor bugs the verdict is Incomplete. A confirmed critical failure changes it to Release blocked.

## Evidence rules

- Assert visible recovery, state changes or user feedback. A 404 for an optional asset does not by itself prove checkout failed.
- Confirm horizontal overflow by checking the affected control and intentional scroll containers. Use keyboard checks for focus and dismissal.
- Record scroll frame intervals, long tasks, layout shifts and loading or interaction timings under consistent profiles. Use three comparable runs and the median for performance assertions against a declared budget. Missing metrics stay unavailable. Label synthetic readings as lab measurements. Do not present a single interaction as field INP.
- Generate specs from reviewed action templates using stable role or label locators and positive assertions for expected behavior. Reject arbitrary model code. In isolation, verify syntax, run against the broken fixture and confirm the intended assertion fails. Run against the repaired twin when available. Label validation precisely when no repaired build exists. Withhold invalid specs. A spec counts as failing for the intended reason only when it stops on its own assertion line. Timing checks have no spec template, because one lab reading is not a reliable regression test.

## Verification suite

| Layer | Required checks |
| --- | --- |
| Unit | URL canonicalization, loop limits, stable keys, duplicate findings, empty denominators, example above and verdict precedence |
| Integration | Expired proof, denied origin, redirect outside scope, repository disconnect, tenant isolation, redaction, event replay, cancellation and worker loss |
| End to end | Broken checkout, laggy catalog, mobile overflow and repaired twins. Verify live events, report, download and child retest |
| Reporting | Reconnect, empty report and missing evidence |

Maintain 15 seeded pages with five performance faults, five functional or request-related faults and five layout faults. Pair each with a clean control. Keep expected labels outside agent input. Match findings by page, trigger and symptom once per seed. Run three times per profile and report per-run results and variability.

Target recall ≥85% (at least 13 of 15 seeds in a single full suite). Report false-positive rate as clean controls incorrectly flagged / clean controls tested. Also publish missed controls, unsupported findings, runtime, token usage and cost. Retain versioned fixtures and raw counts.

## Measured results, frontend-v1

Measured on 2026-12-30 with Chromium from Playwright 1.65.2 on one Windows laptop, three runs each. Full records are in tests/evals/results.

| | Baseline | With page checks |
| --- | --- | --- |
| Seeds found, every run | 9 of 15 (60%) | 14 of 15 (93%) |
| Clean pages flagged | 0 of 15 | 0 of 15 |
| Unsupported findings | 0 | 0 |
| Minutes per run, both builds | 7.8 to 8.4 | 10.0 to 10.6 |
| Model tokens and cost | 0 | 0 |

The baseline missed a broken image, a button that freezes the page, a late banner, a slow answer, a covered button and clipped text. The page checks still miss the freezing button, because it is not marked as a menu and Argus does not press buttons of unknown effect.

Read these numbers with their conditions.

- The page checks were written after the baseline showed what was missed, by the same author as the benchmark. The site and labels did not change between the two measurements, but the second score is a development result, not an independent one. Between them, a trial found 13 of 15, and the shift check was then extended to phones because of it.
- Three of the five functional seeds were found through journeys that the owner declares. A website tested without declared journeys would not reveal them. All pages also had a declared scroll budget.
- The site is small, synthetic and served locally on the host, not in the container. Real websites are larger and noisier, so expect lower recall and some false alarms.
- Fifteen clean pages with none flagged does not show a zero false-positive rate. With so few pages, the true rate could be near 20%.

A fairer second suite needs pages written by someone who does not know the checks.
