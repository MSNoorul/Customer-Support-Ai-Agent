---
name: krisha-review
description: >-
  Review and score a contributor's pull request to the AI Customer Support Agent as the maintainer: check CI and the pr-checks summary, audit the description and checklist, spot-check claims (re-run the new test against the old code to prove tests-first), review the diff against AGENTS.md rules 1–11 by path, evaluate the architecture (service boundaries, the approved design, accidental changes), run krisha-security on sensitive paths, decide which evals to run, apply the hard gates, score the five dimensions of docs/contributing/pr-scoring.md, and draft the review. Posts the review and the score/N label only after explicit approval. Use for "review PR 12", "score this PR", "is this mergeable", "/krisha-review 12". NOT for opening your own PR (see krisha-pr), and NOT for a security-only audit (see krisha-security).
argument-hint: '<PR number> | --self'
---

# Review and score a PR

Target: $ARGUMENTS

The score decides merge: **7/10 or more merges**, below 7 gets 1–3 concrete changes that move
it to production grade ([pr-scoring.md](../../../docs/contributing/pr-scoring.md)). This skill
drafts the review; the maintainer decides. **Nothing is posted, labelled or merged until the
maintainer approves in words.**

```
Gate 0 fetch ─ Gate 1 CI + description ─ Gate 2 spot-check claims ─ Gate 3 architecture + diff by path
  ─ Gate 4 security + evals ─ Gate 5 hard gates + score ─ Gate 6 draft → approval → post
```

Questions to the maintainer: plain numbered text with lettered options and a recommendation.

## Self mode (`--self`)

`/krisha-review --self` is the contributor's pre-PR check (called by krisha-pr Gate 1). It reviews the current branch against `origin/main` instead of a PR:

- Skip Gate 0 and Gate 1 (no PR, no CI yet). Read `.verify-report.md` instead, if present.
- Run `python scripts/ci/pr_size.py`. **Large**: Gates 2–5 in full. **Small**: Gate 3 only, with
  3.1's accidental-changes check and the path map; skip the rest of 3.1.
- Review `git diff origin/main...HEAD` plus uncommitted and new files.
- Output the findings and a **provisional** score with reasons, labelled "self-review, not the
  maintainer's score". The contributor can use it as their Self-score.
- Never post, label, push or comment anything in self mode.

## What CI already enforces (don't re-check; judge the rest)

| Invariant | CI job | What you still judge by hand |
|---|---|---|
| gofmt, vet, Go unit + integration tests | `ci.yml` → business-api | Do the tests test the behaviour, or just pass? Real Postgres for DB behaviour? |
| ruff, pytest (fake LLM) | ai-orchestrator | Are fakes used only at external boundaries (LLM, payment, business-api HTTP)? |
| Eval case files valid, runner tests | evals | Does a new case actually encode the requirement? Is `reply_must_not_claim` strong enough? |
| Applied migrations unchanged | migrations | Does a new migration work against existing rows (new CHECK / NOT NULL)? |
| No committed secrets | secrets (gitleaks) | Secrets in screenshots, test fixtures that look real, `.env.example` defaults |
| New deps without high CVEs | dependency-review | Is the new dependency needed at all? |
| Stack boots, migrations apply | stack | — |
| Description sections, checklist, requirement ID, evidence present, eval label rules | pr-checks → pr-description | Is the evidence real and does it show *this* change? Is Understanding the author's own and correct? |
| Score label ≥ 7 | pr-checks → review-score | That's you, in Gate 5 |

Trap: a skipped job is green. If `changes` decided a job was unaffected but the diff says otherwise, flag it.

## Gate 0: Fetch

```bash
gh pr view $PR --json number,title,author,body,labels,files,headRefOid,baseRefName,isDraft,closingIssuesReferences
gh pr checks $PR
gh pr diff $PR --name-only
# Its own worktree, so your work and the contributor's branch are never touched:
git fetch origin main
git fetch origin "+pull/$PR/head:refs/review/$PR"
git worktree add --detach ".claude/worktrees/review-$PR" "refs/review/$PR"
cd ".claude/worktrees/review-$PR" && python ../../../scripts/ci/pr_size.py   # large or small, and why
```

Work inside that worktree, but run the size check from the main folder's copy as shown: the PR
could have changed its own. Read a fork's diff before running any of its code, and before copying
`.env` into its worktree. When the review is done:
`git worktree remove .claude/worktrees/review-$PR && git update-ref -d refs/review/$PR`.

A draft PR: ask whether to review anyway (`A) wait for ready (recommended) B) review now`).

## Gate 1: CI and description

1. `gh pr checks`: list any failing check. A red `ci-gate` or `pr-description` means stop here:
   draft a short "fix CI first" comment with the failing items (from the pr-checks job summary:
   `gh run view <run-id> --log-failed`).
2. Read the body: requirement ID → open that FR/NFR/Sxx in `docs/requirements.md` and copy its
   acceptance criteria into your notes. Every criterion is checked in Gate 3.
3. Linked issue: does the PR do what the issue asked, no more? Unrequested scope lowers
   dimension 1.
4. Labels: `eval-change-approved` / `test-change-approved` must never be added just to make CI green.
   If the PR needs one, decide in Gate 3 whether the change to the test or eval is justified (rule 11).

## Gate 2: Spot-check the claims

Pick at least one claim and prove it.

- **tests-first**: the new test must fail on the old code. The restore step below throws away
  uncommitted edits, so `git status --porcelain` must be empty first. If it isn't, commit or stop.
  ```bash
  git diff --name-only origin/main...HEAD           # split into tests vs implementation
  git checkout origin/main -- <implementation files>
  <run only the new test>                            # expect FAIL, for the expected reason
  git checkout HEAD -- <implementation files>        # restore
  ```
  A test that passes on the old code proves nothing: Correctness ≤ 1.
- **verify / manual-test**: follow the "How I tested it" steps yourself on `docker compose up`
  (seed with `docker compose --profile dev run --rm seed-dev`). Does it behave like the screenshots?
- **evals**: the pasted summary names a model and pass counts. If the change touches prompts or
  graphs and the summary is from a different commit, ask for a re-run.
- **understanding**: compare the author's explanation to the code. A wrong explanation is a
  learning moment: put a question in "Questions for the author", don't just mark it down.

## Gate 3: Architecture, then the diff by path

### 3.1 Architecture review (large PRs, or whenever a boundary moves)

Read `docs/architecture.md` §1 and the profile's *Architecture rules*, then answer each with a
`path:line` or "checked, fine":

| Question | A finding looks like |
|---|---|
| **Boundaries.** Is each piece in the service and package that owns it? | A Go domain reading another's table; the orchestrator holding a business rule; a cross-database query |
| **Decisions.** Does business-api still decide, and the LLM only propose? | Eligibility or a threshold in a prompt or graph node |
| **Design match.** Does the diff match the approved design (issue, or the main folder's `docs/design/`)? | A file, table, endpoint, tool or config key the design doesn't name; a promised one missing |
| **Accidental changes.** Can every changed file be explained by the issue? | Reformatted neighbours, a deleted function, a debug print, a stray config or dependency, a behaviour change nobody mentioned |
| **Callers.** Does everything that uses the changed code still work? | A caller found by grep that the diff didn't update |
| **State and failure.** Several replicas, a slow dependency, the same request twice? | State in process memory; no timeout; a write without a constraint |
| **Simplicity.** Is there a smaller design that meets the same acceptance criteria? | A layer or option with one user |

No approved design on a non-trivial PR is itself a finding. A decision with trade-offs needs an ADR.
For accidental changes, ask what it was for before calling it wrong; name the file either way.

### 3.2 Diff by path

Read every changed file. Use this map to pick checks:

| Path | Check (AGENTS.md rule) |
|---|---|
| `backend/business-api/internal/auth/`, `ai-orchestrator/app/auth/` | Run krisha-security. JWT verified (sig, exp, aud, iss); no service credential reading customer data (3) |
| `backend/business-api/internal/<domain>/` | Business rules live here, not in prompts (1); ownership filter in every query and 404 not 403 (4); domains talk via interfaces, not each other's tables |
| any write endpoint | `Idempotency-Key` required + DB unique constraint (5); state transitions guarded in the transaction |
| money / time | `bigint` paise + currency, no floats; `timestamptz` UTC (6) |
| `*/migrations/` | New file only, `NNNNNN_name.up.sql`, forward-only (7); safe on existing rows |
| `contracts/`, `internal/api/types.gen.go` | Contract changed first; generated code regenerated, not hand-edited (8) |
| `ai-orchestrator/app/graphs/`, `prompts/`, `llm/` | Facts only from tool results of this run (2); run bounds ≤ 8 tools, ≤ 4 LLM calls, 30 s (10); no security rule only in a prompt (1) |
| `app/tools/` | Forwards the user's JWT (3); arguments validated; result masked before persisting (9) |
| `app/guardrails/` | Run krisha-security |
| logging anywhere | No tokens, passwords, raw phone/email (9) |
| `evaluation/scenarios/` | New cases follow the format in AGENTS.md; edited existing cases need a real reason (11) |
| tests | Not weakened, skipped or loosened (11); names describe behaviour |
| `.github/`, `scripts/ci/` | Run krisha-security's CI section; CI scripts have tests |
| `docs/`, ADRs | Accurate against the code today; decisions with trade-offs recorded as an ADR |

Then run a correctness pass on the diff (the built-in `/code-review`) and a simplicity pass
(`/simplify`-style: duplication, dead code, over-engineering). Keep only findings you can show.

Finding format, one block each:

```
[high|medium|low] path/to/file.go:42: what's wrong
  Fails when: <request, state, what the customer or operator sees>
  Fix: <the change>
```

Never invent findings. Add a "Checked and clean" list of what you looked at and found fine.

## Gate 4: Security and evals

- Auth, tools, prompts, RAG, guardrails, money paths, CI workflows: run **krisha-security** on
  the diff and merge its findings into yours.
- Agent paths changed: decide which eval cases to run locally (always the security set
  `evaluation/scenarios/security/` plus the cases for the touched scenario). Ask:
  `1. Run evals now? A) security set + touched scenarios on Gemini (recommended) B) full suite on Claude (costs money) C) skip, trust the pasted summary`

## Gate 5: Hard gates, then score

Hard gates (any fails → not scored; request changes): CI green · no release-blocking defect
(`docs/requirements.md` §8) · no weakened test or eval (rule 11) · no AGENTS.md rule broken.

Score each dimension 0–2 using the anchors in pr-scoring.md: Value and requirement fit ·
Correctness and tests · Production readiness · Design and code quality · Evidence and
understanding. Every score has a one-line reason tied to a finding or a criterion. For a docs-only
or CI-only PR, use that doc's "Docs-only and CI-only" reading.

Below 7: list the 1–3 changes that move it to 7+, most valuable first, each concrete enough
to act on. 7+: list optional follow-ups as future issues, not blockers.

## Gate 6: Draft, approve, post

Show the maintainer the full review in the pr-scoring.md format (score table, "To reach 7+",
"Questions for the author", findings, "Checked and clean"), then ask:

`1. Post? A) as written (recommended) B) edit first C) don't post`
`2. Verdict? A) approve (score ≥ 7) B) request changes C) comment only`

Only after an explicit answer:

```bash
gh pr review $PR --body-file "<scratchpad>/review.md" --approve | --request-changes | --comment
gh pr edit $PR --add-label "score/N"      # remove an older score/* label first
```

Merge policy: squash merge, and only when `ci-gate`, `pr-description` and `review-score` are all
green: `gh pr merge $PR --squash --delete-branch`. Ask before merging, even at 10/10.

## Gotchas

- **Self-score vs review score** differing by 3+ points is worth a sentence in the review: it
  usually means the requirement or "production grade" was understood differently.
- **Reviewing the wrong code.** Run everything from `.claude/worktrees/review-<PR#>`, and never commit
  review experiments to the contributor's branch.
- **This review changes nothing by itself.** Don't run `/simplify` on someone's PR: it edits files.
  Report the simplification as a finding.
- **Free-tier eval flakes** (429/503) are re-runs, not failures. Say which.
- **Labels are a gate.** Adding `eval-change-approved` is a review decision that needs a stated reason.

## Related skills

- `krisha-security`: the security pass in Gate 4.
- `krisha-walkthrough`: when the diff is large and you want the HLD/LLD first.
- `krisha-explain`: to understand an agent flow the PR changes.
- `krisha-pr`: what the contributor ran before you.
