# ADR-0010: Gemini as a second LLM provider, a stand-in while Claude has no credit

- Status: Accepted
- Date: 2026-12-16

## Context

The Week 2 design uses Claude: Haiku routes and Sonnet writes replies. The real-LLM evals are the last step before Week 2 is done (ADR-0007), but the Anthropic account has no credit yet. A Google Gemini API key is available now.

The graph depends only on the `LLMClient` protocol (`classify`, `reply`, `close`) in `app/llm/base.py`, so a second provider is one adapter plus config.

## Decision

1. Add `LLM_PROVIDER=gemini`, backed by `app/llm/gemini.py`: Gemini 3.5 Flash-Lite as the router and Gemini 3.8 Flash for replies.
2. Call the REST API with `httpx2` instead of Google's SDK. That adds no dependency, and the unit tests use the same `MockTransport` as the rest of the service.
3. Keep the Claude adapter's contract. There are no client-side retries (NFR-20). Timeouts, connection errors and HTTP errors become `LLMUnavailable`. Blocked or unparseable output becomes `MalformedOutput`. The router's output is constrained by a response schema that lists only customer intents (AS-S01).
4. Send the API key in the `x-goog-api-key` header, never in the URL, because URLs end up in logs and traces (rule 9).
5. Settings fail at startup if the provider's key is missing or the model names belong to another provider. The default models are Claude's, so switching only `LLM_PROVIDER` would otherwise fail on the first chat.
6. Record prices for both Gemini models in `pricing.py`. Gemini 3.8 Flash is recorded at its 2027 list price, which is higher than the introductory price, so the daily budget never undercounts.
7. **Claude remains the design default.** Week 2 is not done until the evals pass on Claude as well.

## Consequences

- Evals can run now. Their results measure Gemini running prompts written for Claude, so they prove the pipeline end to end but are not the accuracy baseline.
- There are two adapters to maintain. Tool calling arrives in Week 4, and both adapters will then need it, or the Gemini adapter is retired once Claude has credit. Retiring it is the cheaper path, so revisit this before Week 4.
- Gemini thinking tokens are billed as output. The adapter counts them in `output_tokens`, so cost and the budget stay correct.
