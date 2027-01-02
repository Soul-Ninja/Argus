<p align="center">
  <a href="https://argus-web.pages.dev"><picture><source media="(prefers-reduced-motion: reduce)" srcset="apps/site/og.png"><img src="docs/images/argus.svg" width="840" alt="The word Argus in big hand-inked letters with legs and a hundred eyes, which wake up, blink and follow small colourful bugs. A white cow naps on the left and a peacock stands on the right. Below it says: A hundred eyes on your website."></picture></a>
</p>

<p align="center">
  <a href="https://argus-web.pages.dev"><b>Try it live</b></a> &nbsp;·&nbsp;
  <a href="#test-every-push-on-github"><b>Add it to GitHub</b></a> &nbsp;·&nbsp;
  <a href="https://argus-web.pages.dev/reports/broken"><b>Read a real report</b></a>
</p>

<p align="center">
  <a href="https://github.com/Soul-Ninja/Argus/actions/workflows/argus.yml"><img src="https://github.com/Soul-Ninja/Argus/actions/workflows/argus.yml/badge.svg" alt="Result of the latest trial on GitHub"></a>
</p>

# Argus

**Argus tests a website the way a careful person would.** Give it an address. It opens the pages in a real browser, on a desktop and a phone screen, works out what the site is for, uses the features you choose and shows you what is broken, with proof.

It is named after Argus Panoptes, the giant from Greek myth with a hundred eyes.

<p align="center">
  <img src="docs/images/map.gif" width="840" alt="A recording of Argus testing a demo store. Five pages appear on a map, each linked to the page that led to it, while notes on the right say what Argus is doing. At the end the home page is marked with one fault: it is 294 pixels wider than a phone screen.">
</p>
<p align="center"><sub>A real test of the demo store in this repository, at twice the speed. The store has one planted fault, and the caterpillar sits on the page where Argus found it.</sub></p>

## How a test goes

1. **It looks around.** Argus follows links and opens menus to find pages, and you watch the map grow as it goes.
2. **It checks every page.** Each one is measured on a desktop and a phone screen. Anything that fails is tried again in a fresh browser window.
3. **It says what it understood.** An open AI model describes what the site is for, asks what it isn't sure about and suggests tests. You pick the ones you want and can add your own.
4. **It uses the features.** With your permission it clicks, types and reloads like a visitor would, while you watch. Each test ends as passed, failed, worth a look or not certain.

## What it looks for

Every page check has its own bug. The drawing shows the fault.

| &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; | Fault | What Argus checks |
| :---: | --- | --- |
| <img src="docs/images/bugs/loads.svg" width="96" alt="A ghost"> | **Dead page** | The page opens and isn't an error |
| <img src="docs/images/bugs/fits.svg" width="96" alt="A long caterpillar"> | **Too wide** | Nothing makes the page scroll sideways |
| <img src="docs/images/bugs/covered.svg" width="96" alt="A ladybird"> | **Covered button** | Nothing lies on top of a control |
| <img src="docs/images/bugs/keyboard.svg" width="96" alt="A grasshopper"> | **Skipped by Tab** | Controls can be reached with the keyboard |
| <img src="docs/images/bugs/focus.svg" width="96" alt="A firefly"> | **Lost focus** | You can see where the keyboard is |
| <img src="docs/images/bugs/names.svg" width="96" alt="A masked bug"> | **Nameless button** | A screen reader has something to say for each control and picture |
| <img src="docs/images/bugs/images.svg" width="96" alt="A butterfly"> | **Missing picture** | Every picture loads |
| <img src="docs/images/bugs/clipped.svg" width="96" alt="A worm"> | **Cut-off text** | Text isn't clipped by its box |
| <img src="docs/images/bugs/shift.svg" width="96" alt="A jumping bug"> | **Jumpy page** | Content stays in place while the page loads |
| <img src="docs/images/bugs/speed.svg" width="96" alt="A snail"> | **Slow server** | The server answers promptly |
| <img src="docs/images/bugs/interaction.svg" width="96" alt="A bug frozen in ice"> | **Frozen menu** | Menus and tabs open without the page hanging |

## Why you can believe a failure

AI models are sometimes sure of things that aren't true, so **a model's word is never enough to fail a test**. A failed feature test needs both of these:

- **Proof measured by code:** a control that did nothing, an error message, an error in the page or its server, or data that was gone after a reload.
- **Two fresh tries** that both went wrong.

Anything weaker is shown as worth a look. Suggested causes and fixes are labelled as guesses.

<p align="center">
  <img src="docs/images/verdicts.png" width="840" alt="Two reports side by side. Broken store: release blocked, 60 of 100, 108 of 110 checks passed. Fixed store: passed within scope, 100 of 100, 110 of 110 checks passed.">
</p>
<p align="center"><sub>The same store with a broken and a working checkout. Read the full reports: <a href="https://argus-web.pages.dev/reports/broken">broken</a>, <a href="https://argus-web.pages.dev/reports/fixed">fixed</a>.</sub></p>

**Measured, with its limits.** On 15 small pages with one planted fault each, the page tester found 14 in each of three runs and raised no alarm on 15 clean copies. The pages and the checks have the same author, some checks were written after earlier misses, and three of the faults needed a test written by the site's owner, so expect less on a real site. This measures the version that runs on GitHub, not the AI. [Testing](docs/TESTING.md#measured-results-frontend-v1) has every condition.

## Use it

### Watch it in your browser

Sign in at **[argus-web.pages.dev](https://argus-web.pages.dev)** with GitHub, which is asked for no permissions, and give an address. Only test websites that are yours or that you have permission to test.

It runs entirely on free plans that everyone shares, which is enough for about three full tests a day. When too little credit is left to use the features, Argus says so before it starts.

### Test every push on GitHub

This way has no daily limit from Argus and uses no AI. GitHub builds and starts your site, and Argus tests that copy. Save this as `.github/workflows/argus.yml`, with your own build and start commands:

```yaml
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
```

`settings` is optional. It names a file that says what should happen on your site:

```json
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
```

The verdict appears on the workflow run's summary page, and the full report is under Artifacts. [Development](docs/DEVELOPMENT.md#github-action) describes every setting.

> [!IMPORTANT]
> Argus performs these steps for real, so use test data and never a live database, payment or email service. In a public repository, anyone signed in to GitHub can download the report.

## How it is built

```mermaid
flowchart LR
  you([You]) --> site["Website<br/>plain HTML, CSS, JavaScript"]
  site --> worker["Argus service<br/>Cloudflare Worker"]
  worker --> store[("Accounts and results<br/>SQLite in a Durable Object")]
  worker <--> browser["Real Chromium<br/>Cloudflare Browser Run"]
  worker <--> ai["Open AI models<br/>Workers AI"]
  browser <--> target(["The website being tested"])
```

| Part | Built with | Where |
| --- | --- | --- |
| Website and live map | HTML, CSS and JavaScript, with no framework and no build step | [apps/site](apps/site) |
| Live testing service | Cloudflare Workers, Durable Objects, Browser Run and Workers AI, driving Chromium over the DevTools protocol | [services/checker](services/checker) |
| Page tester and GitHub Action | Python and Playwright | [services/worker](services/worker), [action.yml](action.yml) |
| Self-hosted dashboard | Next.js, FastAPI, PostgreSQL and Docker | [apps/web](apps/web), [services/api](services/api) |

**The AI never touches the browser.** It proposes one step at a time from a fixed list, such as click, fill or reload. Code then checks that step and refuses payments, orders, invitations, signing out, leaving the site, and deleting anything Argus didn't make itself. Text from the tested website is treated as data, never as instructions. A test account's password is used for that run only, never stored, and never shown to the model.

**It doesn't sneak past protection.** If a firewall turns robots away, Argus stops and shows the owner how to let it in. It also follows the site's `robots.txt`.

[Architecture](docs/ARCHITECTURE.md) explains these rules in full.

## Run it on your computer

You need Python 3.12 or later and [uv](https://docs.astral.sh/uv/). Node.js with corepack is needed only for the generated tests. No AI, account or key is used.

```bash
uv sync
corepack pnpm install
uv run playwright install chromium
uv run argus-demo --fault checkout
uv run argus-demo
```

The first `argus-demo` tests a store whose checkout is broken and ends with **Release blocked**. It also writes a Playwright test for the fault, kept only because it fails on the broken store and passes on the working one. The second tests the working store and ends with **Passed within scope**. Results and screenshots go to `artifacts/`.

Other faults to try are `catalog`, `overflow`, `shipping`, `names`, `keyboard` and `focus`.

<details>
<summary><b>Run the dashboard as well</b></summary>

<br>

Install PostgreSQL 16 or later and Docker. The first command starts a private database in `.data/` and doesn't touch an installed server. Give the worker, the API and the dashboard their own terminals.

```bash
uv run argus-db start
uv run argus-worker
uv run fastapi run --host 127.0.0.1
corepack pnpm --dir apps/web build
corepack pnpm --dir apps/web start
```

Then open http://127.0.0.1:3000. The API documentation is at http://127.0.0.1:8000/docs.

The worker tests each site in a disposable container with no access to your files or network. Its first start builds the image and takes a few minutes. To test the demo stores without Docker, add `--no-container`.

To test your own site, open **Your websites**, prove that it is yours and choose **Test this website**. Here Argus only reads the site and never submits forms. When calling the API directly, start with `POST /v1/session`.

To run everything in containers instead, copy `.env.example` to `.env`, set the password and use `docker compose up --build -d`. Argus is then at http://localhost.

</details>

## Read more

- [Project](PROJECT.md): what Argus is for and what is left out
- [Architecture](docs/ARCHITECTURE.md): the parts, the safety rules and what is stored
- [Testing](docs/TESTING.md): how results are scored and measured
- [Development](docs/DEVELOPMENT.md): every command, every setting and how to publish
- [Design](DESIGN.md): the giant, the cow, the peacock and the bugs
