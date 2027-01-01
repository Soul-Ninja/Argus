# Autonomous Frontend QA

Give the agent an authorized site. See which pages it reached, what it tested, what failed and how to reproduce each bug.

Sign in at [argus-web.pages.dev](https://argus-web.pages.dev) and give an address to watch Argus look around, say what it understood, ask what to test, and use the features you choose. Only test websites that are yours or that you have permission to test.

## Test your site on GitHub

Add this file to your repository as `.github/workflows/argus.yml`, with your own build and start commands. GitHub then tests your site on every push and pull request. No server or account besides GitHub is needed.

~~~yaml
name: Argus
on: [push, pull_request]
permissions:
  contents: read
jobs:
  test:
    runs-on: ubuntu-24.04
    steps:
      - uses: actions/checkout@v7
      - run: npm ci && npm run build
      - uses: Soul-Ninja/Argus@main
        with:
          start: npm start
          url: http://127.0.0.1:3000
          settings: argus.json
~~~

`settings` is optional. It names a file that says what should happen on your site:

~~~json
{
  "expect": [
    {
      "name": "Searching for a lamp finds one",
      "open": "/search",
      "steps": [{ "fill": "Find a product", "with": "lamp" }, { "click": "Search" }],
      "see": "Desk Lamp"
    }
  ]
}
~~~

Argus performs these steps for real on the copy of your site that GitHub started, so use test data and never a live database, payment or email service. The verdict is on the workflow run's summary page and the full report is under Artifacts. In a public repository, anyone signed in to GitHub can download it. [Development](docs/DEVELOPMENT.md) describes every setting.

## Try it on the demo store

Argus explores a local demo store in a real browser, finds its pages, tests them on desktop and mobile and scores the result. The planner is rule-based, so it needs no model or credentials. Each confirmed failure can become a Playwright test, saved only after it fails on the broken store and passes on the repaired one.

Run it with Python 3.12 or later and uv. Generated tests also need Node.js with corepack. Without it, runs still work and the tests are withheld.

~~~bash
uv sync
corepack pnpm install
uv run playwright install chromium
uv run argus-demo --fault checkout
uv run argus-demo
~~~

The first run fails and is release blocked. The second passes every case. Other faults are `catalog`, `overflow`, `shipping`, `names`, `keyboard` and `focus`. To use the dashboard instead, install PostgreSQL 16 or later and Docker, then start each part, giving the worker, API and dashboard their own terminals. The first command starts a private database in `.data/` and does not touch an installed server.

~~~bash
uv run argus-db start
uv run argus-worker
uv run fastapi run --host 127.0.0.1
corepack pnpm --dir apps/web build
corepack pnpm --dir apps/web start
~~~

The worker tests each site in a disposable container with no access to your files or network. Its first start builds the image and takes a few minutes. To test the demo stores without Docker, add `--no-container`.

Then open http://127.0.0.1:3000. API documentation is at http://127.0.0.1:8000/docs. To test your own site, open **Your websites**, prove that it is yours and choose **Test this website**. Argus only reads it and never submits forms. When calling the API directly, start with `POST /v1/session`.

To run everything in containers, copy `.env.example` to `.env`, set the password and use `docker compose up --build -d`. Argus is then at http://localhost. [Development](docs/DEVELOPMENT.md) explains how to host it on a server.

Each command-line run writes a report, screenshots and any generated tests under `artifacts/`.

## Where to start

| Reader | File | Decision it owns |
| --- | --- | --- |
| Anyone taking over the project | [PROJECT.md](PROJECT.md) | Full product brief, scope, experience and release criteria |
| Coding agents | [AGENTS.md](AGENTS.md) | Working rules and verification |
| Engineers | [Architecture](docs/ARCHITECTURE.md) | Components, data flow, interfaces and isolation |
| QA and engineering | [Testing](docs/TESTING.md) | Test design, scoring, verdicts and evaluation |
| Implementers | [Development](docs/DEVELOPMENT.md) | Build order, local setup and milestone checks |

SKILLS.md is reserved for the owner.

Start with a broken checkout and its working twin. Prove the same browser test can distinguish them before adding AI exploration.
