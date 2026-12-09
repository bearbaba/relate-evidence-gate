# EvidenceGraph Gate

**A payment gate for AI agents that decides from a graph of evidence — not from the agent's own summary.**

Built for the [Relate by Neo4j Hackathon](https://relate.devpost.com/) ("Context, Connected") on [Relate](https://relatedb.ai), Neo4j's open-source embedded graph database for AI agents.

## The problem

AI agents are starting to spend real money: paying invoices, buying API credits, reimbursing purchases. Before money moves, someone must answer: *is this payment justified by the evidence?* The naive approach — let the agent summarize its own evidence and trust the summary — fails in predictable ways:

- **Evidence padding:** the same receipt submitted three times looks like three corroborations.
- **Echo chambers:** three "independent" confirmations that all cite the same single source.
- **Silent contradictions:** a carrier says "delivered", the warehouse scan says "never received" — and nobody notices because the two facts live in different systems.
- **Recycled IDs:** the same evidence ID reused with a different amount.
- **Budget drift:** a well-evidenced payment that still exceeds the owner's budget or lacks the owner's approval.

Every one of these is a *relationship* problem. That is exactly what a graph is for.

## What EvidenceGraph Gate does

An agent submits a payment request with claims ("the invoice is genuine", "the goods were delivered") and evidence items that support or contradict those claims, including which other evidence they cite. The gate:

1. **Stores the case as a graph** in Relate (embedded, in-process, no server to deploy).
2. **Computes every decision input with Cypher graph queries** — distinct evidence counting, independent-root detection over citation edges, contradiction patterns, duplicate-ID conflict grouping, citation-cycle and unresolved-citation detection, budget and owner-approval checks.
3. **Decides `ALLOW` / `REVIEW` / `BLOCK`** with machine-readable reason codes.
4. **Writes the decision back into the same graph** as a `Decision` node with `BASED_ON` edges to the exact evidence it relied on — a permanent, queryable audit trail. When the owner later approves a `REVIEW`, re-adjudication creates a new decision and links the old one with `SUPERSEDED_BY`, so history is never rewritten.

The gate never moves money itself; it is the checkpoint *before* payment. `paymentExecuted` is always the caller's next step, and only on `ALLOW`.

## Graph schema

```
(Agent)-[:SUBMITTED]->(PaymentRequest)-[:ASSERTS]->(Claim)
(Agent)-[:OWNED_BY]->(Owner)-[:APPROVED]->(PaymentRequest)
(Evidence)-[:SUPPORTS]->(Claim)
(Evidence)-[:CONTRADICTS]->(Claim)
(Evidence)-[:CITES]->(Evidence)
(PaymentRequest)-[:DECIDED_AS]->(Decision)-[:BASED_ON]->(Evidence)
(Decision)-[:SUPERSEDED_BY]->(Decision)
```

Each evidence *submission* is its own node with a unique `uid`, while `evidence_id` is a plain property — so the graph can distinguish "the same receipt submitted 3 times" (benign, deduplicated) from "the same ID with two different statements" (conflicting reuse, blocked). A citation to a non-existent evidence ID becomes an explicit `missing: true` node, turning "unresolved citation" into a simple graph pattern instead of a silent gap.

## Decision policy

All thresholds are deterministic and configurable (`evidence_gate.Policy`):

| Outcome | Reason code | Graph condition |
|---|---|---|
| BLOCK | `OVER_BUDGET` | `amount_cents > budget_cents` |
| BLOCK | `CONFLICTING_EVIDENCE_ID` | one `evidence_id` with ≥2 distinct `content_hash` values |
| REVIEW | `INSUFFICIENT_EVIDENCE` | distinct supporting evidence IDs < 2 |
| REVIEW | `INSUFFICIENT_INDEPENDENT_ROOTS` | supporting evidence that does not merely cite another supporting item for the same claim < 2 |
| REVIEW | `INSUFFICIENT_ISSUER_DIVERSITY` | distinct evidence issuers < 2 |
| REVIEW | `EVIDENCE_CONTRADICTION` | a claim has both `SUPPORTS` and `CONTRADICTS` evidence |
| REVIEW | `UNSUPPORTED_CLAIM` | a claim with no supporting evidence |
| REVIEW | `UNRESOLVED_CITATION` | a `CITES` edge to a `missing` evidence node |
| REVIEW | `CITATION_CYCLE` | an evidence item reachable from itself via `CITES*` |
| REVIEW | `OWNER_APPROVAL_REQUIRED` | amount above the auto-approve limit (default 50.00) without an `APPROVED` edge from the owner |

`BLOCK` wins over `REVIEW`, but all detected problems are reported together so a human sees the full picture in one receipt.

The independent-root rule is the heart of the graph approach: corroboration only counts when it is *structurally* independent. If B and C both cite A for the same claim, the graph counts one root, not three — an echo chamber cannot fake consensus.

## Quick start (for judges)

Requirements: Python 3.9+. No API keys, no network calls at runtime, no server.

```bash
git clone <this-repo>
cd relate-evidence-gate
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python demo.py
```

The demo runs six scenarios end-to-end against a real Relate store (`out/evidence-gate.rl`), prints a decision receipt for each, writes the full audit trail to `out/audit-trail.json`, and exits non-zero if any scenario decides unexpectedly:

| Scenario | What it shows | Decision |
|---|---|---|
| `allow_clean_invoice` | 3 issuers corroborate 2 claims, one citation chain | ALLOW |
| `review_contradiction` | carrier vs. warehouse disagree on delivery | REVIEW |
| `block_duplicate_id` | same evidence ID, two different amounts | BLOCK |
| `block_over_budget` | perfect evidence, amount over budget | BLOCK |
| `review_evidence_padding` | one receipt submitted 3× counts once | REVIEW |
| `review_needs_owner_approval` | clean evidence over the auto-approve limit → owner approves in-graph → re-adjudicated | REVIEW → ALLOW |

Run a single scenario: `python demo.py --scenario block_duplicate_id`. In-memory instead of a file: `python demo.py --db :memory:`.

### Explore the graph yourself

With the [Relate CLI](https://relatedb.ai) installed (`curl -sSfL https://relatedb.ai/install.sh | bash`):

```bash
relate query -d out/evidence-gate.rl < scripts/explore.cypher
```

`scripts/explore.cypher` contains seven ready-made queries (decisions with reasons, the contradiction behind a REVIEW, the duplicate ID behind a BLOCK, citation chains, independent roots per request, full audit trail). Or serve the same store over Relate's network surfaces and open it in Neo4j Browser / any Bolt driver / an MCP host:

```bash
relate serve --database out/evidence-gate.rl --http 7474 --bolt 7687 --mcp 7475 --auth judge:judgepass
# HTTP Query API v2:  POST http://127.0.0.1:7474/db/neo4j/query/v2  (basic auth judge:judgepass)
# Bolt:               bolt://127.0.0.1:7687
# MCP (stdio):        relate serve --database out/evidence-gate.rl --mcp stdio
```

### Use it as an agent tool

`evidence_gate/agent_tool.py` exposes the gate the way an LLM agent would call it — an OpenAI-style function schema (`TOOL_SCHEMA`) plus `adjudicate_payment(gate, arguments) -> receipt` with `may_pay` set only on `ALLOW`. The same shape maps onto MCP tool definitions.

### Use it as a library

```python
from evidence_gate import EvidenceGate, ClaimInput, EvidenceInput, PaymentRequestInput

with EvidenceGate("gate.rl") as gate:          # or ":memory:"
    result = gate.submit(PaymentRequestInput(
        id="req-1", agent_id="procure-bot", agent_name="ProcureBot",
        owner="pham", amount_cents=12_000, budget_cents=50_000,
        payee="acme-supplies", purpose="Pay invoice INV-7781",
        owner_approved=True,
        claims=[ClaimInput("invoice-genuine", "Invoice INV-7781 is genuine")],
        evidence=[
            EvidenceInput("EV-1", "acme-supplies", "Invoice total 120.00 USD", "invoice-genuine"),
            EvidenceInput("EV-2", "bank-feed", "Payee matches vendor record", "invoice-genuine"),
        ],
    ))
    print(result.outcome, result.reasons)      # ALLOW []
```

## Tests

```bash
pip install pytest
python -m pytest -q        # 21 tests
```

Coverage includes every policy rule, the echo-chamber and padding attacks, citation cycles and unresolved citations, the owner-approval supersede flow, audit-trail contents, persistence across reopening a `.rl` store, and the agent-tool interface.

## How Relate is used

- **Embedded Python client** (`relate-db`, `import relate`): the gate runs Relate in-process — `relate.connect(":memory:")` for ephemeral adjudication or a single-file `.rl` store for a durable audit graph. No server, works offline, ships inside the agent.
- **Cypher as the decision engine:** distinct counting (`count(DISTINCT ...)`), contradiction patterns (`(s)-[:SUPPORTS]->(cl)<-[:CONTRADICTS]-(x)`), duplicate grouping (`collect(DISTINCT content_hash)`), variable-length citation traversal (`[:CITES*1..8]`, `[n IN nodes(path) | ...]`), existence checks for independent roots and unsupported claims, plus uniqueness constraints and an index on `evidence_id`.
- **Transactions/bookmarks:** each statement commits atomically; the decision write (Decision node + `BASED_ON` + `SUPERSEDED_BY`) is a single statement, so the audit graph can never be half-written.
- **Network surfaces for inspection:** the same `.rl` store is served via `relate serve` over HTTP Query API v2, Bolt and MCP (all verified during development), so humans and other agents can query the audit trail with standard Neo4j tooling.

## Reused code disclosure (hackathon rules)

This project reuses the *concept* of the author's own earlier project, SpendProof / COUNTERTRACE (pre-payment adjudication for AI agents: count distinct evidence IDs, check budget and owner approval, decide ALLOW/REVIEW/BLOCK). No SpendProof code is copied into this repository. Everything in this repo — the Relate graph schema, all Cypher queries, the citation-chain and independent-root analysis, the decision/audit persistence, the agent-tool interface, tests and demo — was written new for this hackathon (started 2026-12-09, after the 2026-11-11 start date). Only the new Relate implementation should be judged.

## AI coding tools disclosure

This project was built with AI coding assistance (Muse, Meta's personal AI agent), as permitted by the hackathon rules. All code was executed and tested locally against Relate 1.6.0; test results are reproducible with the commands above.

## Project structure

```
evidence_gate/
  models.py      dataclasses: claims, evidence, payment requests, policy
  gate.py        EvidenceGate: ingest, Cypher analysis, policy, audit
  scenarios.py   six sample payment cases with expected outcomes
  agent_tool.py  LLM function-calling interface (schema + handler)
  cli.py         demo runner (asserts expected outcomes, writes audit JSON)
demo.py          one-command demo entry point
scripts/explore.cypher   judge-friendly Cypher queries for the demo store
tests/           pytest suite (21 tests)
SUBMISSION.md    Devpost submission text + demo video script
```

## Limitations & next steps

- Evidence authenticity (signatures, issuer trust) is out of scope: the gate checks *consistency and corroboration structure*, assuming evidence statements arrive from systems the owner already trusts. Next step: signed evidence envelopes verified before ingest.
- Contradictions always escalate to a human. A future version could weigh issuer reliability (learned from past adjudications stored in the same graph) to auto-resolve low-stakes conflicts.
- The policy is single-request: cumulative spend across split payments for one purchase is not yet aggregated. The graph already stores every request per agent/owner, so a rolling-window budget query is a natural next Cypher addition.
- Amounts are integer cents in one currency per request; FX conversion belongs upstream.

## License

MIT — see `LICENSE`. Relate itself is Apache-2.0 by Neo4j.
