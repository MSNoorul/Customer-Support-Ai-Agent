# ADR-0006: Contract-first OpenAPI for the business API

- Status: Accepted
- Date: 2026-12-08

## Context

Two languages talk to each other (Go server, Python tool clients), and much of the code is written with AI assistance. Without one source of truth, request and response shapes drift silently between the Go handlers, the Python tool schemas, the dashboard and the docs.

## Decision

- [contracts/business-api.openapi.yaml](../../contracts/business-api.openapi.yaml) is the source of truth.
- Go: `oapi-codegen` generates the strict server interface and types (`internal/api/gen`). Handlers implement the generated interface.
- Python: `datamodel-code-generator` generates Pydantic models for tool responses (`app/tools/gen`). Tool argument schemas shown to the LLM are written by hand, because they are deliberately narrower than the HTTP API.
- CI regenerates both and fails if the result differs from what is committed, and validates the spec.
- Every change follows the same order: edit the spec → regenerate → implement → contract test.

## Consequences

- An API change is visible in one diff that reviewers (and Claude) can check against the docs.
- Generated code must never be hand-edited. Customizations go in wrappers.
- Code generation tooling is added in Week 4, when the first real endpoints are built. Week 1 has only health endpoints.
