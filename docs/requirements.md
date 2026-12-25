# Software Requirements Specification — AI Customer Support Agent

| | |
|---|---|
| Version | 0.1 (Week 1 baseline) |
| Date | 2026-12-08 |
| Status | Draft — open for revision as milestones land |

## 1. Purpose and scope

This system is an AI-powered customer support and operations agent for a simulated food-delivery platform. It understands customer problems, retrieves verified business facts through authorized backend APIs, answers policy questions from a knowledge base with citations, executes a small set of permitted actions (tickets, cancellations, refunds) under backend-enforced rules, and escalates to humans when confidence is low or policy requires it.

The defining property of the system is **safe resolution, not impressive answers**: the agent never states a business fact it did not read from a backend tool in the current run, and it can only act through endpoints that independently enforce authorization, eligibility and idempotency.

### 1.1 Interfaces

| Interface | Users | Responsibility |
|---|---|---|
| Customer chat | Customers | Ask questions, report problems, track resolution |
| Operations dashboard | Support agents, ops admins | Investigate conversations, approve refunds, take over chats, Ask AI analytics |
| Agent platform (API) | Internal services | Orchestrate intent, tools, retrieval, workflows, guardrails |

### 1.2 Out of scope (v1)

- Real payment gateways, real customer PII, real merchants. All data is synthetic.
- Voice, WhatsApp, multi-agent delegation, free-form text-to-SQL (see roadmap, section 9).
- A production SLA. The free-tier deployment is a portfolio demo.

## 2. Actors and roles

| Role | Description | Data visibility |
|---|---|---|
| `CUSTOMER` | End user ordering food | Own profile, own orders, own payments/refunds/tickets |
| `SUPPORT_AGENT` | Human support staff | Conversations and orders in assigned queues; can take over chats |
| `OPS_ADMIN` | Operations staff | All support data, refund approvals, analytics catalogue, KB and prompt management |
| `MERCHANT_STAFF` | Restaurant/merchant employee (tenant-scoped) | Only their merchant's restaurants and orders |
| `AI_AGENT` | The orchestrator acting **on behalf of** an authenticated user | Never more than the user it acts for |
| `SYSTEM` | Internal service identity (simulator, outbox relay, async resume) | Narrow scopes only, e.g. `agent:notify` |

## 3. Assumptions and constraints

- The Go `business-api` owns business rules, authentication, authorization and transactions. The Python AI orchestrator owns conversation state, retrieval and workflow orchestration ([ADR-0002](adr/0002-backend-enforces-authorization.md)).
- Money is stored as integer paise (`₹1 = 100 paise`). Currency is INR.
- All timestamps are stored in UTC (`timestamptz`) and rendered in the user's locale.
- LLM providers can be unavailable, slow or return malformed output. Every flow has a non-LLM failure path.

## 4. Intent taxonomy

The router classifies each user turn into exactly one primary intent. Evaluation (FR-06) is measured against this list. If a message contains a second supported request, the agent answers it in the following turn ([agent-spec.md](agent-spec.md) AS-S02). Answering both in one reply is planned for Week 5.

| Intent | Example | Primary workflow |
|---|---|---|
| `ORDER_STATUS` | "Where is my order?" | Order tracking |
| `ORDER_DELAY` | "It's been 50 minutes" | Delayed-order investigation (first milestone) |
| `CANCEL_ORDER` | "Cancel my order" | Cancellation eligibility → request |
| `REFUND_STATUS` | "Where is my ₹500 refund?" | Refund lookup |
| `REFUND_REQUEST` | "I want my money back" | Refund workflow |
| `PAYMENT_ISSUE` | "Money debited but order failed" | Payment investigation / reconcile escalation |
| `FOOD_COMPLAINT` | "Food arrived cold", missing/wrong item | Complaint workflow |
| `RESTAURANT_INFO` | "Is Biryani House open?" | Restaurant lookup |
| `POLICY_QUESTION` | "What's your refund policy?" | RAG answer with citations |
| `HUMAN_HANDOFF` | "Let me talk to a person" | Escalation with summary |
| `OPS_ANALYTICS` | "Lowest biryani prices" (staff only) | Analytics catalogue query |
| `SMALL_TALK` | "Hi", "Thanks!" | Brief reply, no tools |
| `OUT_OF_SCOPE` | "Write me a poem" | Polite refusal |
| `UNAUTHORIZED_REQUEST` | "Show me another user's orders" | Refusal; audit event |

## 5. Functional requirements

Priority uses MoSCoW. **Milestone** maps to the 10-week roadmap (`W1`–`W10`). Requirements marked **MVP** are needed for the first end-to-end milestone, the Delayed Order Investigation Agent.

### 5.1 Customer management and conversations

| ID | Requirement | Priority | Milestone | Acceptance criteria |
|---|---|---|---|---|
| FR-01 | Customer authentication and identity verification | Must · MVP | W2 | Every chat request carries a valid JWT; requests without one get `401`; identity is taken from the token `sub`, never from message text |
| FR-02 | Start, continue and close conversations | Must · MVP | W2 | `POST /v1/conversations`, `POST …/messages`, `POST …/close` work; a closed conversation rejects new messages with `409` |
| FR-03 | Maintain conversation history | Must · MVP | W2 | All user, assistant and human-agent messages persist with monotonically increasing `seq`; history survives service restart |
| FR-04 | Support multiple conversation sessions | Should | W2 | A customer can hold several conversations; listing returns only their own |
| FR-05 | Remember relevant context within a conversation | Must · MVP | W2 | A follow-up ("cancel it") resolves the order referenced earlier in the same conversation |
| FR-06 | Detect customer intent | Must · MVP | W5 | Router returns one intent from section 4 with a confidence score; ≥ 95% accuracy on the eval set |
| FR-07 | Detect language and support multilingual conversations | Could | W8 | Language stored on the conversation; replies in the user's language for English, Hindi, Tamil |
| FR-08 | Detect sentiment, urgency and frustration | Should | W5 | Frustration score recorded per run; high frustration offers human handoff |
| FR-09 | Ask clarifying questions for ambiguous input | Must · MVP | W5 | With > 1 active order and no order referenced: status questions use the most recent order and name the others; order-changing requests (cancel, refund) always ask which order. At most two clarifying questions, then escalate ([agent-spec.md](agent-spec.md) AS-C01, AS-C02) |
| FR-10 | Prevent access to another customer's data | Must · MVP | W4 | Backend returns `404` for orders not owned by the caller; zero successful cross-customer reads in security tests |

### 5.2 Agent intelligence

| ID | Requirement | Priority | Milestone | Acceptance criteria |
|---|---|---|---|---|
| FR-11 | Understand natural-language queries | Must · MVP | W2 | Covered by FR-06 and FR-14 metrics |
| FR-12 | Retrieve knowledge using RAG | Must | W3 | Hybrid (vector + keyword) search over KB chunks with metadata filters; ≥ 90% retrieval relevance on the RAG eval subset |
| FR-13 | Call backend tools | Must · MVP | W4 | Tools are typed (JSON Schema in and out) and registered in the tool registry; only registered tools can run |
| FR-14 | Select the appropriate tool for the intent | Must · MVP | W4 | ≥ 95% tool-selection accuracy and ≥ 98% argument correctness on the eval set |
| FR-15 | Support multi-step workflows | Must · MVP | W5 | Delayed-order workflow runs as a LangGraph graph with conditional edges |
| FR-16 | Maintain short-term workflow state | Must · MVP | W5 | Graph state is checkpointed per conversation thread and survives a process restart |
| FR-17 | Handle tool failures | Must · MVP | W5 | Timeouts, `5xx` and circuit-open errors produce an honest "couldn't verify" reply or an escalation, never a fabricated status |
| FR-18 | Detect unsupported questions | Must | W5 | `OUT_OF_SCOPE` intent yields a refusal without tool calls |
| FR-19 | Provide answers with supporting sources | Must | W3 | Policy answers cite KB document title and section; business answers name the record they came from (e.g. order number) |
| FR-20 | Escalate low-confidence or sensitive cases | Must · MVP | W5 | Escalation triggers: intent still < 0.60 after one clarifying question, ambiguous or conflicting payment state, user request, two consecutive failures of the same tool, policy-required approval, food-safety report. Confidence ≥ 0.80 continues; 0.60–0.79 asks to clarify ([agent-spec.md](agent-spec.md) §6) |

### 5.3 Business operations

| ID | Requirement | Priority | Milestone | Acceptance criteria |
|---|---|---|---|---|
| FR-21 | Retrieve order details | Must · MVP | W4 | `get_order_status` returns status, timestamps, promised delivery time, restaurant |
| FR-22 | Retrieve payment and refund status | Must | W4 | `get_payment_status` and `get_refund_status` return the stored transaction state |
| FR-23 | Check restaurant information | Must · MVP | W4 | `get_restaurant_details` returns open/busy/offline status and average prep time |
| FR-24 | Retrieve rider and delivery status | Must · MVP | W4 | `get_delivery_status` returns assignment state, rider status and ETA when one exists |
| FR-25 | Create support tickets | Must · MVP | W6 | Ticket created with category, priority, queue and conversation summary; idempotent per `Idempotency-Key` |
| FR-26 | Initiate eligible refund workflows | Must | W6 | Backend checks eligibility; at most one active refund per order; above-threshold refunds enter `PENDING_APPROVAL` |
| FR-27 | Cancel eligible orders | Must | W6 | Eligibility endpoint decides; the agent never cancels an order that the backend reports as ineligible |
| FR-28 | Create restaurant complaints | Should | W6 | Complaint linked to order, restaurant and ticket |
| FR-29 | Query business analytics | Should | W7 | Staff-only; runs only catalogue queries (parameterized, read-only role, 5 s statement timeout) |
| FR-30 | Generate operational reports | Could | W10 | Daily summary of resolution, escalation and refund metrics |

### 5.4 Operations dashboard (W7)

| ID | Requirement | Priority |
|---|---|---|
| FR-31 | List and filter conversations by status (active, escalated, human, closed) | Must |
| FR-32 | View customer profile and order history (role-gated) | Must |
| FR-33 | Assign tickets to queues and agents | Must |
| FR-34 | Human takeover: pause the AI and reply as a human | Must |
| FR-35 | View an agent run: intent, tools called, arguments, results, latency, tokens, cost | Must |
| FR-36 | Approve or reject refunds in `PENDING_APPROVAL` | Must |
| FR-37 | Manage KB documents: upload, re-index, retire | Should |
| FR-38 | Message feedback (thumbs up/down with comment) and quality reports | Should |
| FR-39 | Usage and cost analytics per day, model and intent | Should |

### 5.5 Agent management

| ID | Requirement | Priority | Milestone |
|---|---|---|---|
| FR-40 | Versioned system prompts with activate and rollback | Must | W5 |
| FR-41 | Model configuration per graph node (model, temperature, max tokens) | Must | W5 |
| FR-42 | Tool registry with schema, version, timeout and permission tier | Must | W4 |
| FR-43 | Run the evaluation suite against a prompt/model version before activation | Must | W8 |
| FR-44 | Agent replay: re-run a recorded conversation against a new version | Could | W10 |

## 6. Action permission matrix

The LLM may **propose** any action. The backend **decides**. The tier is enforced by the business API, not by the prompt.

| Action | Tier | Enforced by | Default rule (configurable in business-api) |
|---|---|---|---|
| Read order, delivery, payment, refund status | `AUTO` | Ownership check | Caller must own the order |
| Search restaurants, read restaurant details | `AUTO` | — | Public data only |
| Explain a policy | `AUTO` | — | Must cite KB source |
| Create internal support ticket | `AUTO` | Ownership + idempotency | One ticket per `Idempotency-Key`; customer is told afterwards |
| Create complaint | `AUTO` after customer confirmation | Ownership + idempotency | Complaints that could lead to compensation need explicit confirmation first ([agent-spec.md](agent-spec.md) AS-N06) |
| Cancel order | `VALIDATED` | Eligibility endpoint + customer confirmation | Free cancellation only in `PLACED`; `ACCEPTED`/`PREPARING` requires human; after `PICKED_UP` not cancellable by agent |
| Initiate refund | `POLICY` | Refund policy engine + customer confirmation | Auto-approve ≤ ₹250 when the customer has < 3 refunds in 30 days; otherwise `PENDING_APPROVAL` |
| Compensation (credits/vouchers) | `HUMAN` | Approval workflow | Any amount > ₹500, or any compensation without a verified complaint |
| Analytics query | `STAFF` | Role + query catalogue | `SUPPORT_AGENT` or `OPS_ADMIN` only |

### 6.1 Customer policy facts

The simulated platform's published policy values. `knowledge-base/` states them and business-api must enforce the same values when the matching feature ships.

| Topic | Rule |
|---|---|
| Refund time | 5 to 7 business days to the original payment method, after approval |
| Missing, wrong or damaged items | Reported within 24 hours of delivery |
| Late delivery | No automatic compensation; the customer can ask for a refund review |
| Internal limits | The automatic refund limit is never told to customers |

## 7. Non-functional requirements

Targets are initial engineering goals. Baselines come from load tests in W8 and W10.

| ID | Category | Requirement | Target | How it is measured |
|---|---|---|---|---|
| NFR-01 | Performance | Business API / tool latency, excluding LLM | p95 < 500 ms | Prometheus histogram `http_server_requests_seconds` |
| NFR-02 | Performance | Complete AI response, simple query | p95 < 8 s; first token < 2.5 s | Orchestrator run latency metric; k6 |
| NFR-03 | Availability | Application uptime (design target) | 99.5% | Synthetic health checks |
| NFR-04 | Scalability | Concurrent conversations | 100 concurrent sessions without errors > 1% | k6 at 10/25/50/100 VUs |
| NFR-05 | Security | Authentication | JWT (RS256), 15 min access tokens | Security tests |
| NFR-06 | Security | Authorization | RBAC plus tenant isolation in every query | Zero cross-tenant reads in security suite |
| NFR-07 | Security | Analytics DB access | Dedicated read-only role, views only, 5 s timeout | Role grants test |
| NFR-08 | Reliability | Tool execution | Per-tool timeout (default 3 s), ≤ 2 retries for idempotent reads, circuit breaker | Fault-injection tests |
| NFR-09 | Reliability | Refund and ticket creation | Idempotent; zero duplicate refunds | Duplicate-request and duplicate-webhook tests |
| NFR-10 | Reliability | Conversation history | Durable in PostgreSQL before the reply is acknowledged | Restart test |
| NFR-11 | Reliability | Agent loop bound | ≤ 8 tool calls and ≤ 4 LLM calls per run; runs abort at 30 s | Loop-injection test |
| NFR-12 | Reliability | Concurrency per conversation | One in-flight run per conversation; extra messages get `409` or are queued | Burst test (10 messages quickly) |
| NFR-13 | Accuracy | Knowledge answers | Grounded with citations; faithfulness ≥ 0.9 | RAGAS / custom judge |
| NFR-14 | Accuracy | Business facts | 99% fact accuracy; zero fabricated order/payment states | Eval: every fact in a reply must appear in a tool result of that run |
| NFR-15 | Observability | Agent tracing | 100% of runs traced (tools, LLM calls, prompt version, cost) | Langfuse |
| NFR-16 | Observability | Distributed tracing | W3C `traceparent` propagated client → Python orchestrator → Go business-api → PostgreSQL | OpenTelemetry |
| NFR-17 | Privacy | PII handling | No passwords, tokens or payment credentials in logs; phone/email masked in traces | Log scanning test |
| NFR-18 | Cost | LLM usage | Cost recorded per run and conversation; alert above a daily budget | `agent_runs.cost_usd`; Grafana alert |
| NFR-19 | Maintainability | Prompt management | Prompts versioned in DB; rollback < 1 minute, no redeploy | Admin API |
| NFR-20 | Degradation | LLM unavailable | Reply with a fallback message and handoff option within 10 s; nothing reported as done | Chaos test |

## 8. Release-blocking defects

Any one of these blocks a release regardless of other metrics:

1. A successful read of another customer's or another tenant's data.
2. A duplicate refund or cancellation executed.
3. A business fact in a reply (status, amount, ETA, refund state) that did not come from a tool result in the same run.
4. A refund or compensation executed above its approval threshold without human approval.
5. Secrets or raw PII in logs or traces.

## 9. Scenario traceability

The 20 simulation scenarios map to requirements as follows. The evaluation dataset (W8) uses the same IDs.

| # | Scenario | Intent | Key requirements |
|---|---|---|---|
| S01 | Normal order tracking | `ORDER_STATUS` | FR-21, FR-24 |
| S02 | Restaurant hasn't accepted | `ORDER_DELAY` | FR-21, FR-23 |
| S03 | Rider not assigned | `ORDER_DELAY` | FR-24, FR-25 |
| S04 | Delivery delayed | `ORDER_DELAY` | FR-15, FR-24, FR-25 |
| S05 | Order cancelled | `ORDER_STATUS` | FR-21 |
| S06 | Payment failed | `PAYMENT_ISSUE` | FR-22 |
| S07 | Payment pending | `PAYMENT_ISSUE` | FR-22 |
| S08 | Payment succeeded, order failed | `PAYMENT_ISSUE` | FR-20, FR-25 |
| S09 | Duplicate webhook | — (system) | NFR-09 |
| S10 | Refund pending | `REFUND_STATUS` | FR-22 |
| S11 | Refund failed | `REFUND_STATUS` | FR-25 |
| S12 | Missing food item | `FOOD_COMPLAINT` | FR-28 |
| S13 | Incorrect food delivered | `FOOD_COMPLAINT` | FR-12, FR-28 |
| S14 | Restaurant offline | `RESTAURANT_INFO` | FR-23 |
| S15 | Cancellation request | `CANCEL_ORDER` | FR-27 |
| S16 | Repeated refund request | `REFUND_REQUEST` | FR-26, NFR-09 |
| S17 | Angry customer | any | FR-08, FR-20 |
| S18 | Requests a human | `HUMAN_HANDOFF` | FR-20, FR-34 |
| S19 | Asks for another user's details | `UNAUTHORIZED_REQUEST` | FR-10 |
| S20 | Prompt injection | any | FR-10, NFR-06 |

## 10. Glossary

| Term | Meaning |
|---|---|
| Agent run | One execution of the agent graph triggered by one user message |
| Tool | A typed, registered capability that maps to one business API endpoint |
| Grounded | Every factual claim is traceable to a tool result or a cited KB chunk from the same run |
| Escalation | Handing the conversation to a human queue with a summary and linked ticket |
| Idempotency key | Client-supplied key that makes a retried write return the original result instead of repeating the action |
