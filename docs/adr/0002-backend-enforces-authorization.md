# ADR-0002: The business API enforces all authorization; the agent acts with the user's identity

- Status: Accepted
- Date: 2026-12-08

## Context

An LLM can be manipulated by user messages (prompt injection) and by retrieved content (indirect injection). Any rule that exists only in a prompt can be bypassed. The agent needs customer data to be useful, but it must never see more than the customer it is helping.

## Decision

1. `business-api` is the only component that decides access. Every endpoint checks the role, ownership (`order.customer_id = sub`) and tenant (`restaurant.merchant_id = tenant_id`) itself.
2. The orchestrator **forwards the end user's access token** on every tool call. It has no standing credential that can read customer data.
3. Not-owned resources return `404`, so the agent cannot discover other customers' order numbers.
4. Interrupted runs resume through a `SYSTEM` token with the single scope `agent:notify`. It can append a message to a conversation and nothing else.
5. Write actions are decided by backend policy (eligibility, thresholds, approval). The LLM proposes them; it never approves them.
6. No separate API gateway in v1. Both services validate JWTs themselves (the orchestrator verifies them against business-api's JWKS). Rate limiting lives in the orchestrator, backed by Redis. A gateway can be added in front later without changing either service.

## Consequences

- A fully compromised prompt can, at worst, act as the logged-in user within that user's permissions. That is the same as the user clicking buttons in the app.
- Tokens are short-lived (15 min). Long-running conversations depend on the client refreshing tokens, which is acceptable because each user message arrives with a fresh token.
- The security test suite targets the business API directly (no LLM needed) and also runs end-to-end injection scenarios.
