# ADR-0007: Test-first for deterministic code, eval-first for agent behaviour

- Status: Accepted
- Date: 2026-12-10

## Context

Much of the code is written with AI assistance, and the author is learning while building. Generated code can look right without being right. LLM behaviour cannot be checked with exact-output assertions because replies vary between runs. "It answered a few questions well" is not evidence that the agent works.

## Decision

1. **Test-first (TDD) for deterministic code.** Go business rules, state transitions, idempotency, authorization, and Python guards and nodes follow red → green → refactor. A bug fix starts with a test that reproduces it.
2. **Eval-first for agent behaviour.** Before a workflow or prompt is built, its scenarios are written as YAML eval cases (`evaluation/scenarios/`). They assert behaviour (intent, tools called and forbidden, business outcome, escalation, what the reply must mention or must not claim), not exact wording.
3. **The author writes the test or eval case; the implementation follows.** The AI assistant may propose missing cases but must not weaken, skip or rewrite existing ones to get green (rule 11 in `AGENTS.md`).
4. **Real Postgres for database tests.** Constraints, partial unique indexes and transactions are tested against a real database (testcontainers-go), never mocks.
5. **Unit tests use a fake LLM; evals use the real one.** Unit tests stay fast, free and deterministic. Evals run on prompt, model, graph and tool changes, and nightly.
6. **Release gates.** Security and business-fact eval cases must pass 3 out of 3 runs. Accuracy metrics must meet the targets in `docs/requirements.md` §7.

## Consequences

- Every requirement ends up with executable evidence, and the 20 scenarios become a regression suite.
- Slower start per feature: writing the test first takes time, especially while learning the domain.
- Evals cost money (LLM calls). Mitigated by running them only when agent-affecting code changes, using a small model where it is enough, and caching seeded state.
- Integration tests need Docker, which is already required for the stack.
