# CI: what runs, why, and how to fix it

Three workflows. Branch protection on `main` requires three checks: **`ci-gate`**, **`pr-description`** and **`review-score`**.

```mermaid
flowchart LR
    subgraph pr[On every pull request]
        ci[ci.yml] --> gate{{ci-gate}}
        prc[pr-checks.yml] --> desc{{pr-description}}
        prc --> score{{review-score}}
    end
    subgraph night[Nightly on main]
        n[nightly.yml] --> full[full ci.yml]
        n --> audit[dependency audit]
        n --> evals[real-LLM evals, 3 runs]
    end
    gate & desc & score --> merge([merge allowed])
```

## Why these checks, for an AI agent

An agent project needs three kinds of checks. Each kind runs where it's cheap and reliable:

| Kind | What it proves | Where | Cost |
|---|---|---|---|
| **Deterministic code checks** | Business rules, authz, idempotency, graph wiring, guards, tool wrappers | `ci.yml` on every PR. Unit tests use the **fake LLM** | Free, same result every run |
| **Behaviour checks (evals)** | What Krisha actually says and does with a real model: right tools, no invented facts, refusals, injection resistance | Contributor runs them locally (3×) for agent changes; `nightly.yml` runs them all on `main` | Costs tokens; results vary between runs, so we use 3 runs and pass thresholds |
| **Process checks** | The change is traceable to a requirement, tested first, shown working, and understood | `pr-checks.yml` reads the PR description; the maintainer scores it | Free |

A real LLM never runs on PR CI. PRs from forks can't see secrets (that's a security feature), PR evals would make every contributor's push cost money, and a flaky model would turn unrelated PRs red.

## ci.yml jobs

| Job | Runs when | Checks | Reproduce locally | Usual fix |
|---|---|---|---|---|
| Detect changed paths | always | Which areas changed, so unaffected jobs skip | — | — |
| business-api (Go) | Go or `contracts/` changed | gofmt, vet, `go test -race`, **contract in sync** (regenerated `types.gen.go` must match), integration tests on real Postgres, build | `scripts/verify.sh --full` | `gofmt -w .`; after changing the OpenAPI file run `go generate ./internal/api` |
| ai-orchestrator (Python) | `ai-orchestrator/` changed | ruff, format, pytest (fake LLM + testcontainers) | `scripts/verify.sh --full` | `ruff format .`, `ruff check --fix .` |
| evals (case files + runner) | `evaluation/` changed | Eval YAML is valid against identities/schema; runner unit tests | `scripts/verify.sh` | Fix the case file the error names |
| CI scripts and hooks | always | Tests for the gates themselves (`scripts/ci`, `.claude/hooks`) | `scripts/verify.sh` | — |
| Migrations forward-only | PRs | Applied migrations unchanged (rule 7); new files named `NNNNNN_name.up.sql` and numbered after the last one | `python scripts/ci/check_migrations.py --base origin/main` | Revert the edit; add a new migration instead |
| Secret scan (gitleaks) | always | No keys, tokens or private keys anywhere in the git history (config: `.gitleaks.toml`) | `pre-commit run gitleaks --all-files` | Remove the secret **and rotate it**. Rewriting history doesn't un-leak it |
| Dependency review | PRs | New or updated dependencies have no high-severity advisories | — | Pick a fixed version or another library |
| Stack boots (compose) | services or compose changed | Fresh DB, all migrations apply, both services become ready | `scripts/verify.sh --full` | `docker compose logs` |
| **ci-gate** | always | Every job above is green or skipped | — | Fix the job it names |

A skipped job counts as green. That is why path filters live in the `changes` job and `ci-gate` is the only required check from this workflow.

## pr-checks.yml jobs

| Job | Checks | Fix |
|---|---|---|
| **pr-description** | The template's sections are filled: a requirement ID; evidence (image/video, not needed for docs-only, an Actions run link for CI-only); Understanding with 60+ words; all required checklist boxes; a self-score; eval results when agent paths changed (`prompts/`, `graphs/`, `llm/`, `guardrails/`, `tools/`, `evaluation/scenarios/`). **Rule 11:** editing or deleting an existing eval case needs the `eval-change-approved` label; deleting a test file needs `test-change-approved`. Only maintainers can add labels | Edit the description; the check re-runs on edit. Locally: `python scripts/ci/check_pr.py --body-file body.md` |
| **review-score** | A maintainer label `score/N` with N ≥ 7 **and** an approving review of the current head commit, so a score never outlives new pushes (the repo owner's own PRs need only the label, since GitHub doesn't allow self-approval) | Address the review. Red until then on purpose: it means "waiting for review" |

The gate script runs from the **base** commit, not the PR, so a PR can't weaken its own gate. The PR body is untrusted input. It reaches the script only through environment variables, and the workflow uses `pull_request` (never `pull_request_target`), so fork PRs get a read-only token and no secrets.

## nightly.yml

| Job | Checks |
|---|---|
| full-ci | All of `ci.yml`, with no path skipping |
| Dependency audit | `govulncheck` (Go) and `pip-audit` (both Python services) over everything already in the tree |
| Evals on Gemini | Boots the stack with `LLM_PROVIDER=gemini`, seeds, runs every case 3 times, uploads the report. Skipped with a notice when the `GEMINI_API_KEY` secret isn't set |

Run it by hand from *Actions → nightly → Run workflow*; you can filter the eval cases (e.g. `S19`). A failed scheduled run emails the repo owner.

## Checks we'll add as the project grows

| When | Check | Why |
|---|---|---|
| v0.3 (tools) | **Route auth lint**: every business-api route has auth middleware or an allowlist entry with a reason | Rules 1 and 4 |
| v0.3 | **Tool registry ↔ OpenAPI**: every agent tool maps to an operation in the contract | Rule 8; tools can't drift from the API |
| v0.3 | OpenAPI lint and breaking-change diff against `main` | Contract-first (ADR-0006) |
| v0.5 (writes) | **Idempotency lint**: every write operation in the contract requires `Idempotency-Key` | Rule 5 |
| v1.0 | **PII log scan**: run the integration suite and fail if logs contain an unmasked phone, email or token | NFR-17, rule 9 |
| v1.0 | **Query budget**: seed a fixed volume, fail if list endpoints read more pages than a budget | NFR-01 without flaky timings |
| v1.0 | Maintainer-triggered PR evals: label `run-evals` starts evals through a protected environment that needs approval | Eval results on the PR itself, without exposing the key to forks |

Each new check ships with tests for itself, the same way `scripts/ci/` does today.

## Branch ruleset for `main` (maintainers)

- Require a pull request, 1 approval, and review from Code Owners.
- Require status checks: `ci-gate`, `pr-description`, `review-score`. Require branches to be up to date.
- Require linear history; squash merging only.
- Block force pushes and deletions.

The setup steps are in [maintainer-setup.md](maintainer-setup.md).
