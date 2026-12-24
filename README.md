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
| `business-api` | Go 1.26, `net/http`, pgx | Orders, payments, refunds, restaurants, riders, tickets, auth, all business rules |
| `ai-orchestrator` | Python 3.12, FastAPI, LangGraph | Conversations, agent runs, tool log, knowledge base, prompts, evals |
| PostgreSQL 17 + pgvector | two databases, separate owners | Business data / AI data and embeddings |
| Redis | | Rate limits, per-conversation run lock, caches |
| Kafka (Week 6) | via transactional outbox | Domain events, async run resumption |

Read [docs/architecture.md](docs/architecture.md) for the full design.

## Quick start

Prerequisites: Docker Desktop (about 1 GB free for this stack), Go 1.25+ (auto-downloads the pinned 1.26 toolchain), Python 3.12+.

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

The stack uses a deterministic fake LLM by default (no key, no cost). For real replies, uncomment the Gemini lines in `.env` (free key, [ADR-0010](docs/adr/0010-gemini-as-eval-stand-in.md)), or set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`, then `docker compose up -d`.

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
evaluation/                Eval runner and scenario cases (real LLM, 3 runs per case)
docs/                      requirements, architecture, roadmap, hosting, simulation, operations, ADRs
infrastructure/database/   Postgres init (databases, roles, extensions)
scripts/                   verify.sh (local pre-PR check), CI gate scripts
.github/                   CI, PR checks, nightly evals, PR/issue templates
.claude/                   krisha-* skills and hooks for Claude Code
```

`knowledge-base/` holds the policies for RAG ([format](knowledge-base/README.md)). Folders for `frontend/` and `simulator/` arrive in the versions that need them ([roadmap](docs/roadmap.md)).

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
| [docs/adr/](docs/adr/) | Architecture decisions 0001–0011 |
| [docs/roadmap.md](docs/roadmap.md) | Goals, modules, version ladder v0.1 → v2.1 with architecture per version, feature cards |
| [docs/hosting.md](docs/hosting.md) | Hosting options by stage and cost: local, free tier, ≤ $10/month |
| [docs/simulation.md](docs/simulation.md) | Simulating production: seeded states, synthetic customers, event chaos, fault injection |
| [docs/load-testing.md](docs/load-testing.md) | k6 load tests per scaling stage and how to record results |
| [docs/operations/](docs/operations/) | SLOs, alerts, runbooks, incident and postmortem templates, game days |
| [CONTRIBUTING.md](CONTRIBUTING.md) | How to contribute: setup, workflow, verification, PR evidence, scoring, skills |
| [docs/contributing/](docs/contributing/) | CI checks, PR scoring rubric, reviewing PRs, maintainer setup |

## Roadmap

| Version | Weeks | Milestone | Status |
|---|---|---|---|
| v0.1 | 1–2 | Requirements, architecture, runnable skeleton, CI; chatbot, auth, streaming, eval harness | ✅ Done |
| v0.2 | 3 | RAG: ingestion, chunking, embeddings, hybrid search, citations | ⏳ Next |
| v0.3 | 4 | Business endpoints + agent tools (contract-first), seed data | |
| v0.4 | 5 | LangGraph workflows: delayed-order investigation, checkpointing, limits | |
| v0.5 | 6 | Actions: tickets, cancellation, refunds, idempotency, approvals, outbox + Kafka | |
| v0.6 | 7 | Customer chat and operations dashboard | |
| v1.0 | 8–9 | 200-case eval suite, security suite, load baseline, observability, free-tier public demo | |
| v1.1 | 10 | Production simulation, failure drills, horizontal scaling | |
| v2.0+ | later | Extract refund-service (saga), autoscaling on k3d | |

Details, architecture per version and feature cards: [docs/roadmap.md](docs/roadmap.md).

## Contributing

Contributions are welcome, and the process is designed for learning. Start with [CONTRIBUTING.md](CONTRIBUTING.md). With Claude Code, run `/krisha-onboard`, pick a [`good first issue`](https://github.com/MSNoorul/Customer-Support-Ai-Agent/labels/good%20first%20issue), and `/krisha-pr` will help you open the PR. Every PR shows the change running locally, explains it in the contributor's own words, and gets a review score; 7/10 merges.

## License

[MIT](LICENSE)
