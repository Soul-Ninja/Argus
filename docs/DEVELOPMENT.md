# Implementation sequence

## Proposed repository layout

Keep the seven handoff files in place. Create implementation directories only when their milestone starts.

| Path | Responsibility |
| --- | --- |
| apps/web | Next.js dashboard and typed API client |
| apps/site | Public website. Plain HTML, CSS and JavaScript with no build step |
| services/api | FastAPI routes, authorization and run persistence |
| services/worker | Scheduler, browser adapter, model adapter, assertions and reports |
| fixtures | Deterministic broken and repaired demo applications |
| tests/evals | Benchmark labels, matching and results |
| infra | Container images, local Compose stack and network policy |

Use one Python workspace for API and worker with separate process entry points. Generate client types from FastAPI OpenAPI. Keep browser execution in a disposable container. Pin toolchains and commit lockfiles when adding each runtime.

## Local bootstrap

Install Git, Docker with Compose, Python 3.12 with uv and a supported Node LTS with pnpm. Start with the fixture and Python runner. Add Node tooling for generated TypeScript tests and the dashboard. Pin Chromium to the Playwright package in the image.

Create an environment example when the first service lands. Document DATABASE_URL, ARTIFACT_ROOT and demo mode. Keep model keys, GitHub App credentials and signing secrets server-side and optional in fixture mode. Use a fake planner and local storage for repeatable development. Ignore local secrets, traces and generated reports in Git.

These commands work now.

| Command | Behavior |
| --- | --- |
| uv sync | Install the pinned Python dependencies |
| corepack pnpm install | Install the pinned Node test runner for generated specs |
| uv run playwright install chromium | Install the matching Chromium |
| uv run pytest | Run scoring tests and real-browser fixture tests |
| uv run argus-demo [--fault NAME] [--page-targets N] [--out DIR] | Explore the demo store and write a report. Exits 0 when every case passes and nothing was cut short, 1 on any fail, 2 otherwise |
| corepack pnpm exec playwright test --config services/worker/spec_runner [NAME] | Run saved specs against ARGUS_BASE_URL, by default the demo store on port 8000 |
| uv run argus-db start or stop | Manage a private PostgreSQL in .data for development |
| uv run argus-test URL [--settings FILE] [--out DIR] [--page-targets N] [--wait SECONDS] | Test a site that runs on this machine and write a report. The GitHub Action uses this |
| uv run argus-worker [--no-container] | Run queued tests, each in a container. Builds the image when needed. The option uses a browser on this computer, for demo stores without Docker |
| uv run qa-eval --suite frontend-v1 [--runs N] [--out FILE] | Measure accuracy on 15 seeded pages and their clean twins. Exits 0 when every run meets the recall target. Leave the computer idle while it runs |
| uv run fastapi run --host 127.0.0.1 | Serve the API on port 8000 |
| corepack pnpm --dir apps/web build, then start | Serve the dashboard on http://127.0.0.1:3000. It needs the database, worker and API running |
| corepack pnpm --dir apps/web dev | Serve the dashboard with live reload |
| corepack pnpm --dir apps/web check | Lint and type-check the dashboard |
| corepack pnpm --dir apps/web types | Regenerate the client types after an API change |
| uv run python -m demo_store.server [--fault NAME] [--port N] | Serve the demo store for manual inspection |
| docker compose up --build -d | Run everything in containers on http://localhost. Copy .env.example to .env and set the password first |

## Build order

### 1. Prove the browser runner

Create a deterministic store with a resettable cart and switchable checkout failure. Define a single case that expects a confirmation heading. Capture actions, request status, browser exceptions and a sanitized screenshot. Implement outcome records and scoring with unit tests before connecting an LLM.

**Exit** — The identical case fails for the intended reason on the broken demo and passes on its repaired twin. A crashed browser produces an error.

**Status** — Exit criterion met. The worker runs the browser in a container. The argus-demo command still runs it on the host, where only loopback is accepted.

### 2. Discover and test pages

Add the inventory, viewport scheduler, policy checks, structured planner, loop detection and performance probes. Add the two remaining fixture pairs. Generate a Playwright spec from recorded actions and validate it inside isolation.

**Exit** — The agent discovers a menu-only page, avoids duplicate links, reports an unreachable target and reproduces each seeded symptom. A capped run remains partial.

**Status** — Exit criterion met. The Node test runner is pinned to the same version as the Python package so both use one Chromium. Keep them in step. Specs are validated in a child process with a minimal environment, inside the run's container. The planner is rule-based. A model planner can implement the same interface, and its proposals pass through the same policy.

### 3. Make runs visible

Add persistence, leases, SSE, dashboard, reports, cancellation and targeted retesting. Implement verification and network policy before allowing external targets. Keep public demos separate.

**Exit** — A fresh visitor can launch a demo, refresh mid-run, inspect evidence, download results and retest. A second session cannot read the first run.

**Status** — The API, job queue, leases, live events, cancellation, partial JSON and HTML reports, retesting, comparisons between runs of equal scope, early evidence deletion and the dashboard work for the demos, and the exit criterion is met for them. Ownership of a website can be verified by meta tag, DNS record or file. Every run happens in a disposable container. A verified website can be tested through a gate that checks each address, under the limits listed as Websites in the architecture. Milestone 4 is next.

DATABASE_URL and ARTIFACT_ROOT override the development defaults. ARGUS_API_URL tells the dashboard server where the API is, by default http://127.0.0.1:8000. API tests start their own temporary PostgreSQL and need its programs installed. Set ARGUS_TEST_SERVER to the URL of a running server to use a temporary database there instead, which is quicker.

The ownership tests are tests/test_ownership.py. They run the real checker against an HTTPS site and DNS server on loopback, defined in tests/website.py, and contact nothing else.

The container tests are tests/test_container.py and one in tests/test_api_runs.py. Those that need Docker are skipped when it is not running, so check for skips before relying on them. The image is rebuilt automatically when the code inside it changes.

The dashboard acceptance tests are tests/test_dashboard.py. They build the dashboard into apps/web/.next-test first, so a running dashboard is not disturbed. To split them across processes, build once with ARGUS_WEB_DIST=.next-test and set ARGUS_WEB_BUILT=1. TypeScript stays on 5.9 because the Next.js lint rules and the type generator do not support 7 yet.

### 4. Add repository context and evaluate

Implement read-only GitHub selection and route hints. Exercise missing permissions and commit mismatch. Run the benchmark, document measured results, deploy with quotas and record a short demo.

**Status** — The backend for the read-only GitHub connection works. With a real GitHub App it signed in, listed the shared repository, read its commit and routes, refused a made-up answer, disconnected and reconnected. Testing a website together with a real repository has only been done against a stand-in for GitHub. The dashboard has no controls for the connection yet. Accessibility checks run on every page, so the repaired demo store now passes within scope. The benchmark runs with uv run qa-eval, and its results and limits are in TESTING.md. The usage limits and the hosting setup are built and were tried on one computer with Docker Desktop. They have not run on a public server, and the recorded demo is not started. The owner has since chosen a GitHub Action as the first way to use Argus, because it needs no server.

To set up GitHub, register a GitHub App with the callback http://127.0.0.1:3000/v1/github/callback, repository permissions Contents and Metadata set to read-only, and webhooks off. Install it on chosen repositories only. Create a client secret and a private key, keep the key file outside the repository, and set GITHUB_APP_CLIENT_ID, GITHUB_APP_CLIENT_SECRET, GITHUB_APP_SLUG and GITHUB_APP_PRIVATE_KEY_FILE for the API process only. Without them everything else works. GitHub answers the sign-in with Page not found when the client ID is wrong. The key file is read each time, so replacing it needs no restart.

**Exit** — URL-only testing works with GitHub disconnected. Reports distinguish inferred code locations from confirmed evidence. Publish the evaluation conditions and limitations.

## GitHub Action

action.yml is the action and .github/workflows/argus.yml is its trial. The trial runs it on the demo store twice: the repaired store must pass, and the broken checkout must be the only problem reported.

| Input | Meaning |
| --- | --- |
| url | Required. Where the site answers, on 127.0.0.1 or localhost |
| start | The command that starts the site |
| settings | The settings file |
| working-directory | The folder for start and settings |
| wait | Seconds to wait for the site, by default 120 |
| report-name | Name of the report artifact. Give each use in one workflow run its own |

The settings file is JSON.

| Setting | Meaning |
| --- | --- |
| expect | Up to 50 expectations |
| asset_hosts | Other HTTPS hosts that pages load files from, such as cdn.example.com. Without them those files are refused |
| apis | Other servers on the same machine that pages call, such as http://127.0.0.1:4000. The start command must start them too |
| allow_page_writes | true lets pages send data by themselves, for example to open a session when they load. Off by default. It reaches only the site and its apis |
| ignore_hosts | Hosts that do not matter to the result, such as analytics. They are still refused, but a refusal no longer makes a result unclear |

| Part of an expectation | Meaning |
| --- | --- |
| name | What it is about. Each needs its own |
| open | The page to start on, such as /search |
| steps | Optional. {"click": "Search"} presses a button with that exact name. Add "role" for a link, tab, checkbox, radio or menuitem. {"fill": "Email", "with": "a@example.test"} fills the field with that label |
| see | The exact text that must then be visible |
| on | Optional. ["desktop"] or ["mobile"] instead of both |

The summary lists every request that was refused. Look at it after the first run, because a page may show an error only for lack of such a request. Listing an analytics host in ignore_hosts matters most: until then no failure on a page that loads it can be confirmed.

Files on hosts that redirect to a changing address, as GitHub's own uploads do, cannot be allowed. WebSockets to another server are not reached. Signing in is not supported beyond filling in a form with test data.

## Public workspace

services/checker is the Cloudflare Worker behind /api on the public website. It has no packages to install. After changing a check that runs inside a page, run uv run python services/checker/make_probes.py. The tests are tests/test_checker.py. They run the worker and the website with Wrangler, a local Chromium and stand-ins for GitHub and the internet. They need Node and, the first time, internet access to fetch Wrangler.

To publish it the first time:

1. Register a GitHub OAuth app with the callback address https://argus-web.pages.dev/api/signed-in, and put its client ID in services/checker/wrangler.toml.
2. Run npx wrangler login, then npx wrangler deploy in services/checker.
3. Run npx wrangler secret put GITHUB_CLIENT_SECRET there and paste the secret when asked.
4. Push. The wrangler.toml at the top of the repository connects the website to the worker, so the website does not build until the worker exists.

Later changes to services/checker need npx wrangler deploy again. A push publishes only the website.

## Public website

Preview it with python -m http.server 4173 --bind 127.0.0.1 --directory apps/site. The peacock's 110 feathers, the finding and the sample reports come from one pair of runs of argus-test on the demo store, broken and repaired. When the checks change, run both again and update them together, including the counts in the text and in script.js. The pictures in frames are the same store in a browser. The little pages under What it checks carry one real fault each, and script.js judges them in the visitor's browser with simplified versions of the checks in page_checks.py and accessibility.py. Keep their wording the same as the runner's.

The pictures in docs/images are for README.md. argus.svg is the opening scene of the website as one file that moves without a script, because GitHub runs none: the bugs, the eyes and the line of text are saved into it, and people who prefer less motion get og.png instead. map.gif records a real test of the demo store with the overflow fault, verdicts.png shows the tops of the two sample reports, and the bugs are cut from apps/site/art/bugs.svg. Make them again when what they show changes.

DESIGN.md describes the look shared by the website, the dashboard and the HTML report. The bugs, the cow and the fonts are copied into apps/web, and the headline font into services/worker/argus_worker/fonts, because each part ships alone. The fonts are under the SIL Open Font License, kept beside them.

On Cloudflare Pages, connect the repository, choose no framework, leave the build command empty and set the output directory to apps/site. The _headers file there sets the security headers, and 404.html answers addresses that do not exist. The site is at https://argus-web.pages.dev and updates after every push to main.

## Hosting

Use one Linux server with Docker, at least 4 GB of memory and 40 GB of disk. These sizes are estimates, not measurements. Do not run anything else on it, because the worker controls its Docker. Allow incoming ports 22, 80 and 443 only.

1. Point the domain's DNS at the server and clone the repository there.
2. Copy .env.example to .env and fill it in. Set ARGUS_SITE to the domain alone, ARGUS_BIND to 0.0.0.0 and DOCKER_GID to the group of the Docker socket.
3. Run docker compose up --build -d. The proxy gets its certificate by itself. The worker then builds the runner image, and runs wait in the queue until it is ready.

To update, pull and run the same command. Migrations run at startup. Do not start a second API process or use docker compose up --scale api, because the limits per address would no longer add up.

For the GitHub connection, use the public callback https://DOMAIN/v1/github/callback and set GITHUB_APP_PRIVATE_KEY to the key's path on the server. User 10001 must be able to read that file.

Everything lives in the Docker volumes argus_database and argus_evidence. docker compose down keeps them and docker compose down -v deletes them for good. Nothing makes backups yet.

## Continuous checks

On pull requests run lint, type checks, unit tests and deterministic fixture smoke tests without external credentials. Run live model evaluations separately under a spend limit. Require successful migration and cancellation tests before deployment. Keep public URL submission disabled until isolation and access checks pass.
