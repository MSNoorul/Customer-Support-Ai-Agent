# Design profile — AI Customer Support Agent

Read by the `krisha-system-design` and `krisha-ui-design` skills.

## Surfaces
| Surface | Path | Notes |
|---|---|---|
| customer chat | `frontend/customer-chat` | React + TypeScript, SSE chat (Week 7, not yet created) |
| ops dashboard | `frontend/operations-dashboard` | React + TypeScript (Week 7, not yet created) |

## Tokens
`frontend/palette.css`: the only source of colours, fonts and radii, shared by both surfaces. Use the variables, never a raw hex. Light theme only for now. Order status colours are always shown with a text label.

## Data
- Business types: `contracts/business-api.openapi.yaml`, `backend/business-api/migrations/`
- AI types: `ai-orchestrator/migrations/`, `ai-orchestrator/app/`
- Domain docs: `docs/requirements.md`, `docs/database.md`, `docs/api-contracts.md`

## Mockups
Frames: mobile 390×844, web 1440×900. Locale en-IN, currency ₹ (stored as paise), timezone Asia/Kolkata for display, UTC in storage.

## Reading list
- `AGENTS.md` — always (project rules and the test-first workflow)
- `docs/architecture.md` — always §1 Guiding rules; §5 for agent workflows; §6 for write actions
- `docs/requirements.md` — FR/NFR IDs, §6 permission matrix, §8 release blockers
- `docs/database.md` — any schema change
- `docs/api-contracts.md` + `contracts/business-api.openapi.yaml` — any endpoint or tool change
- `docs/security.md` — anything touching auth, tools, prompts, RAG or logging
- `docs/adr/` — before contradicting an earlier decision

## Architecture rules
- business-api (Go modular monolith) owns all business data and decisions. ai-orchestrator owns conversations, runs, KB and prompts.
- Each service connects only to its own database (`fooddelivery` / `aisupport`). No cross-database joins or foreign keys.
- The orchestrator reaches business data only through business-api HTTP endpoints, forwarding the user's JWT.
- Go domain packages under `internal/` talk through service interfaces, never through each other's tables.
- Events are published only through the transactional outbox (from Week 6).
- One LangGraph graph per intent with bounded steps. No open-ended tool loops.

## Hot zones
| Area | Extra step |
|---|---|
| Refunds, cancellations, compensation | Idempotency key + DB constraint + optimistic lock; duplicate and concurrent request tests; approval threshold test |
| Payment webhooks | HMAC verification; dedupe on provider event ID; out-of-order delivery test |
| Authorization | Not-owned → 404 test and cross-tenant test for every new endpoint |
| Prompts, tools, retrieval | Run the eval suite; add an injection case; check no PII reaches traces |
| Migrations | Forward-only; expand → backfill → contract for tables with data; `CONCURRENTLY` indexes alone in their own file |
| Analytics queries | Catalogue entry only, bound parameters, `analytics.*` views, read-only role |

## Patterns
| Need | Reuse | Where |
|---|---|---|
| HTTP routing, middleware | stdlib `net/http`, request ID + access log middleware | `backend/business-api/internal/httpapi/` |
| DB pool | pgx `pgxpool` | `backend/business-api/internal/platform/postgres/` |
| Health checks | `/healthz` (no dependencies) + `/readyz` (dependencies) | both services |
| Settings | env vars → `config.Load()` (Go), `Settings` (Python, pydantic-settings) | |
| Errors | RFC 9457 problem+json with a stable `code` | `docs/api-contracts.md` §1.1 |

## Review checklist
- Requirement IDs referenced; tests or eval cases cover every acceptance criterion
- Tests and eval cases were written before the implementation; none were weakened to pass
- Auth on every route; not-owned → 404; tenant filter applied
- Writes are idempotent and protected by a DB constraint
- No business fact reaches a reply without a tool result in the same run
- No secrets or PII in logs or traces
- Timeouts on every outbound call; bounded retries only for idempotent operations
- OpenAPI updated before the handler; generated code untouched

## Self-check
- New env vars added to `docker-compose.yml`, `.env.example` and the deploy config
- Times stored in UTC; money in paise
- Audit log entry for every business write, with `agent_run_id` when the agent made it
- Memory limit on any new container

## Environments
local (docker compose), demo (Render + Neon + Cloudflare Pages, from Week 9)

## Store
Design folder: `docs/design/` in the main folder (from a worktree: `"$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")/docs/design"`) · Committed: no (decisions go to `docs/adr/`) · Issues: GitHub (`gh`) once the repo is pushed
