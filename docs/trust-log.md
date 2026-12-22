# Trust log

## 2026-12-10 · Drop the "do not push, do not open PRs" line from AGENTS.md

- Case: `AGENTS.md` told agents never to push or open PRs (added with the first production version, PR 1, AICAP-1). That blocked the audit's dev-image refresh from reaching a PR. Affects only how agents work in this repo; undone by restoring the line.
- Proposal: agent (thread "Service-Updates ohne Breaking Changes", audit item 24) asked whether to push and open a PR despite the line.
- Decision: Daniel, "ai-capella: ich weiß nicht wo die regel in agents.md herkommt, nimm sie raus."; T3 thread "Audit-Entscheidungen", 2026-12-10.
- Scope: removing the line, and pushing this branch as a PR. Merging the PR is not covered.
- Rule: none.
- Link: this PR.

## 2026-12-10 · Merge of the dev and CI image refresh (PR 11)
- Case: PostgreSQL 17.11 -> 17.12 (patch) and Mailpit 1.27 -> 1.34.1 (minor) in `compose.yaml` and the CI service containers. Affected: developers and CI; production image and deploy path unchanged. If wrong: dev or CI containers or a CI suite fail; an existing local dev database keeps its data in its volume (17.12 documents conditional GIN reindex guidance; a revert does not undo index corruption that predates the update). Undone by revert.
- Proposal: agent in the "Audit-Entscheidungen" thread; cross-family review (GPT) "merge-ready", consequence call made stricter as above.
- Decision: Daniel, in the "Audit-Entscheidungen" thread: "generell dürfen agents nicht nur patches sondern auch minor-versionen updaten ohne fragen, wenn es keine braking changes gibt". The AGENTS.md change in this PR is his order: "nimm sie raus".
- Scope: standing permission for patch and minor updates with no breaking changes; applied to this PR's merge.
- Rule: none (standing permission; proposed as part of R4 in chefs-kitchen PR 52).
- Link: https://github.com/dasomji/AI-Capella/pull/11

## 2026-12-11 · Merge #12 (engine.io, ws, fast-xml-parser patch/minor, lockfile only) under R1

- Case: security sweep PR #12 refreshes only `package-lock.json`: engine.io 6.6.11 → 6.6.13 (GHSA-v775-f652-7rv6, GHSA-c8pq-854x-25q2), socket.io-adapter 2.5.8 → 2.5.9 with its nested ws 8.21.3 → 8.23.2 (GHSA-37g9-w4hg-h9qr), fast-xml-parser 5.12.0 → 5.12.1 (GHSA-7cfw-w2rf-f3jc) with its builder/naming patch releases. No manifest ranges, overrides, source or configuration change; no deployment exists for this repository.
- Proposal: audit run 2026-12-11; merge once the required CI is green on the exact head.
- Decision: rule R1 (dependency PRs, level 3) in the installed register, kitchen release 9d0f05a2ae.
- Scope: this PR only; squash merge after green required CI on the head carrying this entry.
- Rule: R1.
- Link: https://github.com/dasomji/AI-Capella/pull/12

## 2026-12-14 · Merge #13 (weekly dependency update) under R1
- Case: weekly dependency PR #13 changes only dependency versions in the `package.json` files and lockfiles (patch/minor). Held back after CI failures or the consequence check: all `@aws-sdk/*` and `@smithy/*` (a real S3 write test failed with ECONNRESET under @smithy/node-http-handler 4.14), `verovio` pinned at 6.3.0 (sanitizer round-trip test), and `@anthropic-ai/sdk` kept at ^0.122.0 in `functions/` (a 0.x minor bump is outside R1). No migration (schema-drift and `db:migrate` green). One behaviour change without config: better-auth 1.7.21+ logs a `sendVerificationEmail` failure and lets sign-up succeed instead of failing it (better-auth#12052). Cross-family consequence check (Claude Opus): stricter until the SDK bump was dropped; nothing deploys on merge (deploy workflow runs only on PRs and manual dispatch; no Railway or Coolify deployment), so only Daniel's development is affected today.
- Proposal: audit run 2026-12-14; merge once every CI job, including the `integration-browser` gate, is green on the exact head carrying this entry.
- Decision: rule R1 (dependency PRs, level 3) in the installed register, kitchen release 9d0f05a2ae.
- Scope: this PR only; squash merge after green CI on the head; an exact revert is covered on failure.
- Rule: R1.
- Link: https://github.com/dasomji/AI-Capella/pull/13

## 2026-12-22 · Merge #15 (security dependency fix) under R1

- Case: security PR #15 changes only `package-lock.json`: parse5 8.1.0 → 8.1.1 (patch; fixes GHSA-wp8c-jm64-5g84; entities already 9). The jsdom callers parse no untrusted HTML through it. Affected: development only, no deployment. Undone by an exact revert; nothing deploys on merge.
- Proposal: audit run 2026-12-22; cross-family consequence check (Claude Opus): agree, covered.
- Decision: rule R1 (dependency PRs, level 3) in the installed register, kitchen release 9d0f05a2ae.
- Scope: this PR only; squash merge after green CI on the exact head carrying this entry; an exact revert is covered on failure.
- Rule: R1.
- Link: https://github.com/dasomji/AI-Capella/pull/15
