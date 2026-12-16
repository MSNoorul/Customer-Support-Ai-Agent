# API contracts

| Contract | Source of truth | Consumers |
|---|---|---|
| business-api REST | [contracts/business-api.openapi.yaml](../contracts/business-api.openapi.yaml) | ai-orchestrator tools, ops dashboard, simulator |
| ai-orchestrator REST + SSE | This document (FastAPI also serves `/openapi.json`) | customer chat, ops dashboard, conversation driver |
| Agent tools | Tool registry, section 3 of this document | LangGraph nodes |
| Domain events | Section 5 of this document (from Week 6) | ai-orchestrator consumer |

The business API is **contract-first** ([ADR-0006](adr/0006-contract-first-openapi.md)). Change the OpenAPI file, regenerate, then implement. Never edit generated code.

## 1. Conventions (both services)

| Topic | Rule |
|---|---|
| Base paths | business-api: `/api/v1/...`; orchestrator: `/v1/...`. Breaking changes get a new version prefix |
| Auth | `Authorization: Bearer <JWT>` (RS256, 15 min, issued by business-api, verified via `/.well-known/jwks.json`) |
| Identity | Always from the token `sub`, never from the request body or the message text |
| Not owned | `404` with code `*_NOT_FOUND`. `403` only for a role that may never use the endpoint |
| Errors | `application/problem+json` (RFC 9457) with a stable `code` the agent branches on |
| Money | `{ "amountPaise": 50000, "currency": "INR" }`. Never floats |
| Time | RFC 3339 UTC (`2026-12-08T10:15:00Z`). Durations the agent needs (`minutesLate`) are computed by the server |
| Idempotency | `Idempotency-Key` header required on customer/agent writes. Same key + same body replays the stored response for 24 h; same key + different body returns `422 IDEMPOTENCY_KEY_REUSED`; a request still in progress returns `409 REQUEST_IN_PROGRESS` |
| Tracing | W3C `traceparent` propagated; `X-Request-Id` echoed on every response |
| Agent attribution | Orchestrator sends `X-Agent-Run-Id` on tool calls; written to `audit_log.agent_run_id` |
| Pagination | `limit` (≤ 100) + opaque `cursor`; responses return `nextCursor` |
| Rate limits | `429` with `Retry-After` |

### 1.1 Error codes

| Code | Status | Agent behaviour |
|---|---|---|
| `UNAUTHENTICATED` | 401 | Stop; ask the client to log in again |
| `FORBIDDEN_ROLE` | 403 | Refuse; log a security event |
| `ORDER_NOT_FOUND` | 404 | "I can't find that order on your account." Never confirm that it exists elsewhere |
| `REFUND_ALREADY_EXISTS` | 409 | Report the existing refund from `existing`; do not retry |
| `REQUEST_IN_PROGRESS` | 409 | Wait and re-read state; do not resend with a new key |
| `CONCURRENT_UPDATE` | 409 | Re-read and re-evaluate once |
| `NOT_CANCELLABLE` | 422 | Explain using the eligibility `reasonCode`; offer handoff |
| `REFUND_NOT_ELIGIBLE` | 422 | Explain; offer a ticket |
| `IDEMPOTENCY_KEY_REUSED` | 422 | Bug in the orchestrator; fail the run and alert |
| `VALIDATION_FAILED` | 422 | Bug in tool arguments; counts against tool-argument accuracy |
| `RATE_LIMITED` | 429 | Back off per `Retry-After` |
| `UPSTREAM_UNAVAILABLE` | 503 | "I couldn't verify that right now"; offer handoff |

## 2. ai-orchestrator API

All endpoints need a valid JWT: RS256 only, with `exp`, `iat`, `sub`, `aud` and `iss` required, and `sub` a UUID. Customer endpoints need the `CUSTOMER` role; a staff token gets `403 FORBIDDEN_ROLE`. Customers see only conversations where `owner_id = sub`; anything else is `404 CONVERSATION_NOT_FOUND`.

### 2.1 Customer chat

| Method | Path | Purpose | Since |
|---|---|---|---|
| `POST` | `/v1/conversations` | Start a conversation → `201 { id, status, createdAt }`. Requires `Idempotency-Key`; the same key returns the same conversation (`200`) | W2 |
| `GET` | `/v1/conversations?status=&limit=&cursor=` | List the caller's conversations, newest activity first | W2 |
| `GET` | `/v1/conversations/{id}` | Conversation with its last 100 messages (citations included) | W2 |
| `POST` | `/v1/conversations/{id}/messages` | Send a message; response is an SSE stream (2.2) | W2 |
| `POST` | `/v1/conversations/{id}/escalate` | Ask for a human → summary + ticket | W6 |
| `POST` | `/v1/conversations/{id}/close` | Close; later messages get `409 CONVERSATION_CLOSED` | W2 |
| `POST` | `/v1/messages/{id}/feedback` | `{ rating: UP\|DOWN, reason?, comment? }` | W7 |

Send-message request (both fields required; `content` 1–2000 characters, `clientMessageId` 8–128 characters):

```json
{ "content": "My order is 50 minutes late", "clientMessageId": "c-7f3a9e" }
```

`clientMessageId` is the idempotency key for a message:

- Same ID, same content, run finished → the stream replays the stored result (`run.started` + `message.completed`); no new run starts.
- Same ID, run still in flight → `409 RUN_IN_PROGRESS`.
- Same ID, different content → `422 IDEMPOTENCY_KEY_REUSED`.

A different message while a run is in flight also returns `409 RUN_IN_PROGRESS`. A run stuck for more than 45 s (for example after a crash) is aborted with a fallback reply on the next send, close or service start ([ADR-0009](adr/0009-run-lock-in-postgres.md)).

**Close** is idempotent by state: closing a closed conversation returns `200` with the same body, so it takes no `Idempotency-Key` (ADR-0009). It returns `409 RUN_IN_PROGRESS` while a run is working.

Orchestrator error codes (problem+json, as in 1.1):

| Code | Status | When |
|---|---|---|
| `UNAUTHENTICATED` | 401 | Missing, malformed, expired or wrongly signed token |
| `FORBIDDEN_ROLE` | 403 | Valid token without the role the endpoint needs |
| `CONVERSATION_NOT_FOUND` | 404 | Conversation missing or not owned by the caller |
| `CONVERSATION_CLOSED` | 409 | Message sent to a closed conversation |
| `RUN_IN_PROGRESS` | 409 | A run is already working on this conversation |
| `VALIDATION_FAILED` | 422 | Body or header fails validation (empty or too-long content, missing key) |
| `IDEMPOTENCY_KEY_REUSED` | 422 | `clientMessageId` or `Idempotency-Key` reused with a different body |

### 2.2 SSE stream

`Content-Type: text/event-stream`. Every event carries `runId`. The client renders `message.delta` progressively and treats `message.completed` as authoritative.

**Week 2 behaviour.** There are no tools yet, so no `status` or `tool.*` events are sent. The reply is generated in full, checked by the output guard, then sent as **one** `message.delta` followed by `message.completed`; token-by-token streaming returns in W5 with the grounding guard. `run.escalated` is not sent until tickets exist (W6); a request for a human gets an honest reply, and the conversation stays `ACTIVE`. Every `error` event comes with a persisted fallback reply, so the conversation history has no unanswered message.

**Open (W4):** `tool.started` / `tool.completed` must not expose internal tool names to customers (agent-spec AS-N04). They will carry a customer-safe label, and the internal name stays in the run detail (2.3).

| Event | Data | When |
|---|---|---|
| `run.started` | `{ runId, messageId }` | User message persisted |
| `status` | `{ text: "Checking your order…" }` | Before tool phases; safe, non-factual text |
| `tool.started` | `{ tool, seq }` | Tool call begins (tool name only, no arguments) |
| `tool.completed` | `{ tool, seq, status }` | `SUCCEEDED`, `FAILED`, `TIMEOUT`, `NOT_FOUND`, ... |
| `message.delta` | `{ text }` | Reply tokens |
| `message.completed` | `{ messageId, content, citations[], intent, escalated }` | Final, grounded reply |
| `run.escalated` | `{ ticketNumber, queue }` | Handed to a human |
| `error` | `{ code, message }` | `LLM_UNAVAILABLE`, `RUN_ABORTED`, ... The message is always user-safe |

```text
event: run.started
data: {"runId":"7b1e…","messageId":"a90c…"}

event: tool.completed
data: {"runId":"7b1e…","tool":"get_order_status","seq":1,"status":"SUCCEEDED"}

event: message.completed
data: {"runId":"7b1e…","messageId":"c11d…","content":"Your order ORD-100234 is ready at the restaurant, but a rider hasn't been assigned yet…","citations":[{"title":"Delivery delay policy","section":"Compensation"}],"intent":"ORDER_DELAY","escalated":false}
```

### 2.3 Operations (SUPPORT_AGENT, OPS_ADMIN)

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/v1/ops/conversations?status=ESCALATED&queue=` | Work queue |
| `POST` | `/v1/ops/conversations/{id}/takeover` | Pause the AI; status → `HUMAN` |
| `POST` | `/v1/ops/conversations/{id}/messages` | Human-agent reply |
| `POST` | `/v1/ops/conversations/{id}/release` | Hand back to the AI |
| `GET` | `/v1/ops/agent-runs/{runId}` | Run detail: intent, prompt versions, tool executions, tokens, cost, trace link |
| `POST` | `/v1/ops/ask` | Ask AI analytics (SSE, same events) |

### 2.4 Admin (OPS_ADMIN)

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/v1/admin/kb/documents` | Upload (multipart) and index |
| `GET` | `/v1/admin/kb/documents` | List with status and chunk counts |
| `POST` | `/v1/admin/kb/documents/{id}/reindex` | Re-chunk and re-embed |
| `POST` | `/v1/admin/kb/documents/{id}/retire` | Exclude from retrieval |
| `GET` | `/v1/admin/prompts` | Prompts with active version |
| `POST` | `/v1/admin/prompts/{name}/versions` | New draft |
| `POST` | `/v1/admin/prompts/{name}/versions/{v}/activate` | Activate (requires a passing eval run) or roll back |

### 2.5 Health

`GET /healthz` (process alive) and `GET /readyz` (aisupport DB reachable; later Redis too).

## 3. Agent tool registry

Each tool is a typed wrapper around exactly one business-api operation. The LLM sees the name, description and argument schema, never the URL or the token.

| Tool | Operation | Args | Tier | Timeout | Retries |
|---|---|---|---|---|---|
| `get_customer_orders` | `listMyOrders` | `active?` | AUTO | 3 s | 2 |
| `get_order_status` | `getOrder` | `order_ref` | AUTO | 3 s | 2 |
| `get_delivery_status` | `getOrderDelivery` | `order_ref` | AUTO | 3 s | 2 |
| `get_payment_status` | `getOrderPayment` | `order_ref` | AUTO | 3 s | 2 |
| `get_refund_status` | `listOrderRefunds` | `order_ref` | AUTO | 3 s | 2 |
| `get_restaurant_details` | `getRestaurant` | `restaurant_id` | AUTO | 3 s | 2 |
| `search_restaurants` | `searchRestaurants` | `q?, cuisine?, city?` | AUTO | 3 s | 2 |
| `create_support_ticket` | `createTicket` | `category, priority, subject, summary, order_ref?` | AUTO | 5 s | 2 (same key) |
| `create_complaint` | `createComplaint` | `order_ref, complaint_type, details, items?` | AUTO | 5 s | 2 (same key) |
| `check_cancellation_eligibility` | `getCancellationEligibility` | `order_ref` | AUTO | 3 s | 2 |
| `cancel_order` | `cancelOrder` | `order_ref, reason` | VALIDATED | 5 s | 2 (same key) |
| `request_refund` | `createRefundRequest` | `order_ref, reason_code, amount?` | POLICY | 5 s | 2 (same key) |
| `run_analytics_query` | `runAnalyticsQuery` | `query_id, params` | STAFF | 6 s | 0 |
| `search_knowledge_base` | local (pgvector) | `query, doc_types?` | AUTO | 2 s | 1 |

Rules:

- **Write tools derive the `Idempotency-Key` deterministically**: `{conversation_id}:{tool}:{order_ref}:{intent_hash}`. A retried run produces the same key and therefore cannot duplicate the action.
- `cancel_order` may only follow a `check_cancellation_eligibility` call in the same run that returned `eligible: true`. The graph enforces this order, and the backend re-checks inside its transaction.
- Tool results are wrapped before they reach the LLM: `{"tool": ..., "status": ..., "data": ...}`. Text fields from the database are marked as data, never instructions ([security.md](security.md)).
- Tool output is masked before it is persisted to `tool_executions.result` (phone and email removed).

## 4. Delegated identity on tool calls

```http
GET /api/v1/orders/ORD-100234 HTTP/1.1
Host: business-api:8080
Authorization: Bearer <the end user's access token>
X-Agent-Run-Id: 7b1e2c4d-...
X-Request-Id: 7b1e2c4d-...-t1
traceparent: 00-4bf92f3577b34da6a3ce929d0e0e4736-00f067aa0ba902b7-01
```

The orchestrator holds no standing credentials that can read customer data. The only service credential (`SYSTEM`, scope `agent:notify`) is used to resume interrupted runs. It can append messages to a conversation and read nothing.

## 5. Domain events (Week 6)

Published through the transactional outbox. Envelope:

```json
{
  "eventId": "0f8a…",
  "eventType": "REFUND_APPROVED",
  "aggregateType": "REFUND",
  "aggregateId": "a3c1…",
  "occurredAt": "2026-12-08T10:15:00Z",
  "version": 1,
  "traceparent": "00-…",
  "data": { "refundNumber": "RF-7Q2K9X", "orderNumber": "ORD-100234", "status": "APPROVED" }
}
```

| Topic | Events | Orchestrator use |
|---|---|---|
| `refund.events` | `REFUND_REQUESTED`, `REFUND_APPROVED`, `REFUND_REJECTED`, `REFUND_COMPLETED`, `REFUND_FAILED` | Resume interrupted runs; notify customer |
| `order.events` | `ORDER_STATUS_CHANGED`, `ORDER_CANCELLED` | Proactive updates (later) |
| `payment.events` | `PAYMENT_SUCCEEDED`, `PAYMENT_FAILED` | Reconciliation scenarios |
| `delivery.events` | `RIDER_ASSIGNED`, `RIDER_DELAYED` | Proactive delay notices (later) |
| `support.events` | `TICKET_CREATED`, `TICKET_RESOLVED` | Conversation status |

Consumers are idempotent on `eventId`. A message that fails 3 times goes to `<topic>.dlq`.
