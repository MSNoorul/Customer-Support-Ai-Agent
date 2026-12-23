---
name: krisha-new-task
description: >-
  Start and carry a piece of work on the AI Customer Support Agent from idea to a PR-ready branch, the project's way: classify it, find or create the GitHub issue with requirement IDs, branch, design first (krisha-system-design / krisha-ui-design) with approval in words, write the failing test or eval case first and see it fail for the expected reason, implement the minimum, run scripts/verify.sh and evals 3×, self-review, walk through, then hand off to krisha-pr. Use for "/krisha-new-task", "start issue #12", "build FR-12", "work on the RAG feature card", "add a tool for X". NOT for fixing a reported bug (see krisha-bug-fix), and NOT for opening the PR itself (see krisha-pr).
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
Gate 2  branch        <type>/<issue#>-<kebab>              → report
Gate 3  design        system/ui design or "skipped: why"   → approval in words
Gate 4  build         red → green → refactor → verify → evals
Gate 5  self-check    /simplify + krisha-review (self) + krisha-walkthrough → hand off to krisha-pr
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

## Gate 2: branch

`git fetch origin && git switch -c <type>/<issue#>-<kebab> origin/main`.
A worktree under `.claude/worktrees/` is fine if the user prefers one, but it
is never required. Don't start from a dirty tree: if `git status` shows
changes, ask what to do with them.

## Gate 3: design first

| The change | Do |
|---|---|
| Backend, agent, schema, API, infra, non-trivial | `/krisha-system-design <issue#>` |
| A screen or component | `/krisha-ui-design <what>` |
| Both | Both. They are reviewed together on one page |
| Trivial | Write `Design skipped: <reason>` in the issue |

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

## Gate 5: self-check and handoff

1. `/simplify` on the diff, then `/krisha-review --self`. Fix what's real and
   re-run verify if code changed. Ask before a second round.
2. `/krisha-security` when auth, tools, prompts, RAG or money paths changed.
3. `/krisha-walkthrough`. The contributor should be able to explain every file.
4. Hand off: `/krisha-pr`. It collects evidence, runs the understanding quiz and opens the PR.

## Handoff report

First line: `done`, `blocked: <reason>`, or `needs-decision: <question>`.

| Claim | Verified or assumed | Evidence |
|---|---|---|
| Issue #n with requirement IDs | | link |
| Branch | | name |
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
- **Unrequested scope.** Extra endpoints or "while I'm here" refactors lower
  the review score. Open a follow-up issue instead.
- **Free-tier evals.** Gemini 429s are rate limits, not failures; re-run paced.
- **Business rules in prompts.** If the safety of the change depends on the
  prompt saying "don't", the rule belongs in Go.

## Related

krisha-system-design · krisha-ui-design · krisha-explain · krisha-learn ·
krisha-review · krisha-security · krisha-walkthrough · krisha-pr ·
krisha-bug-fix (for reported bugs)
