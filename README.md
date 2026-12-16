# AI Customer Support Agent

An AI support and operations agent for a simulated food-delivery platform. It investigates customer problems using verified backend data, answers policy questions with citations, takes a small set of permitted actions (tickets, cancellations, refunds) under backend-enforced rules, and hands off to humans when it should.

The point of the project is **safe resolution, not impressive answers**. The agent never states an order, payment or refund fact that it didn't read from a backend tool in the same run. Every action it takes goes through an API that enforces authorization, eligibility and idempotency on its own.

## Architecture at a glance

```mermaid
flowchart LR
    ui[Customer chat · Ops dashboard] -->|SSE| orch[ai-orchestrator<br/>Python · FastAPI · LangGraph]
    ui --> biz[business-api<br/>Go modular monolith]
    orch -->|tools, user's JWT| biz
    orch --> llm[Claude API]
    biz --> bizdb[(fooddelivery DB)]
    orch --> aidb[(aisupport DB<br/>+ pgvector)]
    orch --> redis[(Redis)]
```

| Component | Stack | Owns |
|---|---|---|
| `business-api` | Go 1.25, `net/http`, pgx | Orders, payments, refunds, restaurants, riders, tickets, auth, all business rules |
| `ai-orchestrator` | Python 3.12, FastAPI, LangGraph | Conversations, agent runs, tool log, knowledge base, prompts, evals |
| PostgreSQL 17 + pgvector | two databases, separate owners | Business data / AI data and embeddings |
| Redis | | Rate limits, per-conversation run lock, caches |
| Kafka (Week 6) | via transactional outbox | Domain events, async run resumption |

Read [docs/architecture.md](docs/architecture.md) for the full design.

## Quick start

Prerequisites: Docker Desktop (about 1 GB free for this stack), Go 1.25+, Python 3.12+.

```bash
docker compose up -d --build --wait     # Postgres, Redis, migrations, both services
curl localhost:8090/readyz              # business-api
curl localhost:8000/readyz              # ai-orchestrator (API docs at localhost:8000/docs)
docker compose down                     # stop (add -v to wipe data)
```

| Service | Host port |
|---|---|
| business-api | 8090 |
| ai-orchestrator | 8000 |
| PostgreSQL | 55432 (user `postgres`, password `postgres_dev`) |
| Redis | 56379 |

Ports are deliberately non-default so the stack can run alongside other local projects. Override them in `.env` (see [.env.example](.env.example)).

### Chat with Krisha (Week 2)

```bash
docker compose --profile dev run --rm seed-dev      # create the local eval customers (once)

TOKEN=$(curl -s -X POST localhost:8090/api/v1/auth/login -H 'content-type: application/json' \
  -d '{"email":"eval.basic@example.test","password":"eval-basic-pw-1"}' | jq -r .accessToken)
CONV=$(curl -s -X POST localhost:8000/v1/conversations -H "Authorization: Bearer $TOKEN" \
  -H "Idempotency-Key: $(uuidgen)" | jq -r .id)
curl -N -X POST localhost:8000/v1/conversations/$CONV/messages -H "Authorization: Bearer $TOKEN" \
  -H 'content-type: application/json' -d '{"content":"Hello!","clientMessageId":"demo-0001"}'
```

The stack uses a deterministic fake LLM by default (no key, no cost). For real replies, set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `.env`, then `docker compose up -d`.

### Running tests

```bash
cd backend/business-api && go vet ./... && go test ./...
go test -tags integration ./...                     # real Postgres, needs Docker

cd ai-orchestrator
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"    # .venv/bin on Linux/macOS
.venv/Scripts/python -m pytest && .venv/Scripts/ruff check .     # includes real-Postgres tests

cd evaluation                                       # eval cases: see evaluation/scenarios/README.md
python -m venv .venv && .venv/Scripts/pip install -e ".[dev]"
.venv/Scripts/python -m runner --validate-only      # free; the real run (python -m runner) needs the stack
```

## Repository layout

```
backend/business-api/      Go service: cmd/, internal/<domain>/, migrations/
ai-orchestrator/           Python service: app/, migrations/, tests/
contracts/                 OpenAPI specs (source of truth for business-api)
docs/                      requirements, architecture, database, API contracts, security, ADRs
infrastructure/database/   Postgres init (databases, roles, extensions)
.github/workflows/         CI: Go, Python, full-stack boot
```

Folders for `frontend/`, `simulator/`, `evaluation/` and `knowledge-base/` arrive in the weeks that need them.

## Documentation

| Document | Contents |
|---|---|
| [AGENTS.md](AGENTS.md) | Rules and test-first workflow for AI coding agents (`CLAUDE.md` imports it) |
| [docs/requirements.md](docs/requirements.md) | SRS: intents, FR/NFR with acceptance criteria, permission matrix, release blockers, scenario mapping |
| [docs/architecture.md](docs/architecture.md) | Context, containers, auth flow, message lifecycle, delayed-order graph, failure handling, deployment |
| [docs/database.md](docs/database.md) | ER diagrams, correctness constraints, state machines, retrieval query, migration rules |
| [docs/api-contracts.md](docs/api-contracts.md) | Conventions, error codes, orchestrator API and SSE events, tool registry, domain events |
| [contracts/business-api.openapi.yaml](contracts/business-api.openapi.yaml) | Business API contract |
| [docs/security.md](docs/security.md) | Trust boundaries, threat → control → test matrix, PII handling |
| [docs/adr/](docs/adr/) | Architecture decisions 0001–0008 |

## Roadmap

| Week | Milestone | Status |
|---|---|---|
| 1 | Requirements, architecture, schema, contracts, runnable skeleton, CI | ✅ Done |
| 2 | Basic chatbot: Claude integration, conversation history, streaming, structured output | ⏳ Next |
| 3 | RAG: ingestion, chunking, embeddings, hybrid search, citations | |
| 4 | Business endpoints + agent tools (contract-first), auth, seed data | |
| 5 | LangGraph workflows: delayed-order investigation, checkpointing, limits | |
| 6 | Actions: tickets, cancellation, refunds, idempotency, approvals, outbox + Kafka | |
| 7 | Customer chat and operations dashboard | |
| 8 | Tests and AI evaluation suite (200 cases), security suite, load tests | |
| 9 | Observability (OpenTelemetry, Langfuse, Grafana) and free-tier deployment | |
| 10 | Production simulation, failure drills, optimization, demo | |
