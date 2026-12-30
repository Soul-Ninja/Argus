# Test outcomes, scoring and release gates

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

Target recall ≥85% (at least 13 of 15 seeds in a single full suite). Report false-positive rate as clean controls incorrectly flagged / clean controls tested. Also publish missed controls, unsupported findings, runtime, token usage and cost. Retain versioned fixtures and raw counts. Benchmark targets are unmeasured until executed.
