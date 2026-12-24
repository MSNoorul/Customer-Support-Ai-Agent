---
name: krisha-new-task
description: >-
  Start and carry a piece of work on the AI Customer Support Agent from idea to a PR-ready worktree, the project's way: classify it, find or create the GitHub issue with requirement IDs, create a worktree, design first (krisha-system-design / krisha-ui-design) with approval in words, write the failing test or eval case first and see it fail for the expected reason, implement the minimum, run scripts/verify.sh and evals 3×, walk through, then hand off to krisha-pr for the review and the PR. Called by krisha-pr to start work; also works on its own. Use for "/krisha-new-task", "start issue #12", "build FR-12", "work on the RAG feature card", "add a tool for X". NOT for fixing a reported bug (see krisha-bug-fix), and NOT for opening the PR itself (see krisha-pr).
argument-hint: '[issue number | requirement ID | short description of the feature]'
---

# Start a new task

Target: $ARGUMENTS

Every change follows [AGENTS.md](../../../AGENTS.md): find the requirement,
write the failing test or eval first, implement the minimum, refactor, run the
whole suite. This skill puts that order into gates. **No production code
before Gate 4's failing test, and no non-trivial code before an approved
design.**

```
Gate 0  classify      type + trivial/non-trivial          → confirm with the user
Gate 1  issue         find or draft the issue             → user approves before gh issue create
Gate 2  worktree      .claude/worktrees/<type>-<issue#>-…  → report
Gate 3  design        system/ui design or "skipped: why"   → approval in words
Gate 4  build         red → green → refactor → verify → evals
Gate 5  handoff       krisha-walkthrough → krisha-pr (review, evidence, PR)
```

Questions go as plain numbered text with lettered options and a
recommendation. Collect all of a gate's questions into one message.

## Gate 0: classify

| Type | Branch prefix | Examples |
|---|---|---|
| Feature | `feat/` | A roadmap feature card, a new tool, a new endpoint |
| Fix | `fix/` | A small defect found while working. A reported bug goes to **krisha-bug-fix** |
| Docs | `docs/` | Docs, ADRs, runbooks |
| Infra / CI | `chore/`, `ci/` | Compose, Dockerfiles, workflows |
| Tests only | `test/` | New eval cases, missing coverage |
| Refactor | `refactor/` | No behaviour change; tests must stay unchanged |

**Non-trivial** means any of these. Non-trivial work needs a design at Gate 3.
- It touches auth, tools, prompts, graphs, RAG, money or refunds, migrations, or the OpenAPI contract.
- It adds an endpoint, a table, a tool or a node.
- It changes more than one service.

**Trivial**: docs, a typo, a one-function change with an obvious test.

Read the requirement first. Find the FR/NFR/Sxx in `docs/requirements.md` and,
for a roadmap item, its card in `docs/roadmap.md` §4.2 (Requirements, Tests
and evals first, ADR, Done). If no requirement fits, stop: the requirement
gets agreed in the issue before any code.

## Gate 1: the issue

1. Search first: `gh issue list --search "<keywords>" --state open` and
   `gh issue view <n>`. If one matches, confirm "is this the one?"
2. Otherwise draft a body and show it in full before creating:
   ```markdown
   ## Problem
   ## Requirement
   FR-xx / NFR-xx / Sxx (+ roadmap card Fn, if any)
   ## Proposed approach
   ## Acceptance criteria
   - [ ] <criterion from the requirement>
   - [ ] Test or eval case written first and seen failing for the expected reason
   - [ ] scripts/verify.sh green; evals 3× if agent behaviour changed
   ## Notes
   ```
3. Create only after the user approves in words:
   `gh issue create --title "<type>(<scope>): <summary>" --body-file <file>`.
   Then assign it to the user: `gh issue edit <n> --add-assignee @me`.

## Gate 2: worktree

Every task gets its own worktree. Never `git switch` or `git checkout -b` in
the main folder: another session may be working there.

```bash
scripts/worktree.sh <type>/<issue#>-<kebab>     # → .claude/worktrees/<type>-<issue#>-<kebab>
```

It starts from the latest `origin/main`, copies `.env` and the local Claude
settings, and builds the Python venvs. That takes a few minutes, so run it in
the background and start the design meanwhile; if it is cut off, run it again
and it carries on. Git makes the branch as part of this, because a PR
needs one; the contributor never handles it.

**From here on, work only inside the worktree** (the EnterWorktree tool with
its `path`, or `cd`). Confirm with `git branch --show-current` before the first
edit. Changes sitting uncommitted in the main folder aren't in the worktree: if
the task needs them, ask how to bring them over.

**One Docker stack.** All worktrees share the `ai-support` containers, ports and
database, so only one can run the stack at a time. Before
`docker compose up -d --build`, ask if another worktree is using it.

## Gate 3: design first

| The change | Do |
|---|---|
| Backend, agent, schema, API, infra, non-trivial | `/krisha-system-design <issue#>` |
| A screen or component | `/krisha-ui-design <what>` |
| Both | Both. They are reviewed together on one page |
| Trivial | Write `Design skipped: <reason>` in the issue |

Screens take their colours only from `frontend/palette.css`.

Designs are saved in the **main folder's** `docs/design/`, so they outlive the
worktree. That folder is gitignored, so also offer to post the approved design's
summary on the issue, where the reviewer can check the diff against it.

No code until the design is **approved in words**. "Looks fine" about a
different question is not approval. Anything the design doesn't name, such as
a new file, endpoint or table, goes back for approval before it's built.

Learning mode is the contributor's choice. Offer it once:
`Want /krisha-learn on this design first, to be quizzed on the trade-offs? A) yes B) no, build`.

## Gate 4: build

1. **Red.** Write the test or eval case from the acceptance criteria:
   - Go unit (table-driven, next to the code), or Go integration
     (`-tags integration`, real Postgres) for repositories, constraints,
     idempotency and authz
   - Python unit with the fake LLM and fake HTTP
   - an eval case in `evaluation/scenarios/` for agent behaviour (format in
     AGENTS.md; security and business-fact cases must pass 3/3)

   Run it and **show the failure**. It must fail for the expected reason, not
   because of a compile error, an import error or a typo.
2. **Contract first** for API changes: edit `contracts/business-api.openapi.yaml`,
   then `go generate ./internal/api`. Never hand-edit `*.gen.go`.
3. **Migrations**: a new forward-only `NNNNNN_name.up.sql`. Never edit an applied migration.
4. **Green.** Implement the minimum. Re-run, and show the pass.
5. **Refactor** with the tests green. Remove scaffolding and debug prints.
6. **Verify.** Run `scripts/verify.sh`. Use `--full` if the change touched the
   DB, auth, compose or Dockerfiles. Read `.verify-report.md`; a SKIP is not a PASS.
7. **Evals**, if `ai-orchestrator/app/{prompts,graphs,llm,guardrails,tools}` or
   `evaluation/scenarios` changed: run on the stack with a real LLM, 3 runs per
   case, paced for the free tier (`python -m runner --filter <id>`). Keep the
   summary for the PR.

Check against the rules as you go: the LLM proposes and business-api decides
(1); facts only from this run's tools (2); the user's JWT on tool calls (3);
404, not 403 (4); `Idempotency-Key` plus a DB constraint (5); paise and UTC (6);
no PII in logs (9); the run budget (10); never weaken a test (11).

## Gate 5: handoff

1. `/krisha-walkthrough`. The contributor should be able to explain every file.
2. Hand off to `/krisha-pr`, stage Raise. It reviews the change (with `/simplify`
   and the architecture review when it's large), collects evidence, runs the
   understanding quiz and opens the PR. Don't run those reviews here as well.

## Handoff report

First line: `done`, `blocked: <reason>`, or `needs-decision: <question>`.

| Claim | Verified or assumed | Evidence |
|---|---|---|
| Issue #n with requirement IDs | | link |
| Worktree | | path |
| Design approved / skipped | | doc path or reason |
| Test seen failing first | | the failing line |
| Now passing | | test output |
| verify.sh (fast / full) | | `.verify-report.md` |
| Evals 3× (if agent changed) | | runner summary |
| Scaffolding removed | | `git diff --stat` |

## Gotchas

- **Green on the first run means the test is wrong.** A test that passes
  before the change proves nothing. Fix the test, not the expectation.
- **A test or eval that seems wrong**: stop, explain why, and let the author
  or maintainer decide (rule 11). CI blocks edited eval cases without the
  `eval-change-approved` label.
- **SQL mocks.** Database behaviour is only proven against real Postgres. Don't mock it.
- **Shared database.** A migration run from one worktree stays in the shared dev
  database, and another worktree's stack may then refuse to start. Resetting it
  (`docker compose down -v`) wipes the data for every worktree: ask first.
- **Unrequested scope.** Extra endpoints or "while I'm here" refactors lower
  the review score. Open a follow-up issue instead.
- **Free-tier evals.** Gemini 429s are rate limits, not failures; re-run paced.
- **Business rules in prompts.** If the safety of the change depends on the
  prompt saying "don't", the rule belongs in Go.

## Related

krisha-system-design · krisha-ui-design · krisha-explain · krisha-learn ·
krisha-review · krisha-security · krisha-walkthrough · krisha-pr ·
krisha-bug-fix (for reported bugs)
