# Reviewing pull requests

For maintainers and anyone helping review. The goal of a review here is twofold: keep `main` production grade, and make sure the contributor understands what they built. `/krisha-review <PR#>` runs these steps with you and drafts the review; you decide what gets posted.

## The flow

```mermaid
flowchart TD
    A[PR marked ready] --> B{CI green?<br/>ci-gate + pr-description}
    B -- no --> B1[Wait. The failing check says what to fix]
    B -- yes --> C[Read the description<br/>requirement · evidence · understanding · self-score]
    C --> D[Spot-check claims<br/>tests-first · evidence shows THIS change]
    D --> E[Review the diff by path<br/>AGENTS.md rules 1–11]
    E --> F{Sensitive paths?}
    F -- yes --> G[/krisha-security + evals locally/]
    F -- no --> H
    G --> H[Hard gates, then score 5 dimensions]
    H --> I{Score ≥ 7?}
    I -- yes --> J[Approve · label score/N · squash merge]
    I -- no --> K[Request changes with 1–3 concrete<br/>production-grade improvements]
```

## 1. Check CI and the description

- `ci-gate` and `pr-description` must be green. The job summary of `pr-description` lists what passed.
- Read the **Understanding** section first. If it's vague or reads like generated text, ask questions in the review before going further. The review is where the learning happens.
- Look at the **evidence**. Does the screenshot or recording show *this* change, on the local stack, with seeded data? No real tokens or personal data in it?
- Compare the **self-score** with your impression. A large gap is worth discussing.

## 2. Spot-check the claims

The checklist is self-reported, and `/krisha-pr` ticks a box only on evidence. Still, check one or two claims per PR yourself:

```bash
scripts/worktree.sh --pr <PR#>             # its own worktree, so your work is never touched
# Read the diff before going on: the next line installs the PR's code.
scripts/worktree.sh --pr <PR#> --venvs && cd .claude/worktrees/review-<PR#>
scripts/verify.sh                          # or --full for DB/auth/compose changes

# Tests-first: put the old implementation back, keep the new tests, and expect a failure.
git checkout origin/main -- <implementation files, not test files>
<run the new test>                         # must FAIL for the expected reason
git checkout HEAD -- .                     # restore
```

For agent changes, run the evals for the affected scenarios on your machine:

```bash
cd evaluation && .venv/Scripts/python -m runner --filter S04 --runs 3
```

## 3. Review the diff by path

| Path | Look for |
|---|---|
| `contracts/`, `internal/api/` | The contract changed first and the code was regenerated (rule 8). Error codes follow docs/api-contracts.md |
| `backend/**/migrations/` | Forward-only (CI checks); does a new constraint work against existing rows? |
| Go domain packages | Modules talk through interfaces, not each other's tables; 404 not 403 (rule 4); `Idempotency-Key` and a DB constraint on writes (rule 5); paise + currency (rule 6) |
| `app/auth`, `internal/auth` | JWT validation, no service credential that can read customer data (rule 3) |
| `app/prompts`, `app/graphs`, `app/llm`, `app/tools` | No business rule only in a prompt (rule 1); facts only from tool results (rule 2); run bounds (rule 10); evals ran 3× |
| `app/guardrails` | Masking before persisting or tracing (rule 9); injection handling |
| `evaluation/scenarios/` | New cases encode the requirement. Changed existing cases: rule 11, see below |
| `.github/`, `scripts/ci/` | No `pull_request_target`, no PR text interpolated into `run:`, secrets only in `nightly.yml` |
| Docs | Accurate against the code as it is today |

For a large PR (`python scripts/ci/pr_size.py`), review the architecture first: service boundaries, a match with the approved design, and accidental changes. `/krisha-review` has the questions.

Use `/code-review` for general correctness, and `/krisha-security` for auth, tools, prompts, RAG and money paths.

## 4. Rule 11 labels

CI blocks a PR that edits or deletes an existing eval case, or deletes a test file, until a maintainer adds `eval-change-approved` or `test-change-approved`. Add the label only when you agree that **the test was wrong, not the code**, and write down why in the review. "It was flaky" or "the model changed" is not enough on its own: fix the flakiness or the prompt instead.

## 5. Score and post

Apply the [hard gates and the five dimensions](pr-scoring.md). `/krisha-review` drafts the score table, the "to reach 7+" list and questions for the author. Edit it, then:

```bash
gh pr review <PR#> --approve --body-file review.md          # score ≥ 7
gh pr review <PR#> --request-changes --body-file review.md  # score < 7
gh pr edit <PR#> --add-label score/8
```

When the score is ≥ 7 and all three checks are green, **squash merge**. Check that the squash title follows `type(scope): summary (#issue)`.

## 6. After merging

- Close the issue if `Closes #N` didn't.
- If the PR finished a feature card, update its status in [docs/roadmap.md](../roadmap.md).
- A PR scoring 9–10 is a good candidate for a walkthrough in the group (`/krisha-walkthrough`).

## First-time contributors from forks

GitHub holds workflow runs from first-time contributors until a maintainer approves them (repository setting). Glance at the diff for changes to `.github/` or scripts before approving the run.

## Reviewing as a contributor

Anyone can review. Comment with questions and findings in the same format (`file:line`, what's wrong, when it fails, the fix). Only maintainers add `score/N` and rule-11 labels.
