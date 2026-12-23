# System design: <title>

| Field | Value |
|---|---|
| Status | `DRAFT` · `IN_REVIEW` · `APPROVED` · `IMPLEMENTED` · `REJECTED` · `SUPERSEDED` |
| Version | v1 |
| Issue | #<N> |
| Type | feature · change · bug · schema · api · architecture · perf · infra · agent |
| Tier | lite · full |
| Risk flags | none · dispatch · payments · rider sessions · migration on prod rows · KYC · edge auth · old builds |
| Author | <git user.name> |
| Approved by | <name>, <YYYY-MM-DD HH:MM>, v<N> — notes: <…> |
| PR | #<N> (set at IMPLEMENTED) |

The four parts below match the four tabs of the review page. The review page
renders from the same content, so keep the two in step. Sections marked
**(lite)** are required on the lite tier. In a lite doc, write "n/a, checked"
under the others.

## 0. Decision (lite)

- **Problem:** what is wrong or missing, who it hurts, how often.
- **Acceptance criteria** (from the issue, word for word):
  - [ ] …
- **Root cause** (bugs): mechanism, `path:line`, evidence or **hypothesis**, and
  why it was possible.
- **Pick:** the chosen approach in one line, and why it wins.
- **Rejected:** each option with the reason in one clause. Always include the
  smallest change that meets the criteria.
- **You decide:** each open question, with a recommended answer.

---

## 1. Architecture

### 1.1 System context (full)

The services, apps, edge, schemas, Redis and third parties this touches, after
the change. New nodes use `:::new`, changed nodes `:::mod`. Each edge is one of
the kinds the principles allow: app/BFF → service through the edge; service →
its own store; service → event → another service. A direct
backend → backend edge is a design defect.

```mermaid
---
config:
  layout: elk
---
flowchart LR
  subgraph Apps
    A[<app>]
  end
  subgraph Edge
    C[edge: forward auth]
  end
  subgraph Services
    S[<service>]:::mod
    T[<consumer service>]
  end
  subgraph Postgres
    TB[(<schema.table>)]:::mod
    E[(events)]
  end
  X[[<third party>]]
  A -->|Connect| C --> S
  S --> TB
  S -->|<noun.past_verb>| E
  E -.->|Watch| T
  S -->|timeout + retry| X
  classDef new stroke:#2a9d5c,stroke-width:3px
  classDef mod stroke:#d9822b,stroke-width:3px
```

### 1.2 Flow (lite)

The main path, entry to end, as a sequence diagram. Add a `stateDiagram-v2`
when the change adds or moves a state.

```mermaid
sequenceDiagram
  participant A as <app>
  participant S as <service>
  participant E as events
  participant T as <consumer>
  A->>S: <Rpc> (via the edge)
  S->>S: write <schema.table> + record the write
  S->>E: emit <noun.past_verb> (same tx)
  E-->>T: Watch evt:<noun.past_verb> → fetch payload by id
  T->>T: write own state, idempotent on <key>
```

### 1.3 Components (lite)

| Component | Kind | Change | What |
|---|---|---|---|

### 1.4 Events

| Event | Change | Producer | Consumers (every one from the grep) | Idempotency key |
|---|---|---|---|---|

### 1.5 Third-party APIs and resilience

One row per external call (maps, payments, POS, push, SMS, KYC, storage, …).
Reuse the patterns the repo already has before inventing one (see the skill's
resilience table).

| API | Purpose | Called from | Timeout | Retry / backoff / jitter | Circuit breaker | Idempotency | Rate limit / quota | Connection pool | Fallback | Cost |
|---|---|---|---|---|---|---|---|---|---|---|

### 1.6 Design patterns

| Pattern | Where | Why | Evidence |
|---|---|---|---|

### 1.7 Agents (type `agent`)

| Agent | Framework | Model | Trigger | Prompt | Memory | Tools | Guardrails | Evals | Cost / run | Latency | Mastra provides |
|---|---|---|---|---|---|---|---|---|---|---|---|

### 1.8 Config and secrets

| Key | Config / secret | Default | Each environment (the profile lists them) | Reload |
|---|---|---|---|---|

---

## 2. API

One block per RPC, REST route, MCP tool, event handler or worker that is new or
changed. Method is one of `GET` `POST` `PUT` `PATCH` `DELETE` `RPC` (Connect)
`TOOL` (MCP) `EVENT` (Watch/Consumer) `WORKER`.

### `<METHOD>` `<pkg.v1.Service/Rpc or /path>` — NEW / MODIFY (lite)

- **Service:** … · **Auth:** scope, identity headers · **Edge route:** `path:line`
- **Request / response** (proto diff, new field numbers only):
  ```proto
  message XRequest { … }
  ```
- **Flow, entry to end (LLD, text diagram; │ sync, ┆ async):**
  ```text
   1  [app]        <step>                                   MODIFY
                   apps/<app>/<file>.ts:<line>
       │  Connect / HTTPS
       ▼
   2  [edge]       Edge forward auth validates the JWT
                   <edge routes file>:<line>
       │  identity headers
       ▼
   3  [<svc>]      One tx: state write + record + emit   NEW
                   services/<svc>/<file>.go:<line>
                   ├─ pgx pool from the SDK; tx < 5ms
                   └─ idempotent on <key>
       ┆  event → watcher  (async)
       ▼
   4  [<3rd party>] <call>
                   ├─ svc.Worker Concurrency(n) — n goroutines
                   ├─ timeout · attempts · backoff + jitter
                   ├─ breaker · connection pool
                   └─ fallback
  ```
- **Tool rules** (`TOOL` only): read / write · served at `/mcp/...` · who
  confirms a write · visible to which agents · tenant from the executor context.
- **Errors:** | Code | When |
- **Files:** | File | NEW / MODIFY / DELETE | Lines | What |
- **Migrations:** …
- **Events emitted:** …
- **Old clients see:** …
- **Tests:** …

---

## 3. Database

### 3.1 Entity relationships (full)

```mermaid
erDiagram
  PARENT ||--o{ CHILD : has
  PARENT {
    text id PK
    text org_id
    text new_col "NEW"
  }
```

### 3.2 Tables (lite when a table changes)

#### `<schema.table>` — NEW / MODIFY · owner `<service>` · rows today: <n> (observed / unknown)

| Column | Type | Null | Default | Change | Note |
|---|---|---|---|---|---|

| Index | Change | Serves query |
|---|---|---|

| Relation | Change |
|---|---|

- **Migration:** `services/<svc>/migrations/NNNN_<desc>.up.sql`
- **Backfill:** how existing rows meet the new constraint, in the same file.
- **Locks:** what the DDL locks and for how long on production's row count.
- **Down:** `.down.sql`, or why the change is forward-only.

---

## 4. Review

### 4.1 Verdict (lite)

Ready to approve · Approve with conditions · Not ready — and why, in one line.

### 4.2 Scores

| Dimension | Score | Why (with numbers) |
|---|---|---|
| Scalability | /5 | expected load, writes/s, query plans |
| Extensibility | /5 | what the next feature in this area needs |
| Reliability | /5 | failure and recovery |
| Security | /5 | tenant isolation, auth, PII |
| Operability | /5 | logs, metrics, runbook, rollback |

### 4.3 What breaks in production (lite)

Only verified findings: **CONFIRMED** (seen in code or data, with a ref) or
**PLAUSIBLE** (mechanism traced, not reproduced). Drop the rest here; list them
under 4.7.

Write for a reader who knows basic development but not distributed systems.
High risks first, each in this shape. Medium and low: one line each, at the end.

#### R1. <effect, not code> — High severity · CONFIRMED · <Approval condition>

**What is the problem?** 2–3 plain sentences.

**Real-world example:**
1. …
2. …

**What can break in production?**
- …

**How should we fix it?** (or **Proposed fix in the design**)
- …

Evidence: `path:line`

<Approval blocker until … — only when approval depends on it.>

#### Medium and low

| ID | Severity | Risk | Fix |
|---|---|---|---|

Always check: duplicate and out-of-order events, a crash between write and
event, concurrent writers, existing rows against new constraints, migration
locks, old app builds, a missing config key in one project, deploy order, a
third party that is down or slow, and the expected load.

### 4.4 Trade-offs

| Decision | Chose | Over | Gain | Cost |
|---|---|---|---|---|

### 4.5 Review checklist (lite)

| Check | pass / warn / fail / n.a. | Evidence |
|---|---|---|

### 4.6 Tests and rollout (lite)

| Covers | Test | File | Type | Fails first? |
|---|---|---|---|---|

Deploy order, flags per environment, over-the-air vs store build, rollback.

### 4.7 Unknowns and rejected findings

- ❓ …
- Rejected finding: … — because …

---

## Extra sections (only when the requirement needs them)

Same content as the page's `sections`, placed under the matching part above.

## Change log

| Version | Date (local) | Change | Re-approved by |
|---|---|---|---|
| v1 | | First draft | |
