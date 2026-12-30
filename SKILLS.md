# Development skills

**Status** — All entries are planned. Downloads, installation and verification are pending. The commands below are the proposed coding agent setup supplied by the project owner. Run them separately when setting up the project.

These skills guide coding agents during development. The deployed QA service uses its own browser runner. Use only relevant, available skills for each task. Check the installed skill instructions before use and report any missing capability.

## Required skills

| Skill | When to use it | Expected output |
| --- | --- | --- |
| Playwright CLI | Explore an authorized fixture, inspect DOM snapshots, manage browser sessions, take screenshots and debug traces | Reproducible steps and sanitized evidence |
| plan-test-coverage | Before implementing a journey | Map routes, states, viewports, risks and coverage gaps |
| generate-test-cases | After agreeing on coverage | Cases with prerequisites, actions and observable assertions |
| review-test-cases | Before automating cases | Identify duplicates, ambiguous expectations and missing edge cases |
| add-playwright-tests | Once cases have clear assertions | Runnable regression tests for broken and repaired fixtures |
| playwright-review-test-code | Before merging browser tests | Review selectors, isolation, waits and assertion quality |
| playwright-fix-flaky-tests | When repeated runs disagree | Identify the cause, fix it and verify repeated runs without weakening assertions |
| FastAPI | After the backend dependency is set up | Validated request and response models, async handlers and API boundaries |

## Supporting skills

| Skill | Priority | Use when |
| --- | --- | --- |
| Graphify | High | Mapping code dependencies, understanding existing architecture or estimating the impact of a change |
| Vercel React Best Practices | High | Implementing Next.js routes, React rendering and data fetching |
| shadcn | High | Building or reusing dashboard components |
| Impeccable | High | Reviewing product UI and polishing interactions |
| Web Design Guidelines | High | Checking accessibility, keyboard behavior and UI quality |
| Ponytail | Optional | Keep only if it helps the development workflow |

## Installation checklist

### 1. [Playwright CLI](https://playwright.dev/agent-cli/skills)

Run from the repository root when Node.js and npm are available.

~~~bash
npm install -g @playwright/cli@latest
playwright-cli install
playwright-cli install --skills
~~~

- [ ] Check that the playwright-cli project skill is installed and confirm the coding agent discovers it.
- [ ] Open a local fixture, capture a snapshot and screenshot, inspect a trace and close the session.

### 2. [QA testing collection](https://github.com/lespaceman/skills)

~~~bash
npx skills add lespaceman/skills
~~~

Select your coding agent and only these six entries. Leave Drisp-dependent exploration skills and the Drisp MCP server out of this setup.

- [ ] plan-test-coverage
- [ ] generate-test-cases
- [ ] review-test-cases
- [ ] add-playwright-tests
- [ ] playwright-review-test-code
- [ ] playwright-fix-flaky-tests

Confirm each selection in the coding agent. Use a checkout fixture to exercise planning, generation, review and automation. Investigate flakiness only when runs disagree.

### 3. [FastAPI](https://fastapi.tiangolo.com/ai-development/)

Set up FastAPI in the backend project first. Run the installer from that project with its environment active.

~~~bash
uvx library-skills install --skill fastapi --yes
~~~

- [ ] Confirm the coding agent discovers the skill and verify it matches the installed FastAPI version.

### 4. Supporting skills

- [ ] Confirm the source and installation scope for each high-priority skill before downloading it.
- [ ] Verify each installed skill appears in the coding agent. Record the source, version or commit, location and verification date here.
- [ ] Decide whether to keep Ponytail after trying the core workflow.

Mark an entry verified only after checking it locally. Keep uninstalled items pending.