---
name: krisha-walkthrough
description: >-
  Explain the work a session (or branch) did so the author can review it before a PR: the problem that existed, the approach and alternatives, HLD/LLD flow diagrams, API and database changes, and every changed file with a clickable ref. Use at the end of a session, before krisha-pr, or for "walk me through the changes", "explain what you did". NOT for a bug hunt or PR verdict (see krisha-review), NOT for quizzing (see krisha-learn).
allowed-tools: Read Grep Glob Bash PowerShell Write
argument-hint: '[optional: branch, worktree path, PR number, or "file" to also write a markdown copy]'
---

# Walk Through a Session's Work

Target: $ARGUMENTS

The reader is the author, about to open a PR on a change that touched many
files at once. They want to understand it fast: what was wrong, what was
changed, and why that way. Explain; do not review for bugs. Point at risks
only where a reviewer should look first.

## Step 1: Find the change set (never guess it)

The session's work may be committed, uncommitted, untracked, or in a
worktree that is not the current directory. Check all of these.

```bash
git worktree list                                  # did the session work in .claude/worktrees/<x>?
R=<repo or worktree path the work is in>
git -C "$R" fetch origin main --quiet
BASE=$(git -C "$R" merge-base HEAD origin/main)
git -C "$R" log --oneline $BASE..HEAD              # commits on the branch
git -C "$R" diff --stat $BASE                      # committed + uncommitted, vs base
git -C "$R" ls-files --others --exclude-standard   # untracked new files
```

If `$ARGUMENTS` names a PR: `gh pr view <n> --json title,body,files,headRefName`
and `gh pr diff <n>`. If the branch name or a commit names an issue (`#NNNN`),
read it with `gh issue view <n>` for the original problem statement.

The "why" comes first from this conversation (what the user asked, what was
found, what was tried and rejected). If the conversation does not hold it
(a fresh session), take it from the issue, PR body and commit messages, and
say so.

## Step 2: Sort the files by layer

| Layer | Paths | How to treat |
|---|---|---|
| Contract | `proto/**` | Read every hunk. This is the API. |
| Generated | `gen/**`, `*_pb.ts`, `*.pb.go` | Do not read. One line: "regenerated from proto". |
| Database | `services/*/migrations/*.sql` | Read every hunk. This is the DB design. |
| Backend | `services/*/**/*.go`, `pkg/**` | Read hunks; find the entry points (handlers, Watch/Consumer/Worker registrations in `main.go`). |
| Agent | `services/agent/**` | Same as backend. |
| Frontend | `apps/**`, `packages/**` | Read hunks; note which screen or BFF route. |
| Edge / deploy | `docker/**`, Caddy snippets, `.github/**`, `config/**` | Read; routing and config changes are easy to miss in review. |
| Tests | `*_test.go`, `*.test.ts(x)`, Maestro flows | List what each test pins. |
| Docs | `docs/**`, `*.md` | One line each. |

## Step 3: Read the old code and the new code

For each non-trivial hunk, read the before state as well as the diff:

```bash
git -C "$R" show $BASE:<path>          # the file as it was
git -C "$R" diff $BASE -- <path>       # what changed
```

The "problem before" section must cite the old code by path and line, not
describe it from memory.

## Step 4: Write the walkthrough

Use this template, in this order. Skip a section that has nothing in it, and
say "none" in one line rather than dropping it silently (API and DB above all).
Use ASCII diagrams: mermaid does not render in the terminal or the VS Code chat.
File refs are markdown links relative to the workspace root, for example
`[order.go:42](services/order/order.go#L42)`. For a file in a worktree, the
link includes `.claude/worktrees/<name>/`.

```
## TL;DR
Two sentences: what changed, and why.

## 1. The problem before
- Symptom (what the user/rider/customer/ops saw).
- Root cause, with file:line refs into the OLD code.

## 2. The approach
| Option | Pros | Cons | Picked |
One marked pick, and the reason it won.

## 3. HLD — components
ASCII box diagram: app -> Caddy -> service(s) -> Postgres / Redis / events.
Mark changed boxes with *, new boxes with +. Show evt: channels on arrows.

## 4. LLD — the flow
Before vs after, as two short sequence diagrams (ASCII), or one if only the
after is new. Under it, the key functions with file:line, in call order.

## 5. API changes
| RPC / route | New / changed / removed | Request / response fields | Proto ref | Callers |
Then: breaking for an app version already in a store? (removed or renumbered
field, changed type, new required behaviour).

## 6. Database changes
| Migration | Table | Column / index / constraint | Existing-row impact | Down file? |
Then: events emitted / consumed (evt:...), tenant scoping (org_id), and any
new job table or worker.

## 7. Files changed
Grouped by layer from Step 2. | File | What changed | Why |
Generated files as one row.

## 8. Tests
| Test | What it pins | Status |
Status is one of: observed red then green / observed green / not run.

## 9. Review this first
Reading order for the reviewer (3-6 files), the riskiest spot in each, and
❓ unknowns: what was not checked or not run. Never drop a ❓.
```

Keep the TL;DR, sections 1, 2 and 9 short. The tables carry the detail.
If the reply would pass about 150 lines, or `$ARGUMENTS` contains `file`,
also write the full walkthrough to the session scratchpad as
`walkthrough-<branch>.md` and give its full absolute path. Keep the terminal
reply to TL;DR, the HLD diagram, the API and DB tables, and section 9.

## Gotchas

- **Empty diff, but work was done.** The session worked in a worktree under
  `.claude/worktrees/`, and the current directory is main. Run
  `git worktree list` first and use the worktree as `$R`.
- **New files missing.** `git diff $BASE...HEAD` (three dots) shows only
  commits. Use `git diff $BASE` (working tree) plus `ls-files --others`.
- **Stale base.** Without `git fetch`, `origin/main` is old and the diff
  pulls in other people's merged work. Fetch, then merge-base.
- **Generated files swamp the summary.** `*.gen.go` (oapi-codegen output) can
  dominate the line count. Count it, then skip it.
- **Overclaiming tests.** Say "observed" only for a test run seen in this
  session. A test read but not run is "not run" (confirmed means observed).
- **Contract drift.** An endpoint change must start in
  `contracts/business-api.openapi.yaml` (AGENTS.md rule 8). Call it out in
  section 5 if code changed without the contract, or the contract without
  regenerating `types.gen.go`.
- **Migrations against real rows.** A new `CHECK`, `NOT NULL` or narrowed
  enum passes CI on empty DBs and fails on existing rows. Say in section 6
  whether the migration updates existing rows first. An edited
  already-applied migration breaks rule 7: flag it.
- **Hidden write paths.** A new write endpoint needs `Idempotency-Key` and a
  DB constraint (rule 5); a new tool must forward the user's JWT (rule 3).
  Mention it in section 9 as a place to look, without auditing it.
- **Prompt, graph or tool changes.** These need evals run 3 times (AGENTS.md
  eval workflow). Say whether they were run, and on which model.
- **Windows paths.** Usernames can contain spaces; quote every path in Bash.

## Verification

- Every file in `git diff --stat $BASE` plus the untracked list appears in
  section 7 (or in the generated row).
- Every migration file and every changed `.proto` file appears in sections 5
  and 6.
- Every file:line link opens the right line.
- Test status words match what actually ran in the session.
