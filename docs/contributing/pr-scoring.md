# How we score a pull request

Every PR gets a score out of 10. **7 or more is eligible to merge.** Below 7, the review lists what's needed to make the change production grade, and you push another round.

The score measures the change, not the person. Its job is to make "is this a valuable contribution?" a concrete conversation instead of a gut feeling. Everyone, the maintainer included, is scored the same way.

## Who scores

| Who | When | How |
|---|---|---|
| Contributor | Before opening the PR | Fills `Self-score: N/10` in the PR description. `/krisha-pr` walks you through it |
| Maintainer | During review | `/krisha-review <PR#>` proposes a score with a reason for each dimension. The maintainer edits it, posts the review and adds the label `score/N` |
| CI | On every label change and review | The `review-score` check passes only with a `score/N` label (N ≥ 7) **and** an approving review of the latest commit. A push after the review needs a fresh approval |

A big gap between self-score and review score is worth talking about. It usually means a misunderstanding about the requirement or about what "production grade" means here, which is exactly what this project is for learning.

## Hard gates (before scoring)

If any of these fails, the PR is not scored. Fix it first.

1. CI is green, including `pr-checks` (description, evidence, checklist).
2. None of the [release-blocking defects](../requirements.md#8-release-blocking-defects): cross-customer reads, duplicate refunds, facts not from a tool result, unapproved refunds above threshold, secrets or raw PII in logs.
3. No test or eval case weakened to get green ([AGENTS.md](../../AGENTS.md) rule 11).
4. No rule in AGENTS.md "Non-negotiable rules" broken. A rule you think is wrong is a discussion or ADR, not a quiet exception.

## The five dimensions (0–2 each)

### 1. Value and requirement fit

| 0 | 1 | 2 |
|---|---|---|
| No clear requirement, or solves a different problem | Linked to an FR/NFR/Sxx, but only part of the acceptance criteria are met, or extra unasked scope | Meets the acceptance criteria of the linked requirement fully, nothing more. Moves the [roadmap](../roadmap.md) forward |

### 2. Correctness and tests

| 0 | 1 | 2 |
|---|---|---|
| Untested, or tests that pass without the change | Happy-path tests; edge cases missing; tests written after the code | Test or eval written first and seen failing. Edge and failure cases covered (not found, timeout, duplicate, wrong owner). Real Postgres for DB behaviour; fake LLM in unit tests; evals 3/3 where the agent changed |

### 3. Production readiness

This is the dimension that most often keeps a PR below 7.

| 0 | 1 | 2 |
|---|---|---|
| Only works on the happy path | Errors are handled, but something is missing from the list → | Timeouts and retries follow [architecture §8](../architecture.md#8-failure-handling); writes are idempotent with a DB constraint; 404-not-403 on others' resources; money in paise; no PII in logs; the run budget is respected; it's observable (logs/metrics/trace spans where the design asks); it degrades gracefully when a dependency is down |

### 4. Design and code quality

| 0 | 1 | 2 |
|---|---|---|
| Breaks architecture boundaries (cross-module table access, business rule in a prompt, state in process memory) | Works within the architecture but is hard to read, duplicated, or over-engineered | Fits the existing patterns, is the simplest thing that meets the requirement, and records any decision with trade-offs as an ADR. Contract changed first for API changes |

### 5. Evidence and understanding

| 0 | 1 | 2 |
|---|---|---|
| No evidence, or the Understanding section is AI boilerplate | Screenshots present; explanation is generic or misses the risks | Screenshots or recording show the real flow; manual test steps are reproducible; the Understanding section explains how it works, what could break and which rules apply, in the contributor's own words. The contributor can answer review questions without re-asking an AI |

## Reading the score

| Score | Meaning | What happens |
|---|---|---|
| 9–10 | Production grade; others can learn from it | Merge. Consider it for the walkthrough in the group |
| 7–8 | Solid; minor follow-ups at most | Merge. Follow-ups become issues, not blockers |
| 5–6 | Works, but not production grade yet | Changes requested. The review names the 1–3 changes that would move it to 7+ |
| 0–4 | Wrong direction or too big | Close or split. Start from `/krisha-system-design` and agree on the design in the issue first |

## Topics to study

When a PR scores **below 7 or fails a hard gate**, the review also suggests 1–3 topics from [concepts.md](concepts.md). Each one must match a finding in that PR through the concept's **Suggest when** line. If nothing matches, the review says so and names the concept to add. A PR at 7 or more gets no topics.

## Docs-only and CI-only PRs

Same five dimensions, read differently:

- **Correctness and tests**: links work, commands were actually run, CI changes have a green run.
- **Production readiness**: accuracy against the code as it is today, no stale claims, no secrets in examples.
- **Evidence**: a rendered preview link or a green Actions run instead of screenshots.

## Review comment format

`/krisha-review` posts the score in this shape, so every review reads the same:

```markdown
## Review score: 7/10 (self-score 8/10)

| Dimension | Score | Why |
|---|---|---|
| Value and requirement fit | 2 | Meets FR-03 acceptance criteria 1–3 |
| Correctness and tests | 1 | No test for the expired-token path |
| Production readiness | 1 | Timeout on the JWKS fetch missing (architecture §8) |
| Design and code quality | 2 | |
| Evidence and understanding | 1 | Understanding doesn't mention what happens when JWKS is down |

**To reach 7+** (or to make it stronger): 1. … 2. …
**Topics to study** (only below 7 or on a failed hard gate):
- [Concept](https://github.com/MSNoorul/Customer-Support-Ai-Agent/blob/main/docs/contributing/concepts.md#concept): `path/to/file:42` <what this PR missed>. Read: <the concept's "In this repo" or "Read" link>
**Questions for the author**: 1. … 2. …
```
