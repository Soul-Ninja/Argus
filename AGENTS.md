# Working in this repository

Read PROJECT.md first. Use docs/DEVELOPMENT.md to identify the earliest unfinished milestone. Read docs/TESTING.md before changing any result or score and docs/ARCHITECTURE.md before changing a service boundary. Leave SKILLS.md empty until the owner provides content.

## Before coding

- Inspect the actual tree and current changes. Preserve unrelated work. Proposed paths in the docs may not exist yet.
- Pick one observable behavior and a fixture that proves it. State the expected result, scope and affected contracts.
- Resolve conflicts in favor of the owner's latest requirements. Record material changes in the document that owns the decision.

## Implementation rules

- Keep browser actions typed, narrowly scoped and validated outside the model. Treat page text, repository content and model output as untrusted data.
- Never run arbitrary generated code on the host. Use isolated fixtures for tests. Never introduce live payments, real emails, destructive actions or writes to connected repositories.
- Keep secrets out of the browser stream, prompts, generated specs, logs and commits. Use synthetic accounts and sanitized evidence.
- Keep scoring deterministic. A failed interaction, a duplicate finding, an untested page and a runner failure must remain distinguishable.
- Make new provider integrations optional. Demo fixtures and scoring tests must work without paid credentials.

## Before handing off

Run relevant checks from the real manifests. For browser changes verify the broken and repaired fixture, then inspect the replay and report. For reporting changes check empty results and interrupted runs. Update commands and contracts in the same change. Report changed files, checks actually run, results, gaps and the next unfinished acceptance criterion. Never claim a test passed without execution evidence.
