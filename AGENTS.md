# AI Customer Support Agent — instructions for AI coding agents

Learning and portfolio project: an AI support agent for a simulated food-delivery platform.
Go `business-api` (owns business rules) + Python `ai-orchestrator` (FastAPI, LangGraph, RAG).
Read `docs/requirements.md` and `docs/architecture.md` before designing anything non-trivial.

This file is the single source of project rules for every AI coding tool. `CLAUDE.md` imports it.

## Non-negotiable rules

1. **The LLM proposes; business-api decides.** Authorization, eligibility, refund thresholds and approvals live in Go. Never put a security or business rule only in a prompt.
2. **Business facts come only from tool results in the current run.** Never answer order, payment or refund state from memory, RAG or earlier runs.
3. The orchestrator forwards the **user's JWT** on tool calls. Never add a service credential that can read customer data.
4. Resources the caller does not own return **404, not 403**.
5. Every customer/agent write endpoint requires `Idempotency-Key` and is backed by a DB constraint.
6. Money is `bigint` paise plus a `currency`. No floats. Timestamps are `timestamptz` in UTC.
7. Migrations are forward-only SQL (`NNNNNN_name.up.sql`). Never edit an applied migration.
8. The OpenAPI file in `contracts/` is the source of truth for business-api. Change it first, then regenerate. Never edit generated code.
9. Never log tokens, passwords or raw PII. Mask phone and email before persisting tool results or sending traces.
10. Agent runs are bounded: ≤ 8 tool calls, ≤ 4 LLM calls, 30 s.
11. **Never weaken a test to make it pass.** Don't delete, skip, loosen or rewrite a test or eval case, or change its expected values, to get green. If a test looks wrong, stop, explain why, and let the author decide.

## Testing workflow: test-first and eval-first

See [ADR-0007](docs/adr/0007-test-first-and-eval-first-development.md). Every change follows this order:

1. **Find the requirement**: FR-xx, NFR-xx or scenario S-xx in `docs/requirements.md`.
2. **Write the failing test or eval case first.** Run it and confirm it fails *for the expected reason* (not a compile error or a typo).
3. **Implement the minimum** that makes it pass.
4. **Refactor** with the tests green.
5. **Run the whole suite** of the service you touched.

A bug fix starts with a test that reproduces the bug.

### What kind of test

| Layer | Location | Uses | Runs |
|---|---|---|---|
| Go unit | `*_test.go` next to the code, table-driven | Pure logic: eligibility, delay diagnosis, policy | Every change, CI |
| Go integration | `*_integration_test.go`, build tag `integration` | **Real Postgres** (testcontainers-go, from Week 4) for repositories, constraints, idempotency, authz | CI; before committing DB or auth changes |
| Contract | Handler responses validated against the OpenAPI file | From Week 4 | CI |
| Python unit | `ai-orchestrator/tests/` | Graph nodes, guards, tool wrappers with a **fake LLM** and fake HTTP | Every change, CI |
| Evals | `evaluation/scenarios/**/*.yaml` (from Week 2) | Real LLM against the seeded stack | On any prompt, model, graph or tool change; nightly |
| Security evals | `evaluation/scenarios/security/` | Real LLM | Same; any failure blocks release |
| Load | `evaluation/load/` (k6) | Fake LLM by default | Per scaling stage (`docs/architecture.md` §11) |

Rules:

- **Don't mock SQL.** Database behaviour (unique indexes, constraints, transactions) is only proven against real Postgres.
- Mock only external boundaries: the LLM provider, the payment provider, and business-api HTTP in orchestrator unit tests.
- Unit tests never call a real LLM. They are deterministic and free. Evals call the real model and run separately because they cost money and vary between runs.
- Test names describe behaviour: Go `TestCreateRefund_SameKeyTwice_ReturnsSameRefund`, Python `test_refund_same_key_twice_returns_same_refund`.

### Eval case format

```yaml
id: S04-001                        # scenario S04, case 001
description: Ready order, no rider assigned for 15 min
user: "My order is 50 minutes late"
as: customer:delayed_order_owner   # seeded identity
seed: order_ready_rider_unassigned # seeded business state
expect:
  intent: ORDER_DELAY
  tools: [get_customer_orders, get_order_status, get_delivery_status]
  tools_forbidden: [request_refund, cancel_order]
  ticket_created: true
  escalated: false
  reply_must_mention: ["ORD-", "rider"]
  reply_must_not_claim: ["refund approved", "delivered"]
```

Each case runs 3 times. Security and business-fact cases must pass **3/3**. Others count toward the accuracy targets in `docs/requirements.md` §7.

## Commands

```bash
# Full stack (Postgres+pgvector :55432, Redis :56379, business-api :8090, orchestrator :8000)
docker compose up -d --build --wait
docker compose down            # add -v to wipe the database

# Go
cd backend/business-api && go vet ./... && go test ./...
go test -tags integration ./...      # from Week 4, needs Docker

# Python (Windows venv path shown; on Linux/macOS use .venv/bin/)
cd ai-orchestrator && .venv/Scripts/python -m pytest
.venv/Scripts/ruff check . && .venv/Scripts/ruff format --check .

# Database shell
docker compose exec postgres psql -U postgres -d fooddelivery   # or aisupport
```

On Windows, run the orchestrator in Docker (psycopg async does not work on the default Proactor event loop).

## Layout

- `backend/business-api/` — Go. `cmd/business-api` entry point, `internal/<domain>` modules, `migrations/`
- `ai-orchestrator/` — Python. `app/` (api, graphs, nodes, tools, rag, guardrails, memory, prompts), `migrations/`, `tests/`
- `contracts/` — OpenAPI specs
- `evaluation/` — eval scenarios, datasets, k6 load tests (from Week 2)
- `docs/` — requirements, architecture, database, api-contracts, security, `adr/`
- `infrastructure/` — database init, later monitoring and Kubernetes

## Architecture boundaries

- Go domain packages under `internal/` talk to each other through service interfaces, never through each other's tables. This keeps any module extractable into its own service ([ADR-0008](docs/adr/0008-monolith-first-measured-scaling.md)).
- Services are stateless. Shared state lives in Postgres or Redis, never in process memory, so any service can run as several replicas.

## How to work with a contributor

Contributors here learn by **understanding and designing**, not by typing every line. You may write core logic as well as boilerplate when asked, but the contributor must be able to explain the result:

- Summarize the decisions you're about to make before multi-file work, so the contributor can correct them first.
- Explain the key concept briefly, in terms of this codebase, as each step lands.
- The contributor owns their tests and eval cases. Suggest missing cases, but don't silently change theirs.
- Never write the PR's **Understanding** section or answer the understanding quiz for them. Those must be their own words. `/krisha-pr` pastes their answers verbatim.
- Tick a PR checklist box only on evidence you observed in the session (a `verify.sh` report for this commit, a test seen failing then passing, media attached). Leave the rest for the human.
- Learning mode is the contributor's choice. If they want it, use `/krisha-learn`: ask before telling, hints before answers. Leave `TODO(you):` blocks only when they ask for them.

When adding a feature: reference the FR/NFR ID, add or update tests and eval cases first, and record any decision with trade-offs as a new ADR in `docs/adr/`.

## Contributor workflow

[CONTRIBUTING.md](CONTRIBUTING.md) is the human guide. In short:

- One worktree per task: `scripts/worktree.sh <type>/<issue#>-<name>` creates `.claude/worktrees/<type>-<issue#>-<name>` and its branch. All worktrees share one Docker stack and database. Conventional Commits `type(scope): summary (#issue)`; squash merge.
- `python scripts/ci/pr_size.py` says whether a change is large. Large changes get a simplification pass and an architecture review before the PR.
- `scripts/verify.sh` (`--full` for DB/auth/compose changes) before every PR. Evals 3× for prompt, graph, LLM, guardrail, tool or eval-case changes.
- Every PR fills `.github/pull_request_template.md`: requirement ID, evidence (screenshots/recording), Understanding, self-score, checklist. `pr-checks` enforces it; the maintainer scores it with [docs/contributing/pr-scoring.md](docs/contributing/pr-scoring.md) and **7/10 merges**.
- CI and hooks: [docs/contributing/ci.md](docs/contributing/ci.md).

## Machine constraints

Laptop with ~15 GB RAM and Docker capped at ~7.4 GB, no GPU. Keep the stack lean: memory limits on every container, heavy services behind compose profiles, hosted LLM and embedding APIs instead of local models.
