# Autonomous Frontend QA and Performance Agent

**Owner** Aman Joshi · **Stage** Development specification · **First platform** Web, Chromium

## Product promise

A developer supplies an authorized website or selects a demo. The agent maps reachable pages, exercises their controls and user journeys, and delivers a verdict backed by browser evidence. The developer can see the coverage gaps, reproduce a problem, fix it and rerun the affected tests. A read-only GitHub connection adds route discovery and source context.

The primary question is “Does the frontend work for a user?” Performance and layout measurements help explain that experience. API failures matter when observed through the frontend. Backend correctness, database inspection, security testing and automatic code changes are outside scope.

**First way to use it** — Argus runs as a GitHub Action inside the developer's own repository. GitHub's machine builds and starts the site, Argus tests it there and the report appears on the workflow run. This needs no Argus server. The hosted dashboard, where a visitor enters an address and watches a run, is kept and tested but comes second. Its features below still describe that version.

## Who uses it

- A solo developer checks a staging release before sharing it.
- A frontend team reproduces a reported failure on desktop and mobile.
- A visitor launches an intentionally faulty demo without signing in or providing credentials.

## The complete run

1. **Choose a target.** Offer a one-click demo or a verified URL. Verify external ownership through a unique meta tag, DNS TXT record or well-known file. Show allowed origins, excluded paths, viewport profiles, interaction limits and any known missing access. Default to safe, reversible interactions. On the public website, people sign in with GitHub to a workspace that also takes any address once they confirm that it is theirs or that they have permission. That quick look opens pages and menus and tries the search, sends no other form, and follows the site's robots.txt. Argus then says what the website is for and asks what to test. With the owner's agreement it uses those features in a live view.
2. **Add context.** Optionally select a GitHub repository and commit, declare expected outcomes and choose key journeys. Example instruction — “Search for a title, open its details and return to the same filtered list.” Require explicit permission for synthetic writes in a disposable staging environment.
3. **Build the inventory.** Combine links, sitemap entries, navigation revealed by interaction and optional repository route hints. Track concrete URLs separately from unresolved dynamic templates. Preserve meaningful filters, hash routes and pagination. Group duplicates and cap infinite lists. Show why each page was skipped.
4. **Plan the tests.** Inspect visible controls, accessible names, forms and page states. Record prerequisites, actions, viewport, expected result and its source before execution. Prioritize declared critical journeys, then uncovered pages and controls. Keep discovering new states while testing.
5. **Run and observe.** Use a real isolated browser. Stream sanitized screenshots, action summaries, measured timings and test outcomes. Let users cancel and keep partial results. Retry suspected failures in a clean context when safe.
6. **Deliver the verdict.** Show the score alongside coverage and raw counts. Separate confirmed bugs from uncertain observations, untested features and infrastructure errors. Link each finding to affected tests and evidence. A partial run must remain visibly partial.
7. **Verify the fix.** Download a report and validated Playwright tests. Rerun failed cases against a new build and compare outcomes. Keep the previous run immutable. A targeted retest cannot certify the whole website.

## Coverage contract

| Area | Behaviors to exercise |
| --- | --- |
| Navigation | Menus, internal destinations, redirects, browser history and deep links |
| Controls | Buttons, tabs, dialogs, dropdowns, keyboard focus and dismissal |
| Forms | Required fields, invalid input, correction, safe submission and feedback |
| Lists and search | Known matches, empty results, filtering, sorting, pagination and reset |
| Journeys | Multi-page state, back navigation, recovery from visible errors |
| Responsive layout | Desktop 1440×900 and mobile 375×812, clipping, overlap, horizontal overflow |
| Assets and feedback | Broken images, missing media, loading, empty and error states |
| Accessibility | Keyboard reachability, accessible names and visible focus, with no claim of full compliance |
| Performance | Scroll stalls, long tasks, layout shifts, loading and interaction timings tied to actions |

A visit alone does not count as a tested page. Unknown expectations stay inconclusive. Coverage describes the discovered inventory for this run. Private pages, infinite states and undiscovered routes prevent a universal guarantee. See [Testing](docs/TESTING.md) for exact counting rules.

## Reporting requirements

Support cancellation, event replay, filtering by page, device and severity, and history comparisons across equivalent scopes. Mark new, persistent, resolved and unverified issues. Keep the previous report accessible after a retest.

## Example acceptance scenario

On the demo store, the agent discovers a product through the menu, adds a fixture item and selects Checkout. The page displays an error instead of the expected confirmation. The report links the click, failed request and visible failure to one finding. A generated test asserts the confirmation. It fails on the broken build and passes on the repaired build. If the repository is disconnected the case remains reproducible.

## Release boundaries

**First public release.** One-click broken checkout, laggy catalog and mobile overflow demos. Verified public or staging origins, autonomous exploration, live monitoring, two viewport profiles, scoring, history, HTML and JSON reports, validated TypeScript specs and focused retests. GitHub is optional for each run. Ship read-only route discovery and evidence-linked source hints once URL-only runs work.

**Later.** Authenticated testing, tablet and additional browser profiles, pull-request comments and user-approved issue creation. Automatic repairs are outside the current plan.

**Release evidence.** Demonstrate the complete flow without credentials on the demos. Publish measured recall, false positives, latency and cost from the benchmark. Include a short recorded walkthrough. Do not advertise targets as measured results.

## Engineering handoff

The proposed stack is Next.js, TypeScript, FastAPI, isolated Playwright workers, Chromium instrumentation, PostgreSQL and a multimodal model. Use [Architecture](docs/ARCHITECTURE.md) for runtime contracts, [Development](docs/DEVELOPMENT.md) for delivery order and [Testing](docs/TESTING.md) for release gates. These are initial design decisions that can be revised with measured evidence.
