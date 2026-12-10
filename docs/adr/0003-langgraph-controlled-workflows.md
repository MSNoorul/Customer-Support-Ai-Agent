# ADR-0003: LangGraph graphs per intent, not an open-ended agent loop

- Status: Accepted
- Date: 2026-12-08

## Context

A free-form "think → act → observe" loop with all tools available is quick to demo but hard to test, can loop, can call tools out of order (e.g. cancel before checking eligibility), and its cost per run is unpredictable. Support workflows are well known in advance.

## Decision

- Each primary intent maps to a **LangGraph state graph** with explicit nodes and conditional edges. The first one is the delayed-order investigation ([architecture.md §5.2](../architecture.md#52-first-workflow-delayed-order-investigation)).
- The LLM is used for classification, argument extraction, and phrasing replies from verified facts. **Diagnosis and eligibility are deterministic code** over tool results.
- Hard per-run limits: 8 tool calls, 4 LLM calls, 30 s wall-clock, no identical repeat tool call.
- State is checkpointed in Postgres (`langgraph-checkpoint-postgres`) with `thread_id = conversation_id`, so runs survive restarts and can pause for human approval (`interrupt`).
- An output guard checks that every business fact in the reply (status, amount, time, reference number) appears in a tool result from the same run. If one doesn't, the agent falls back to a template reply built from the facts.
- Multi-agent designs and MCP are deferred until a single graph per intent is reliable and evaluated.

## Consequences

- Evaluation becomes concrete: expected intent, expected node path, expected tool calls and arguments, and expected final state per scenario.
- Adding an intent means adding or extending a graph. That costs more than adding a tool to a free loop, and the cost is deliberate.
- Unexpected requests fall to `OUT_OF_SCOPE` or human handoff rather than improvised tool use.
