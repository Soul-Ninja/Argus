# Runtime architecture

## Service boundaries

| Component | Owns |
| --- | --- |
| Next.js, TypeScript | Run setup, live viewer, results and history. No provider secrets |
| FastAPI | Identity, project membership, verification, run lifecycle, event replay and artifacts |
| PostgreSQL | Run queue, worker leases, inventory, test definitions, attempts, findings and ordered events |
| Python worker | Scheduling, policy checks, model calls, diagnosis and deterministic scoring |
| Disposable Chromium runner | Playwright actions, accessibility snapshots, redacted screenshots, CDP and PerformanceObserver telemetry |
| Private artifact storage | Screenshots, traces, HTML, JSON and validated TypeScript specs with expiring access |

Start with a database-backed queue. Claim a job transactionally with a renewable lease. On worker loss, mark interrupted attempts as errors and resume only safe pending work. Never replay an uncertain submission automatically. Add pgvector for similar findings only after measuring retrieval quality. Historical matches cannot establish a pass or failure.

## Run lifecycle

Draft → queued → discovering → testing → reporting → completed. Verification and scope approval precede queueing. Discovery may extend the inventory during testing. Cancellation, exhausted budgets or infrastructure loss produce a partial report when evidence exists. Use failed when no usable report exists. Store completion reason independently of the QA verdict.

The orchestrator selects the next uncovered page and viewport. Observe a screenshot with numbered controls and a compact accessibility list. Plan one typed action, check policy, execute it and evaluate evidence. Refresh element IDs after each state change. Allow only scoped navigation, click, synthetic fill, select, key press, scroll, resize and bounded wait. Reject stale IDs and arbitrary model scripts.

Use a normalized route plus meaningful UI state to detect loops. Begin with 15 actions per journey, 50 page targets and 10 minutes per run as configurable defaults. Record all limits before starting. Track model usage separately and stop model calls at the configured spend limit. On exhaustion mark remaining work explicitly.

**Leases** — A worker holds a 30-second lease and renews it every second. Each write checks the lease token, so a stalled worker cannot change a run that was taken over. Before every case the worker saves the report to publish if it dies, with that case as an error and the rest as blocked. The next worker publishes it with reason worker_lost and replays nothing. A run that ends without any report, including one cancelled while queued, is failed.

**Storage** — Sessions, runs, events and artifact records have their own tables. Inventory, cases, attempts and findings are stored together in the run's report until something needs to query them separately.

**Usage limits** — One session may have 2 active runs and 50 a day. One visitor, meaning an IPv4 address or an IPv6 /64 network, may start 20 sessions a day and have 4 active runs and 100 a day across them, so clearing cookies resets nothing. Everyone together gets 500 runs a day and 20 waiting. One session can follow 10 live views and the server 200. A refusal is a 429 with a reason. The address itself is never stored. The session keeps a keyed hash whose key exists only in the API's memory, so a restart gives an address a fresh start, and only one API process may run until the key is shared. People behind one shared address share its limits. Someone with many addresses is held back only by the limits for everyone.

**Hosting** — compose.yaml runs a proxy, the dashboard, the API, the worker and PostgreSQL on one server. Only the proxy accepts connections. It handles HTTPS, sends /v1 straight to the API and replaces any forwarded address a visitor made up. The database sits on a network without internet access. The worker needs the Docker socket to start run containers, which amounts to control of the server, so nothing else gets it and the worker never opens a page itself. Stopping the worker removes the containers and network of its current run, which is then reported as worker_lost.

**Dashboard** — The Next.js server passes /v1 requests to the API unchanged, so the browser sees one origin and the session cookie stays HttpOnly and SameSite=Strict. It holds no secrets and makes no decisions about runs. Response compression is off because it would delay live events. A reload replays every event, and a finished run is read from its stored summary and report.json.

**Reports and deletion** — The worker writes report.json and report.html when a run ends. The HTML file embeds the screenshots of confirmed failures, escapes all page text and forbids scripts and network access. Its failure never costs the run its result. Early deletion blocks access first, then removes the run's folder and the attempts stored with its report. The verdict, outcomes, findings, page list and event history stay, so the run can still be read and retested. A file that cannot be removed yet is retried by the worker's hourly cleanup. The same cleanup removes the files and stored attempts of runs that ended more than seven days ago.

**Comparisons** — A retest stores its comparison with its parent. Two separate full runs are compared on request, so neither report changes. The same rule covers both. Fail then pass is resolved, fail then fail is persistent, and pass then fail is new. Anything without a clear result in both runs, including a case one run lacks, is unverified and never resolved. Builds may differ, but the requested scope must not.

**Ownership** — A challenge belongs to one session and one HTTPS origin on the standard port, and lasts 72 hours. Its token goes in an argus-verification meta tag in the head of the home page, a TXT record at _argus-challenge under the host, or /.well-known/argus-verification.txt. The API process makes the check. It resolves the host once, refuses the site unless every address is public, and connects to those same addresses while TLS proves the host name. Home page redirects are followed only within the origin, and file redirects never. Each check has a ten-second limit, a size limit and no cookies. A session can check once every five seconds and keep ten websites. A verification lasts as long as its session, at most seven days. Runs apply their own address checks, because DNS can change.

## Records and invariants

- Project owns verified origins and optional read-only repository installations. Store installation references separately from run data.
- Run snapshots scope, build or commit, browser version, profiles, policy, budgets and scoring version. A retest references its parent.
- Page stores canonical URL, discovery source, scope decision and reason. A page target pairs a page with a viewport. Keep unresolved route patterns in a separate inventory.
- Case stores stable key, owning target, category, prerequisites, expected result, expectation source and critical flag. Attempts hold actions, observations and evidence references. Compute one final outcome per case.
- Finding links multiple cases to a symptom, severity, confidence, reproduction steps, explanation and optional code references. Preserve observations separately from hypotheses.
- Event has unique (run_id, sequence), timestamp, kind and sanitized payload. Artifact has run owner, content type, digest and expiry.

## Proposed HTTP contract

POST /v1/session gives a browser a private demo session in an HttpOnly cookie. Every /v1/runs route requires it, and another session's run returns 404. Every /v1/origins route does too, and answers 404 the same way. The routes below are built, with single artifacts at GET /v1/runs/{id}/artifacts/{name}. POST /v1/runs accepts a demo name and page_targets. Retest accepts case_keys and an optional demo to use as the new build.

| Method and path | Behavior |
| --- | --- |
| POST /v1/origins | Issue an expiring ownership challenge for an address. Returns the current one until it expires, and 422 for an address that is not a public HTTPS site |
| GET /v1/origins | This session's websites, with what to publish while a challenge is pending |
| POST /v1/origins/{id}/verify | Check one method, meta, dns or file, and bind the origin. 409 says why the proof was not accepted, 429 asks to wait |
| DELETE /v1/origins/{id} | Forget a website and its verification |
| POST /v1/origins/{id}/runs | Test a verified website. Accepts page_targets, asset_hosts and an optional repository with name, ref and folder. 409 until it is verified, or if the repository is not connected. Otherwise like POST /v1/runs |
| GET /v1/github | Whether GitHub is set up and connected, and the readable repositories |
| POST /v1/github/connect | The GitHub address to send the browser to. 503 when not set up |
| GET /v1/github/callback, then /finish | Where GitHub returns. Ends at /sites?github=connected or failed |
| DELETE /v1/github | Disconnect and forget what was read |
| POST /v1/runs | Accept demo ID, and later scope and profiles. Return 202 and run ID. Deduplicate by idempotency key |
| GET /v1/runs | The 50 newest runs of this session with their verdicts |
| GET /v1/runs/{id} | Current status, inventory counts, outcomes and verdict |
| GET /v1/runs/{id}/comparison?earlier={id} | Changes since an earlier run. 409 unless both are completed full runs with the same page_targets, and of the same website if either is one |
| GET /v1/runs/{id}/events | SSE with sequence IDs, heartbeat and Last-Event-ID replay |
| POST /v1/runs/{id}/cancel | Idempotently stop scheduling and close the runner |
| GET /v1/runs/{id}/artifacts | Authorized manifest of reports, evidence and specs |
| DELETE /v1/runs/{id}/artifacts | Delete a finished run's evidence early. Idempotent, and 409 while the run is active |
| POST /v1/runs/{id}/retest | Create a child run from selected stable case keys |

Example sanitized event

~~~json
{"run_id":"r7","sequence":42,"kind":"case.finished","timestamp":"2026-12-01T12:00:00Z","payload":{"case":"checkout.confirm.mobile","outcome":"fail","action_id":"a19","evidence":["ev3"]}}
~~~

Send screenshot references instead of embedding full frames in every event. Replay missed events in order and ignore duplicates. Authorize every read, stream, cancellation and download against the run owner or isolated demo session.

## Evidence and GitHub

Use a shared monotonic browser clock for action windows, frame gaps, layout changes and long tasks over 50 ms. Capture request status and sanitized console errors. A timing correlation is a lead. Confirm it with a replay or a trace before assigning cause.

Use a GitHub App restricted to selected repositories with read-only contents and metadata. Pin the commit, parse supported route files statically and match observed paths and source-mapped frames. Never execute repository code. Resolve dynamic routes only with known safe fixture values. Label unmatched deployment revisions and inferred component links as tentative. Disconnect revokes access and clears cached private source. URL testing must survive provider failure.

**Current GitHub connection** — The visitor signs in to a GitHub App, and GitHub lists which of the app's repositories they may read. Argus keeps those names for the session and discards the sign-in token. The state value is single-use and tied to the session. GitHub's answer arrives without the strict session cookie, so the callback page moves the browser on once before the answer is used. For a run, the API makes a token for that one repository, limited to reading contents and metadata, pins the commit and lists its files. It never downloads a file. The credentials stay in the API, and the worker and container get route names only.

Routes come from Next.js app and pages folders. Other frameworks give no hints. Fixed routes that nothing links to are visited last. When one answers 404 or 410 it is recorded as not deployed, never as a failure, because the site may run another version. If the site links to it, it is a broken link as usual. Patterns such as /blog/[slug] are matched to visited pages and otherwise listed as unresolved. No address is invented for them.

File locations are guesses from names. They sit under code in the report, apart from findings, with the pages that only the repository or only the site has. A GitHub failure is noted there and the site is still tested. Disconnecting forgets the repository names, stored route lists and locations. Files already written, such as report.json, keep file names until their evidence is deleted, and the app itself is uninstalled on GitHub.

## GitHub Action

action.yml installs Argus on GitHub's machine, starts the site and runs argus-test. It uses the same discovery, planner, runner, scoring and report as every other run, without the API, queue, database or dashboard. The report is an artifact of the workflow run and the summary page shows the verdict.

The machine takes the place of the runner container. It holds only the owner's repository and is discarded after the job. Only a site on 127.0.0.1 or localhost can be tested, so no ownership proof is needed. The browser can reach that site and the hosts and local APIs in the settings file, and nothing else. General checks only read, unless the owner lets pages send data by themselves. A listed expectation may submit forms, because the owner wrote its steps, but only to that site and its APIs. What the site's own server then does is up to the owner. Chromium's sandbox stays on, for which the action lifts an Ubuntu restriction on that machine.

Page text is untrusted in the log and the summary too. It is escaped, kept on one line and printed while GitHub's log commands are off.

## Public workspace

The public website is a landing page and, at /app, a workspace for people who sign in. Requests to /api pass from Cloudflare Pages through a service binding to services/checker, a Cloudflare Worker that cannot be reached in any other way. It opens up to ten pages, three at a time, each at desktop and phone size in Cloudflare's browser and streams each result as a line of JSON. Nothing runs on the owner's machines, and the free plan refuses work past its ten minutes of browser time a day instead of charging. This workspace and the dashboard in apps/web are separate products for now. The dashboard tests more deeply but needs a server.

**Accounts** — People sign in with GitHub, which is asked for no permissions. The access token is used once to read the account number and name, then dropped. A session is a random value in a cookie that scripts and other sites cannot use, kept only as a hash, for 30 days. Writes must come from the website's own origin. Every query for a website or a run also checks its account.

**The home page** — Short facts are kept apart from the results, so the page never reads whole results: the name and cover of the workspace, and for each website its name, a small picture of its first page, the problems from its latest test and the owner's own tests. The kinds of faults ever found are kept for the account. They go with the website or the account.

**What is kept** — The account number and name, up to ten websites, and the last ten results of each with two small pictures of every page. Pictures past 1.6 million characters in one result are left out. Removing a website or the account deletes them at once. Only the day's test count stays, until the next day's first test.

**What it may visit** — The visitor must confirm ownership or permission. That is a statement, not proof, so the checker stays as harmless as an ordinary visit. It scrolls, presses Tab, opens up to three closed menus or tabs on each page outside forms and types one word from the page into a search box. While it looks around it never submits another form, never touches a control or link that sounds like signing out or deleting, and obeys robots.txt. Unlike runs of a verified website, requests that a page makes by itself are not refused. Number addresses, other ports, private names and names that resolve to a private address are refused. So is an address that leads to another site. The name is looked up before the browser opens it, so a name that changes in between is stopped only by Cloudflare's own network.

**Protected websites** — Argus does not get around protection against robots, even one that lets a patient browser in. When a firewall answers with a challenge, the test stops before or right after the first page and does not count. The workspace then shows a secret pass for that website. Its owner adds a firewall rule that lets requests with it in the x-argus-pass header through. On Vercel there is a shorter way: a link opens the right section of their project, where the owner creates a secret under Protection Bypass for Automation and pastes it into the workspace. It is stored with the website, never sent back or logged, and goes when the website or the secret is removed. Only requests to that website carry the pass or the secret, also after a redirect.

**Using the features** — After looking around, Argus sends the text and control names of the pages to an open model on Cloudflare's own AI service, which says what the website is for, asks up to three questions and proposes up to eight tests. Nothing is used until the owner picks tests and agrees that Argus may fill in forms and change things. Then up to eight tests run side by side, each in its own browser window. The model proposes one typed step at a time from a numbered list of controls: click, fill, select, press, open, reload or finish. agent.js checks every step outside the model. It refuses payments, orders, invitations, reports, signing out, other websites, email addresses other than example.com, and removing anything that does not carry the name of Argus's own test data. Page text is marked as data. Each verdict is reviewed once more, a failure by a larger model, and a verdict needs words that were really on the page.

**When a test fails** — The word of a model is not enough. A failure also needs proof that is measured without one: a control that did nothing, an error message, an error in the website's code or server, or test data that a reload lost. It must happen in two fresh tries. Anything weaker is shown as worth a look and counted as not certain. Cause and fix are guesses and are labelled as such. Without a model, or once the day's free amount is used up, the page checks still work and tests count as not run.

**Test accounts** — An owner may type in an account made for testing. It is held in memory for that run, never stored, and only replaces a placeholder while typing, so the model and the report never see it. The password goes only into password fields.

**Live view** — While a page is open, the browser sends one or two small pictures a second for each screen, which pass to the visitor and are not kept. The notes of what Argus did are kept with the result.

**Results** — The checks inside a page are copied from the worker by make_probes.py, apart from the one for missing names, which is simpler and counts only clear cases. A failure is reported only when a second visit in a fresh browser window sees it too. A page that turns robots away, stays almost empty or still shows a loading screen after nine seconds is called uncertain. Pages that were found but not opened are listed. Pages come from links, one from each part of the website first, so a page that nothing links to is not found.

**Limits** — One test at a time for everyone, ten a day for an account, about 65 seconds for looking around and 150 for using the features. Each of the two counts as one test. Argus also stops asking its models before it would pass 5,000 neurons in any 24 hours, out of the account's free 10,000, so that other projects on the same account keep working. Using the features only starts with a fifth of that share and 60 seconds of browser time left, and ends before the browser time does. Otherwise Argus says so first, keeps the last result and does not count the try. The workspace shows what is left in per cent: the lowest of the account's own tests, the AI share and the browser time, which everyone shares. When Cloudflare refuses AI, the share counts as empty for an hour, whatever the count says.

## Isolation and privacy

**Current enforcement** — Requests outside the target origin, or writes a case did not approve, are refused before they are sent. Chromium can resolve only its target or the gate. Discovery may press only closed menus and disclosures. Redirects within the demo container to another loopback port are detected and block the case, but are not prevented.

**Containers** — The worker runs each job in its own container, removed when the job ends. It runs as a non-root user with a read-only file system, no capabilities, no new privileges, a seccomp profile, and memory, CPU, process and time limits. Chromium's own sandbox stays on. No host folder, Docker socket, credential or session detail goes in. The job arrives on stdin, and progress and evidence come back on stdout. If the worker dies, stdin closes and the container ends.

The worker treats that output as untrusted. It checks sizes, message kinds, file names and types, and accepts a report only when every file it names has arrived. A container that breaks these rules, ends early or exceeds its time is a runner error, never a result about the site. A page that took over the whole container could still falsify the result of its own run.

**Networks** — A demo store runs inside the same container as the browser, which has no network at all. A website container joins a private network whose only other member is a gate container. The gate tunnels to port 443 of the approved hosts, resolves the name for every connection, refuses it unless every address is public, and connects to exactly those addresses. The browser has no direct route, DNS or UDP. The gate sees names, not encrypted content, so a compromised browser could reach another site served from the same address.

**Websites** — A run or retest needs a website that the same session has verified and not removed. The browser only reads. It follows links on the origin, opens closed menus and sends no form or other write, not even those a page makes by itself. The owner can name up to ten other hosts for images, styles, fonts, scripts and data. Those hosts get GET requests only, never page or frame loads, and the gate applies the same address checks to them. A refused request means a failure cannot be trusted, so the check is blocked, except for beacons, whose loss a page never sees. Page visits are at least a second apart. A run lasts at most 20 minutes. A website has no declared journeys, so the functionality category stays untested and the verdict is at best Incomplete. No Playwright specs are generated. The --no-container option runs demo stores in a browser on the host and cannot open a website.

Enforce verified destinations at the network boundary, including redirects and subrequests. Reject private, loopback, metadata and link-local destinations for external runs. Validate resolved addresses at connection time. Separate built-in demos on a restricted network. Allow necessary public asset origins only by explicit scoped policy. Never forward verification headers across origins.

Use non-root, resource-limited ephemeral containers with browser sandboxing, no host mounts or Docker socket, no inherited credentials and strict timeouts. Block unapproved mutations, external submissions, purchases and deletion even if page text requests them. Redact form values, tokens, query secrets and personal data before streaming, storing or sending to a model. Suppress unsafe frames. Default evidence expiry is seven days with earlier owner deletion. Apply session quotas to public demos.
