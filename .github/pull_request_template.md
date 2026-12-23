<!--
Thanks for contributing! CI (pr-checks) reads this description, so keep the headings
and the **bold ids** in the checklist as they are. Tip: `/krisha-pr` in Claude Code
fills this in for you. It only ticks a box after it has seen the evidence.
Guide: docs/contributing/reviewing-prs.md · Scoring: docs/contributing/pr-scoring.md
-->

## What and why

<!-- Two or three sentences: the problem, and what this PR changes. Link the issue: "Closes #12". -->

## Requirement

<!-- The FR-xx / NFR-xx / Sxx this implements or fixes (docs/requirements.md). CI needs at least one. -->

## How I tested it

<!-- Commands you ran and manual steps on the local stack (docker compose up). Include the
     identity you logged in as (evaluation/identities.yaml) and what you sent to the agent. -->

## Evidence

<!-- Screenshots or a screen recording of it working locally (drag files into this box).
     Docs-only PRs are exempt. For CI-only changes, a link to a green Actions run is enough.
     Never include real tokens, passwords or personal data in a screenshot. -->

## Evals

<!-- Required if you touched prompts, graphs, LLM, guardrails, tools or eval cases.
     Paste the runner summary: model, cases, pass counts (each case runs 3 times). Otherwise "N/A". -->

## Understanding

<!-- In YOUR OWN words, without AI (CI expects at least 60 words here):
     1. How does the change work, end to end?
     2. What could break in production, and what protects against it?
     3. Which AGENTS.md rules or design decisions did this touch, and why does it follow them? -->

## AI usage

<!-- Which AI tools did you use, and for what? (e.g. "Claude Code wrote the repository layer; I wrote the tests.")
     Using AI is fine. We ask so reviewers know what to probe. -->

## Self-score

<!-- Score yourself with docs/contributing/pr-scoring.md. The reviewer gives the final score. -->
Self-score: ?/10

## Checklist

- [ ] **requirement**: linked to an FR/NFR/S-xx above
- [ ] **tests-first**: the new test or eval case failed before the change, for the expected reason
- [ ] **verify**: `scripts/verify.sh` passes locally
- [ ] **manual-test**: I ran it on the local stack and followed the steps above myself
- [ ] **evidence**: screenshots or a recording are attached (or the PR is docs-only)
- [ ] **understanding**: I wrote the Understanding section myself and can explain this change without AI
- [ ] **evals**: evals ran 3 times on the changed agent behaviour (leave unticked if no agent paths changed)
- [ ] **docs**: docs/ADR updated if behaviour or a decision changed (write "N/A" on this line if not)
- [ ] **no-secrets**: no secrets, tokens or raw PII in code, logs, fixtures or screenshots
