---
name: agent-explain
description: >-
  Explain the low-level design of one flow in the AI Customer Support Agent — agentic (chat message → LangGraph nodes → LLM calls → tools → business-api → reply) or plain (a Go endpoint, a repository, an outbox event) — as one local page you step through like a debugger. Views: Flow (sequence with sample data on every hop), Graph (the LangGraph state machine with this run's path in bold), Walkthrough (Prev/Next over every execution point: the agent state after each node, the LLM call in and out, each tool call with the user's token, the run budget, trust badges, the other paths the run could take, the full file with this path coloured), Files (every file on the path, section by section) and LLD (how nodes, tools, operations and tables relate). Works from the code, or from the design docs while the code doesn't exist yet (design mode). Use for "explain / walk me through how X works", "the LLD of the delay agent", "step through what the agent does when…", "how does the graph decide…". NOT for designing a change (see system-design) or a branch's diff (see session-walkthrough).
argument-hint: '<flow, from → to, e.g. "My order is 50 minutes late → reply + ticket" or "POST /orders/{ref}/refund-requests → PENDING_APPROVAL">'
---

# Explain an agent flow's LLD

Flow: $ARGUMENTS

The author is learning how an agentic system works by building one. The page
has to show what a normal dry run can't: **where the LLM decides and where code
decides**, what the run state looks like after each node, what each tool call
carries (the user's token, never a service credential), how much of the run
budget is used, and which other paths the run could have taken. It is built
**from the code alone**, or, while a flow is not built yet, **from the design
docs** (design mode, clearly labelled). Nothing is started. Values are sample
data shaped by the code or docs, LLM outputs are samples of one possible
answer, and every reference and claim is checked against the repo at build
time.

```
/agent-explain "<flow, from → to>"
  ├─ 0 basis    code exists for this flow? → code mode, else design mode
  ├─ 1 read     follow the request hop by hop; for each graph node: state in/out, LLM?, tools?, edges
  ├─ 2 spec     flow · agent.graph · steps · files · lld · coverage · findings · glossary
  ├─ 3 build    node build.mjs → refs, lines, sections, graph, budget, state keys, checks verified
  ├─ 4 look     headless screenshots, then open the page
  └─ 5 reply    path table + findings + 3 explain-back questions + the link
```

Files here:
- `explain-page.html` is the page template. Never edit a built page.
- `build.mjs`: `node build.mjs <spec.json> <out.html>`.
- `examples/s04-delayed-order.design.spec.json`: a complete **design-mode**,
  agentic example: "My order is 50 minutes late" → 21-node graph → 2 LLM calls,
  6 tool calls, an idempotent ticket and a guarded reply. Copy its shape. Its
  generator script pattern (a small `.mjs` that builds the JSON) is the easiest
  way to write 15+ steps.

## 0. Pick the basis

| The flow… | Mode | `meta.mode` | Refs point at |
|---|---|---|---|
| is implemented (`ai-orchestrator/app/graphs/…`, `backend/business-api/internal/…`) | code | `"code"` | the code |
| is designed but not built (today: every graph, every tool, every domain handler) | design | `"design"` | `docs/architecture.md` §5, `docs/agent-spec.md`, `docs/api-contracts.md` §3–4, `contracts/business-api.openapi.yaml`, ADRs |
| is half built | code | `"code"` | code where it exists; a step whose code is missing points at its design line and says so in `explain` |

Design mode adds a banner (`meta.design_note`) and labels findings
`design-read`. When the code lands, rebuild in code mode: the differences
between the two pages are worth a look.

## The page

Tabs, in reading order. `#flow`, `#graph`, `#<step>`, `#files/<i>` and `#lld`
open each one directly. The Graph tab and the agent panels appear only when
the spec is agentic (it has `agent`, or a step with `llm`, `tool`, `state` or
`node`); a plain Go flow gets the four classic tabs.

| View | Shows |
|---|---|
| **Flow** | Sequence diagram: customer app, orchestrator API, aisupport DB, LangGraph run, Claude API, KB, business-api, fooddelivery DB. One arrow per hop with the sample data; async hops dashed. Click an arrow to open its step |
| **Graph** | The LangGraph state machine (Mermaid). Node shapes by kind: ▭ deterministic, ⧈ LLM, ▱ tools, ◇ router, ⬡ guard. **Bold = this run's path**, dashed = the other edges. A table lists every node, what it does, its design/code ref and its step |
| **Walkthrough** | The dry run, panels below |
| **Files** | Every file (or doc) on the path in run order, split into explained sections; on-path sections blue and open |
| **LLD** | Relation diagram: routes, graph nodes, the state type, tools, business-api operations, tables, the LLM |

Walkthrough panels:

| Panel | Shows |
|---|---|
| **Toolbar** | Prev/Next (← →), the step track (LLM steps underlined pink, tool steps teal) and the **run budget so far**: LLM calls x/4, tool calls x/8, seconds x/30 (rule 10). Amber at 75%, red over |
| **Explanation** | What and why; a `node:` chip linking to the Graph; **trust badges**; **Paths from here** (the branches, this run's marked); 💡 rule, 🐞 defect, 📄 section |
| **LLM call** | Model and prompt version, the input (system, messages, response format or facts block), the **sample** output, tokens, and the non-determinism note |
| **Tool call** | Tool name, the business-api operation, the args the graph proposed, the HTTP request (user's bearer token masked, `X-Agent-Run-Id`, `traceparent`, `Idempotency-Key` for writes) and the wrapped result `{tool, status, data}`. Parallel calls listed together |
| **Agent state** | The run state after this step's partial update is merged: green = new key, amber = changed, `read` = a key this step reads |
| **Code** | Full file with this path's sections, or the step's window; current line ▶ |
| **Variables / Call stack / World** | Frame variables, the stack (an async boundary such as `⇣ graph run …` or `⇣ HTTP from tool …` is dashed), everything stored so far in either database |
| **Verified** | ✓/✗ per code ref, claim check and payload/state contract |
| Under the page | **Requirements and evals this flow covers**, findings, terms |

## 1. Read the path

From the code (or, in design mode, the docs), never memory. Where they
disagree, the code wins and the disagreement is a finding.

**Agent side** (`ai-orchestrator/app/`):
- Start at the user action: the chat screen (`frontend/customer-chat`, Week 7)
  or, until it exists, the route in `app/api/` (`POST /v1/conversations/{id}/messages`).
  Then auth (JWT via JWKS), the run lock (`agent_runs` RUNNING, ADR-0009), and
  graph start (`thread_id = conversation_id`).
- Read the graph builder in `app/graphs/`: every `add_node`, `add_edge`,
  `add_conditional_edges` (the router function **is** the decision; read its
  body), `START`/`END`, interrupts, the checkpointer. That is `agent.graph`.
- Read the `State` type: its keys and any reducer (`Annotated[list, add_messages]`
  appends instead of replacing). Each node returns a partial update. That is
  `step.state`.
- For each node on the path (`app/nodes/`): what it reads from state, whether it
  calls the LLM (which prompt in `app/prompts/` or `prompt_versions`, which
  structured-output model), which tools it calls (`app/tools/`), what it returns,
  and every branch the next edge can take.
- For each tool: the registry entry (name, operation, tier, timeout, retries),
  how it builds the request (forwarded user token, `X-Agent-Run-Id`, deterministic
  `Idempotency-Key` for writes), the result wrapper, and masking before
  `tool_executions` is written.
- Guards (`app/guardrails/`): what the input and output guards check, and the
  fallback path when they fail.
- RAG (`app/rag/`): the query, the `audience` filter in SQL, what becomes a citation.

**Business side** (`backend/business-api/`): `cmd/business-api/main.go` routes
→ `internal/httpapi` middleware → `internal/<domain>` handler → service →
repository SQL → `migrations/` constraints. Note the ownership check (404, not
403), the idempotency insert and the transaction boundary.

**A flow with no LLM** (a Go endpoint, a webhook, an outbox relay): read it the
way the classic explainer does, with no `agent` key, so the page shows only the
four classic tabs.

Wide flow: one `Explore` agent per side (orchestrator, business-api); keep only
path:line lists and per-file section lists.

## 2. Write the spec

Copy the example to the scratchpad as `explain-<slug>.spec.json`, or copy its
generator pattern. Everything from the classic explainer still applies (`meta`,
`summary`, `flow`, `steps`, `files`, `lld`, `findings`, `glossary`); the keys
below are added for agentic flows.

**`meta`**: `title`, `mode` (`code` | `design`), `basis` ("code-read on main @
<sha>" or "design-read of docs/ + contracts/ on main @ <sha>"), `design_note`
(design mode), `generated` (IST), `repo_root` (forward slashes).

**`agent`**: `{ framework: "LangGraph", budget: { llm_calls: 4, tool_calls: 8, seconds: 30 }, graph }`.
`graph`: `{ direction?, nodes: [{ id, label, kind, does, ref?, step? }], edges: [{ from, to, label?, taken? }] }`.
Node `kind`: `start`, `end`, `node` (deterministic), `llm`, `tool`, `router`,
`guard`, `human`, `store`. Include **every** node and edge of the graph, not
only this path: the dashed edges are half the lesson. An edge is drawn as taken
when both ends are on the path; set `taken: false` on a shortcut edge the run
skipped (e.g. `decide → compose_reply` when the run went through `create_ticket`).

**`steps[]`**: classic keys (`service`, `fn`, `trigger`, `async`, `title`,
`ref`, `line`, `explain`, `vars`, `stack`, `world`, `why`, `bug`, `checks`,
`contract`) plus:

| Key | What |
|---|---|
| `node` | The graph node this step runs in (must be in `agent.graph.nodes`) |
| `state` | The **partial update** this step returns. The page merges it (null is a value, like `None`) |
| `reads` | State keys this step needs. The build fails if no earlier step set them |
| `llm` | `{ model, prompt, prompt_ref?, purpose, input, output, tokens }`: one call, counted against the budget. `output` is a sample |
| `tool` | `{ name, operation, args, request, status, result }`, or an array for parallel calls. Each counts against the budget |
| `branches` | `[{ when, to?, step?, taken?, note? }]`: every way the next edge can go from here |
| `trust` | Badges, below |
| `t_ms` | Sample elapsed time since run start, for the seconds meter |

**`trust`**: these keys map to the project rules:

| Key | Badge | Use when |
|---|---|---|
| `proposes` | LLM proposes, does not decide | an LLM output steers the run (rule 1) |
| `decides` | deterministic code decides | a router, a rule table, a backend check |
| `grounded` | fact from a tool result in this run | facts enter the state (rule 2, AS-N01) |
| `untrusted` | untrusted text: data, not instructions | user text, DB free text, retrieved chunks (AS-N05) |
| `user-auth` | acts as the user (their token) | identity or a tool call (rule 3) |
| `masked` | PII masked | before persisting or tracing (rule 9) |
| `guard` | guardrail check | input/output guard |
| `idempotent` | idempotent write | a write with `Idempotency-Key` + constraint (rule 5) |
| `bounded` | run budget checked | lock or budget enforcement (rule 10) |
| `risk` | risk point (red) | a place where a rule could break; pair with `bug` |

**`coverage`**: `[{ id, text, ref?, status? }]`: the FR/NFR/AS/S IDs this flow
implements and the eval cases that test it (`evaluation/scenarios/**`); mark a
missing eval `status: "not written yet"`.

**Sample data rules:**
- One customer, one conversation, one run, one order through every step (the
  example uses `customer:delayed_order_owner` from `evaluation/identities.yaml`,
  `ORD-100234`, run `7b1e…`). Identities from the token, never from text.
- Shape every value from the schemas: `contracts/business-api.openapi.yaml`
  (camelCase, `amountPaise` + `currency`, UTC RFC 3339) and the state type.
  Show customer-facing times in IST only where code formats them for the LLM.
- Mask the bearer token, phone numbers and emails everywhere.
- LLM outputs: pick a plausible sample that exercises the interesting branch,
  and list the other answers as `branches`. Never present a sample as the
  model's guaranteed answer.
- Numbers from arithmetic (minutes late, thresholds, budget counts) are worked
  out from the code or docs, not guessed.

## 3. Build: verified without running anything

```bash
SK=.claude/skills/agent-explain
node $SK/build.mjs "$STAGE/explain-<slug>.spec.json" "$STAGE/explain-<slug>.html"
```

On top of the classic checks (refs, lines inside refs, sections, claims,
payload contracts, flow actors, LLD edges), it fails on: an unknown `meta.mode`;
a step `node` missing from the graph; a `reads` key no earlier step set; a
graph edge to an unknown node or a node with no edge; a bad branch target; an
unresolved `prompt_ref`, graph-node or coverage ref; and **the path exceeding
the run budget** (that one is usually a real design finding: keep it, don't
trim the spec to hide it). `checks` and `contract` scan `.py`, `.yaml`, `.md`
and `.json` too, and `contract` reads Python keys (`state["k"]`,
`.get("k")`, `'k':`).

Add, for every agentic flow:
- one check per tool: its `operationId` exists in `contracts/business-api.openapi.yaml`;
- one check per rule the explanation leans on (the AS-… row in `docs/agent-spec.md`);
- in code mode, a `contract` between a node's returned dict and the next node's
  state reads.

Never loosen a pattern just to turn the build green.

## 4. Look at it

```bash
CHROME="/c/Program Files/Google/Chrome/Application/chrome.exe"; F="<page, forward slashes, %20 for spaces>"
for n in flow graph 1 6 files/1 lld; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --virtual-time-budget=8000 \
    --window-size=1450,1500 --screenshot="$STAGE/dbg-${n//\//-}.png" "file:///$F#$n"
done
```

Check: the Graph shows this path bold and the rest dashed; LLM and tool steps
show their panels and the budget grows; new state keys light up green; the
design banner is there in design mode; the highlighted lines are what the
explanation talks about. Then open the page and give the link as
`file:///C:/Users/Noorul%20ameen/...#flow`.

## 5. Reply in chat

- The path as a short table: # · node or function · LLM/tool/code · what
  happens (one row per node, not per step).
- Findings, one line each with `path:line`, labelled **code-read** or
  **design-read**.
- **Three explain-back questions** for the author, about the decisions on this
  path (e.g. "Why is the delay diagnosis code and not the LLM?", "What stops a
  retried run from opening a second ticket?"). Learning mode: the author
  answers in their own words.
- The link, and the view to open first (Graph for agent flows).

Nothing is committed, uploaded or published unless the author asks.

## Going further (only when asked)

Real values instead of samples: run the matching orchestrator unit test
(`ai-orchestrator/tests/`, fake LLM and fake HTTP) under the debugger, or one
eval case against the local stack (`evaluation/`, real LLM, costs money) and
read the run detail (`GET /v1/ops/agent-runs/{runId}`) and its Langfuse trace.

## Gotchas

- **The LLM never takes an edge.** Even when a node's output decides the route,
  the edge is a router function in code. Show the router as `decides` and the
  LLM step as `proposes`.
- **Partial updates, not whole states.** `step.state` holds only what the node
  returns. A reducer key (messages) appends: show the appended list.
- **Parallel tools.** Two calls that need only the same input can be a `tool`
  array; one that needs another's output is its own later step.
- **Tool names drift between docs.** The registry in `docs/api-contracts.md` §3
  is the source; eval cases match names exactly.
- **Budget counts.** Count every tool call on the path, including
  `search_knowledge_base`. Say in a finding when retries might count too.
- **Markdown refs.** In design mode, sections of a `.md` file are its headings;
  3–12 per document is enough.
- **Windows paths.** `repo_root` uses forward slashes; links are
  `vscode://file/C:/...`.
