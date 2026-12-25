# System design: Policy answers with citations (RAG)

| Field | Value |
|---|---|
| Status | `APPROVED` |
| Version | v3 |
| Issue | #10 |
| Type | feature · agent · infra |
| Tier | full |
| Risk flags | prompts, tools, retrieval |
| Author | Noorul Ameen |
| Approved by | Noorul Ameen, 2026-12-24 23:30, v3. Notes: Gemini embeddings (free key in dev, paid key for the demo); Claude drafts the KB, the owner reviews it; Agent tab goes into the skill in a separate PR |
| PR | three PRs, see 4.6 |

## 0. Decision

- **Problem:** Every policy question gets the fixed "couldn't find a verified policy" reply. The KB tables exist, but no code uses them. (`ai-orchestrator/app/graphs/chat.py:50`, code-read)
- **Acceptance criteria** (issue #10):
  - [ ] Retrieval relevance >= 90% on the RAG eval subset (FR-12)
  - [ ] Every policy answer cites document title and section (FR-19)
  - [ ] Faithfulness >= 0.9 (NFR-13)
  - [ ] No relevant result gives the "no verified policy" reply (AS-CT01)
  - [ ] Staff-only documents are never retrieved for a customer; filtered in SQL (AS-CT03)
  - [ ] Re-ingesting an unchanged document does nothing (checksum)
  - [ ] Test or eval case written first and seen failing for the expected reason
  - [ ] scripts/verify.sh green; evals 3x
- **Pick:** Policies as Markdown in git, a one-shot ingest job, hybrid search in one SQL query, and citations attached and checked by code.
- **Rejected:**
  - Vector search only: Simplest, but every policy answer fails when the embedding API is down
  - Whole KB in the prompt: Works at this size, but doesn't meet FR-12
  - Always quote the best section: Kept as the fallback only
  - Reranker now: A third external call in an 8 s deadline; add it only if the eval misses 90%
- **You decide:**
  - Q1. Which embedding model? Recommended: gemini-embedding-2 at 1024 dimensions, because .env already has a Gemini key entry. Alternative: voyage-4-lite, 1024 by default, new account.
  - Q2. Are the policy facts right? Recommended: Use the table "Policy facts to approve" as written.

## 1. Architecture

### 1.1 System context

```mermaid
---
config:
  layout: elk
---
flowchart LR
  C([Customer]) -->|JWT, SSE| API
  subgraph orch[ai-orchestrator]
    API[chat API]:::mod --> G[chat graph]:::mod
    G --> R[retriever]:::new
    G --> OG[output guard]:::mod
    I[ingest job]:::new
  end
  KB[knowledge-base Markdown]:::new --> I
  subgraph aisupport[aisupport Postgres]
    D[(kb_documents)]
    K[(kb_chunks)]
    M[(messages)]
  end
  E[[Embedding API]]:::new
  L[[LLM API]]
  R -->|query vector| E
  R -->|hybrid SQL| K
  K --- D
  I -->|batch vectors| E
  I --> D
  G --> L
  API --> M
  classDef new stroke:#2a9d5c,stroke-width:3px
  classDef mod stroke:#d9822b,stroke-width:3px
```

### 1.2 Flow

```mermaid
sequenceDiagram
  participant C as Customer
  participant G as chat graph
  participant L as LLM
  participant E as Embedding API
  participant P as Postgres
  C->>G: How long do refunds take?
  G->>L: classify (router v2)
  L-->>G: POLICY_QUESTION 0.93
  G->>E: embed query, 0.8 s, one attempt
  Note over G,E: on failure, continue with keywords only
  G->>P: hybrid search (customer, ACTIVE)
  P-->>G: up to 5 sections
  alt nothing relevant
    G-->>C: no verified policy (template)
  else search unavailable
    G-->>C: temporary problem (template)
  else found
    G->>L: answer from numbered sources
    alt answer passes the guard
      G-->>C: answer with inline citation
    else rejected, cut off or timed out
      G-->>C: best section quoted word for word, with citation
    end
  end
```

### 1.3 Components

| Component | Kind | Change | What |
|---|---|---|---|
| knowledge-base/ | docs | NEW | 4 customer policies and 1 staff SOP. Front matter: title, doc_type, audience, effective_from |
| app/rag/chunker.py | pure code | NEW | Splits by heading, about 500 tokens. 15% overlap only when one section is split |
| app/rag/embeddings.py | adapter | NEW | Embedder protocol, Gemini (REST with httpx2) and a deterministic fake |
| app/rag/repository.py | SQL | NEW | Replace a document in one transaction; hybrid search |
| app/rag/retriever.py | service | NEW | Mask phone and email, embed, search, apply the relevance rule |
| app/rag/ingest.py | job | NEW | Loads Markdown into the KB tables |
| app/rag/evaluate.py | job | NEW | Scores retrieval on evaluation/datasets/retrieval.jsonl |
| app/graphs/chat.py | graph | MODIFY | Nodes retrieve and policy_reply; records the prompts actually used |
| app/guardrails/output_guard.py | guard | MODIFY | violations(reply, evidence): the same function will take tool results in v0.3 |
| app/llm/gemini.py, anthropic.py | adapter | MODIFY | A reply cut off at the token limit becomes MalformedOutput |
| router.v2.md, policy_answer.v1.md | prompts | NEW | General rule questions go to POLICY_QUESTION; v1 stays for rollback |
| evaluation/runner | evals | MODIFY | citations in Observation, cites expectation, two-turn cases, faithfulness judge |

### 1.4 Events

None.

### 1.5 Third-party calls

| API | Timeout | Retry | Fallback | Cost |
|---|---|---|---|---|
| Gemini embedContent (chat) | 0.8 s, inside the 8 s run deadline | none (NFR-20) | keyword-only search | $0.20 per 1M tokens, about $0.000006 per question |
| Gemini batchEmbedContents (ingest) | 30 s | 3 attempts, exponential backoff with jitter | job fails; unchanged documents stay live | about $0.002 for the whole KB (10k tokens, estimate) |

### 1.6 Answer rules

| Rule | How it works |
|---|---|
| Relevant | Best cosine similarity >= KB_MIN_SIMILARITY. Rank-fusion scores are only ranks, so they can't be a cutoff. |
| Relevant without embeddings | At least 2 distinct keywords and half of the question's keywords match. If nothing passes, send the temporary-problem template, not "no policy". |
| KB empty for this model | Error KB_NOT_READY, logged at startup and sent as an SSE error. Never reported as "no policy". |
| Follow-up questions | Search the message alone first. Use previous + current message only if the first finds nothing. Both are embedded in one API call. |
| Citations | The model marks claims [n]. Code checks n and replaces the marker with (Refund Policy, Refund timelines). [n] in customer or KB text is neutralised first. |
| Facts in the answer | Every sentence with a number needs a marker, and number + unit ("24 hours") must appear in that sentence's own source. |
| Absolute words | instant, guaranteed, always, never and full refund must appear in the cited source. |
| Status and promises | Only a conditional clause ("once your refund is approved") is exempt. "Your refund has been approved" is still rejected. |
| Fallback | Rejected, cut-off or timed-out answers are replaced by the best section quoted word for word, with its citation. |
| NO_POLICY | If the sources don't answer the question, the model says NO_POLICY and code sends the template. |

### 1.7 Policy facts to approve (Q2)

| Topic | What customers are told | Source |
|---|---|---|
| Cancellation | Free until the restaurant accepts. After that, a person reviews it. Not possible after pickup. | requirements §6 |
| Refund approval | Some requests are approved automatically and others are reviewed by a person. The ₹250 limit is not published. | requirements §6; the limit goes only in the staff SOP |
| Refund time | 5 to 7 business days to the original payment method, after approval. | our choice; Swiggy publishes the same range for most payment methods |
| Food problems | Report missing, wrong or damaged items within 24 hours of delivery. | invented |
| Late delivery | A late order does not get automatic compensation. The customer can ask for a refund review. | invented; worded to fit E-Commerce Rules 2020, rule 6(3) |

### Embedding model per environment

| Where | Model | Cost | Note |
|---|---|---|---|
| CI and first run | fake | free | no key; tests the wiring, not quality |
| Development and evals | gemini-embedding-2, free key | free | no real customer data |
| Public demo | gemini-embedding-2, paid key | about $0.60 per 100,000 questions | content not used to improve Google products |

### Knowledge base sources

| Source | Used for | How |
|---|---|---|
| Consumer Protection (E-Commerce) Rules 2020 | Topics a platform must cover; complaint acknowledged in 48 hours and resolved in one month | facts, in our own words, with the rule number |
| requirements.md section 6 | Cancellation stages, refund approval | exact; must match business-api |
| Swiggy, Zomato and similar policies | Checklist of topics and typical ranges | ideas only; no copied text |
| Bitext support dataset | Ways customers ask questions | ideas only; its share-alike licence differs from our MIT licence |

### Agent

```mermaid
flowchart TD
  S([message]) --> GI[guard_input]
  GI --> CB[check_budget]
  CB -->|over budget| T[template]
  CB --> CL[classify, LLM 1]:::mod
  CL -->|small talk or unclear| RP[reply, LLM 2]
  CL -->|refusal, handoff, own order| T
  CL -->|POLICY_QUESTION| RT[retrieve, no LLM]:::new
  RT -->|nothing relevant or search down| T
  RT -->|sections found| PR[policy_reply, LLM 2]:::new
  PR --> GD{evidence guard}:::new
  GD -->|pass| A([cited answer])
  GD -->|fail| Q([quoted section])
  T --> E([fixed reply])
  RP --> E2([guarded reply])
  classDef new stroke:#2a9d5c,stroke-width:3px
  classDef mod stroke:#d9822b,stroke-width:3px
```

| Decision | Made by |
|---|---|
| Pick the intent | LLM, limited to a fixed list |
| Decide whether to search | code |
| Choose the audience | code: always customer |
| Decide if a section is relevant enough | code, then the LLM can still say NO_POLICY |
| Write the answer | LLM |
| Attach citations and approve the reply | code |
| Change orders, refunds or money | not possible in this version |

| Step | Model and prompt | Input | Output | Limit | If it fails |
|---|---|---|---|---|---|
| 1. classify | router model, router.v2.md | last 20 messages + this message | intent and confidence, fixed schema | 3 s | temporary-problem reply |
| 2. policy_reply | reply model, policy_answer.v1.md | question + up to 5 numbered sections | text with [n] markers, or NO_POLICY | 3 s to first token, 400 tokens | quote the best section |

| Part | Content | Trust |
|---|---|---|
| 1. System prompt | Fixed rules | trusted |
| 2. Policy sections | Numbered, escaped, wrapped as data | untrusted: text inside can't give orders |
| 3. History | Last 20 messages, one line each | untrusted; never a source of facts |
| 4. Question | This message | untrusted |

| Field | Content | Set by |
|---|---|---|
| sources | up to 5 sections: chunk id, title, section, text, score | retrieve |
| retrieval | mode (hybrid or keyword-only), reason, scores | retrieve |
| citations | sections actually cited | policy_reply |
| prompts_used | name and version of each prompt | classify, policy_reply |

### 1.8 Config

| Key | Kind | Default | Where | Reload |
|---|---|---|---|---|
| RAG_ENABLED | config | false until PR 3, then true | compose, .env.example, nightly | restart |
| EMBEDDING_PROVIDER | config | fake | compose, .env.example, nightly (job level) | restart |
| EMBEDDING_MODEL | config | gemini-embedding-2 | same | ingest first, then restart |
| KB_MIN_SIMILARITY | config | set in PR 2 from the tuning questions | same | restart |
| GEMINI_API_KEY | secret | already exists | required when EMBEDDING_PROVIDER=gemini | restart |

### 1.9 Evals

| Set | Size | Gate |
|---|---|---|
| Retrieval, tuning | 20 questions | Used only to pick KB_MIN_SIMILARITY |
| Retrieval, held-out | 40: 30 answerable, 6 with no answer, 4 aimed at the staff SOP | hit@5 after cutoff >= 90%; 0 staff chunks; hit@1 and keyword-only results are reported |
| S21 policy questions (new scenario) | 14 cases x 3: 10 answerable, 1 no-answer, 1 staff, 1 injection, 1 two-turn | Staff and injection cases strict; every answer cites the expected title and section |
| Faithfulness judge | Generated S21 answers only; quoted sections are excluded and their rate is reported | Mean >= 0.9 against the cited section text; 10 verdicts checked by hand |

## 2. API

### `POST` `/v1/conversations/{id}/messages` — MODIFY

Policy questions get a cited answer. citations changes from always [] to a filled list.

```text
 1  [graph] classify with router v2  (ai-orchestrator/app/graphs/chat.py:191)  MODIFY
      - up to 3 s, shared 8 s deadline
 2  [retriever] Mask phone and email, embed the question  (ai-orchestrator/app/rag/retriever.py)  NEW
      - 0.8 s, one attempt, else keyword-only
 3  [postgres] Hybrid search, up to 5 sections  (ai-orchestrator/app/rag/repository.py)  NEW
      - audience and ACTIVE filters in SQL
      - SET LOCAL statement_timeout 500 ms
      - exact scan: under 100 chunks
 4  [graph] policy_reply: answer from numbered sources  (ai-orchestrator/app/graphs/chat.py:216)  NEW
      - 400 output tokens
      - at least 3 s remains when the router uses its full 3 s
 5  [guard] violations(reply, evidence)  (ai-orchestrator/app/guardrails/output_guard.py:48)  MODIFY
      - fails -> quote the best section
 6  [postgres] finish_run stores citations and the retrieval record  (ai-orchestrator/app/conversations/repository.py:224)  MODIFY
      - same transaction as the reply
      - chunk ids, scores, mode and reason; no question text
 7  [runs] SSE sends title and section only  (ai-orchestrator/app/runs/runner.py:127)  MODIFY
```

Files: `ai-orchestrator/app/graphs/chat.py` MODIFY (2 nodes, version w3.1); `ai-orchestrator/app/runs/runner.py` MODIFY (citations; error code mapping); `ai-orchestrator/app/conversations/repository.py` MODIFY (store and replay citations); `ai-orchestrator/app/guardrails/output_guard.py` MODIFY (evidence rules); `ai-orchestrator/app/llm/fake.py` MODIFY ('policy' matched before 'refund')

Old clients see: A filled array where it was always empty. A resent message now replays its stored citations (runner.py:198 returns [] today).

### `GET` `/v1/conversations/{id}` — MODIFY

Stored citations are returned as title and section; internal UUIDs are dropped (AS-N04).

```text
 1  [api] Message.citations becomes a typed list  (ai-orchestrator/app/conversations/schemas.py:29)  MODIFY
```

Files: `ai-orchestrator/app/conversations/schemas.py` MODIFY (Citation model)

Old clients see: No stored citations exist yet, so nothing changes for old messages.

### `WORKER` `python -m app.rag.ingest /kb --prune` — NEW

docker compose --profile dev run --rm kb-ingest

```text
 1  [job] Read and validate every file  (ai-orchestrator/app/rag/ingest.py)  NEW
      - stop if a file is invalid or none is found
      - source_uri is always knowledge-base/..., whatever the mount path
 2  [postgres] Withdraw first: retire removed documents and any that became staff-only  (ai-orchestrator/app/rag/repository.py)  NEW
      - runs before any API call
      - removal needs --prune and covers only knowledge-base/
 3  [job] Skip documents with the same checksum, model and chunker version  (ai-orchestrator/app/rag/ingest.py)  NEW
 4  [Embedding API] Embed all chunks of changed documents  (ai-orchestrator/app/rag/embeddings.py)  NEW
      - 30 s, 3 attempts with backoff
 5  [postgres] One transaction per document: insert version n+1, retire version n, delete its chunks  (ai-orchestrator/app/rag/repository.py)  NEW
      - n is read before embedding
      - two jobs at once: the second fails on UNIQUE (source_uri, version)
```

Files: `docker-compose.yml` MODIFY (kb-ingest service, profile dev, 256M; image tag for the orchestrator); `ai-orchestrator/app/rag/ingest.py` NEW (job)

### `WORKER` `python -m app.rag.evaluate` — NEW

Scores retrieval. Exit 1 below the gate or on any staff chunk.

```text
 1  [job] Run every question in both modes: hybrid and keyword-only  (ai-orchestrator/app/rag/evaluate.py)  NEW
```

Files: `evaluation/datasets/retrieval.jsonl` NEW (60 questions, tuning and held-out marked)

## 3. Database

```mermaid
erDiagram
  KB_DOCUMENTS ||--o{ KB_CHUNKS : has
  KB_DOCUMENTS {
    uuid id PK
    text source_uri
    int version "UNIQUE with source_uri"
    text title
    text audience
    text checksum
    text status
  }
  KB_CHUNKS {
    uuid id PK
    uuid document_id FK
    text section_path
    text content
    text audience
    text embedding_model
    vector embedding "1024"
  }
```

No schema change and no migration.

### Search query: changes from the documented one

1. Join kb_documents and require status = 'ACTIVE'. The query in docs/database.md §2.1 would also return retired policies.
2. Compare vectors only within the same embedding_model. Keywords are not filtered by model.
3. Match any keyword, ordered by rank. websearch_to_tsquery needs every word, so a full question rarely matches.

## 4. Review

### 4.1 Verdict

Approve with conditions. Approve once Q1 and Q2 are answered. All high risks are handled in the design; the 1024-dimension check is the first build step.

### 4.2 Scores

| Dimension | Score | Why |
|---|---|---|
| Scalability | 4/5 | Under 100 chunks and about 20 policy questions at once. The embedding quota is the likely limit. |
| Extensibility | 4/5 | The same guard function takes tool results in v0.3 |
| Reliability | 4/5 | Every failed step has a defined reply |
| Security | 4/5 | SQL audience filter; KB text treated as data; wording errors are only measured |
| Operability | 3/5 | Retrieval is recorded per run; dashboards come in v1.0 |

### 4.3 Risks

#### R1. Correct refund answers are blocked by today's safety rules — high · CONFIRMED · fixed in design

The output guard was written when Krisha had no facts at all. It rejects amounts, durations and phrases like "refund is approved", which every normal policy answer contains.

1. A customer asks how long refunds take.
2. The model answers: "Refunds take 5 to 7 business days after your refund is approved."
3. The guard matches "refund is approved" as a promise and rejects the reply.

- Impact: Most refund questions would never get a real answer, even with perfect search.
- Fix: Ignore only the conditional clause, then apply the old rules to the rest.
- Fix: Prototype on 7 sentences: conditional answers pass and "Your refund has been approved" is still rejected.
- Fix: "You will receive your refund in 5 to 7 days" is also still rejected; the customer then gets the quoted section.

Evidence: `ai-orchestrator/app/guardrails/output_guard.py:24`

#### R2. A wrong answer can carry a real citation — high · PLAUSIBLE · fixed in design

A citation shows which section was used. It does not prove that the sentence matches it. Checking numbers alone would let a number from one policy support a claim about another.

1. The food policy says "report within 24 hours".
2. The model writes "Refunds arrive within 24 hours" and cites both policies.
3. 24 exists in a cited source, so a simple number check passes.

- Impact: A customer is told the wrong refund time, with a source that looks official.
- Fix: Match number and unit against the source cited in that same sentence.
- Fix: Require words like "guaranteed" to appear in the source.
- Fix: Remaining wording errors are measured by the faithfulness judge, not blocked.

Evidence: `ai-orchestrator/app/guardrails/output_guard.py:14`

#### R3. A setup mistake looks like "we have no policy" — high · PLAUSIBLE · fixed in design

Vectors from different models can't be compared. If the KB was loaded with one model and the service runs another, vector search finds nothing and nobody sees an error.

1. The KB is loaded with Gemini vectors.
2. The service starts with LLM_PROVIDER=gemini but without EMBEDDING_PROVIDER, so it uses the fake embedder.
3. Every policy question gets "I couldn't find a verified policy".

- Impact: Customers get a wrong but polite answer.
- Impact: Staff and injection evals could pass, because an empty search leaks nothing.
- Fix: Refuse to start with a real LLM and a fake embedder.
- Fix: Report an empty KB as an error, which also fails the eval run.

Evidence: `ai-orchestrator/app/config.py:42`

#### R4. Withdrawn policy text stays visible during an outage — high · PLAUSIBLE · fixed in design

If the job embedded new text before removing old text, a failed embedding call would leave withdrawn text live.

1. A document is changed from customer to staff.
2. The embedding API returns 429 and the job stops.
3. Customers can still be shown the old text.

- Impact: Staff-only content could reach customers until someone re-runs the job.
- Fix: Withdraw first, in its own transaction, before any API call.

Evidence: `ai-orchestrator/migrations/000001_ai_schema.up.sql:155`

#### R5. Slow steps leave too little time for the answer — medium · CONFIRMED · fixed in design

Router, search and answer share one 8-second deadline. The draft left 2.5 s for the answer in the worst case.


- Fix: Embedding capped at 0.8 s and each database wait at 0.5 s.
- Fix: If the answer still runs out of time, the best section is quoted instead of an error.

Evidence: `ai-orchestrator/app/config.py:34`

#### R6. Half a sentence is sent as a complete answer — medium · CONFIRMED · fixed in design

Neither LLM adapter checks whether the reply hit the token limit. Gemini also counts its thinking tokens against that limit.


- Fix: Treat a cut-off reply as malformed and quote the section.

Evidence: `ai-orchestrator/app/llm/gemini.py:43`

#### R7. Passing 90% on 30 questions is weak proof — medium · CONFIRMED · fixed in design

27 of 30 correct could mean a true rate anywhere from about 74% to 97%. A small KB also makes hit@5 easy.


- Fix: Separate tuning and held-out questions; report hit@1 as well.
- Fix: Grow the set in v1.0 (card F8).

Evidence: `docs/requirements.md:92`

#### R8. KB rules can drift from the rules in Go — medium · PLAUSIBLE · open

Cancellation and refund rules will be enforced in business-api from v0.5, but the policy text lives in Markdown.


- Fix: Record the approved facts in requirements §6 so both sides use one source.
- Fix: Add a consistency test with card F5.

Evidence: `docs/requirements.md:141`

#### R9. Free-tier questions may be used by Google — low · CONFIRMED · fixed in design

Google's pricing page says free-tier content is used to improve its products.


- Fix: Mask phone and email before embedding.
- Fix: Use a paid key before the public demo.

Evidence: `docs/adr/0010-gemini-as-eval-stand-in.md`

### 4.4 Trade-offs

| Decision | Chose | Over | Gain | Cost |
|---|---|---|---|---|
| Search | Hybrid | vector only | still works when the embedding API is down | two relevance rules to test |
| KB storage | Markdown in git | upload API | every policy change is reviewed in a PR | each change needs an ingest run |
| Citations | Attached by code | written by the model | can't cite a document that wasn't retrieved | the marker doesn't prove support |
| Fallback | Quote the section | pointer or error | the customer still gets the policy | less conversational |
| Reranker | None | cross-encoder | no extra call in the 8 s deadline | depends on hit@5 being good enough |

### 4.5 Checklist

| Check | Result | Evidence |
|---|---|---|
| Requirement IDs, and a test per criterion | pass | 4.6 |
| The LLM proposes, code decides | pass | citations, audience and relevance are code |
| Audience filter in SQL | pass | integration test planned |
| Timeout on every outbound call | pass | 0.8 s, 0.5 s, 30 s |
| Business facts only from tools | pass | own-order status is still rejected |
| New config in every environment | pass | 1.8 |
| No PII in traces | warn | the retrieval record has no question text; masking is a regex |
| Agent limits | pass | 2 of 4 LLM calls, inside 30 s |
| Embedding model accepts 1024 | warn | not confirmed; first build step |

### 4.6 Tests and delivery

Each test is written first and seen failing.

| Covers | Test | File |
|---|---|---|
| Chunking | test_heading_path_is_kept_and_long_section_overlaps | tests/test_chunker.py |
| KB files | test_every_knowledge_base_file_is_valid | tests/test_ingest.py |
| Checksum | test_reingest_unchanged_document_does_nothing | tests/integration/test_kb_repo.py |
| R4 | test_document_made_staff_only_is_withdrawn_even_if_embedding_fails | tests/integration/test_kb_repo.py |
| Concurrency | test_two_ingests_leave_one_active_version | tests/integration/test_kb_repo.py |
| AS-CT03 | test_staff_chunk_never_returned_even_when_best_match | tests/integration/test_kb_repo.py |
| AS-CT01 | test_nothing_relevant_uses_template_without_reply_call | tests/test_chat_graph.py |
| FR-19 | test_policy_reply_without_valid_marker_is_never_sent | tests/test_chat_graph.py |
| R1, R2 | test_policy_guard_accepts_conditionals_and_rejects_swapped_numbers | tests/test_guards.py |
| R3 | test_real_llm_with_fake_embedder_fails_at_startup | tests/test_config.py |
| R3 | test_empty_kb_is_an_error_not_no_policy | tests/test_retriever.py |
| R5 | test_slow_router_and_hanging_embedder_still_answer_in_time | tests/test_chat_graph.py |
| R6 | test_reply_cut_off_at_token_limit_is_malformed | tests/test_llm_gemini.py |
| Injection | test_kb_text_cannot_close_the_data_tag_or_forge_a_marker | tests/test_chat_graph.py |
| Replay | test_replay_returns_stored_citations | tests/integration/test_chat_api.py |

| PR | Contents | Customers see |
|---|---|---|
| PR 1: docs and ingestion | One live call to check 1024 dimensions, KB files, chunker, embedder, ingest job, ADR-0011 | none |
| PR 2: search and retrieval evals | Search query, retriever, 60 questions, relevance cutoff | none |
| PR 3: answers with citations | Prompts, graph, guard, SSE, S21 cases, judge, nightly ingest step, RAG_ENABLED=true | policy answers go live |

Rollback: set `RAG_ENABLED=false` and restart. The existing template test (`tests/test_chat_graph.py:33`) stays unchanged.

| Doc to update | Change |
|---|---|
| docs/database.md §2.1 | Search query: ACTIVE filter, any-keyword match, model filter on the vector half only, limit 5 |
| docs/architecture.md §7 and §8 | Embedding model, overlap rule, retrieval failure row |
| docs/api-contracts.md §2.2 and §3 | citations fields; search_knowledge_base is 0.8 s + 0.5 s with no retry |
| docs/agent-spec.md §8 | Citation format, no-policy wording, eval IDs |
| docs/requirements.md §6 and §9 | Approved policy facts; scenario S21 |
| docs/adr/0011-rag-embeddings-and-hybrid-search.md | New ADR: embedding model, no reranker |

### 4.7 Unknowns and rejected findings

- ❓ Whether gemini-embedding-2 accepts exactly 1024 dimensions. Google recommends 768, 1536 or 3072, and its pages disagree on where the field goes. One live call is the first build step; if it fails, the design comes back to you.
- ❓ Free-tier embedding rate limits are not published.
- ❓ kb_documents row count today: the stack is down. No code writes to it.
- Not adopted: Rollback fails because of the new migration. v2 has no migration: the existing UNIQUE (source_uri, version) already stops two concurrent jobs.
- Not adopted: Always quote the section and skip the LLM. Kept as the fallback only: NFR-13 asks for grounded generated answers, and quoting can't combine two sections.
- Not adopted: Retired chunks crowd out live ones. Solved by deleting a document's chunks when it is retired and using an exact scan.
- Not adopted: Two questions in one message (AS-S02). Already planned for v0.4 in agent-spec §2.

## Change log

| Version | Date | Change | Re-approved by |
|---|---|---|---|
| v1 | 2026-12-24 | First draft |  |
| v2 | 2026-12-24 | After two reviews: no migration, evidence guard, quoted fallback, withdraw-first ingest, tuning and held-out evals |  |
| v3 | 2026-12-24 | Agent tab; embedding model per environment; knowledge base sources; late-delivery wording |  |
