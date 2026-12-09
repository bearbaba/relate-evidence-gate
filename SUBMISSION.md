# Devpost submission — Relate by Neo4j Hackathon

Deadline: 18:00 PST 2026-12-11 = 09:00 2026-12-12 (Asia/Ho_Chi_Minh). Submit the evening of 2026-12-11.

## Project title

EvidenceGraph Gate

## Tagline

A payment gate for AI agents that decides ALLOW / REVIEW / BLOCK from a graph of evidence in Relate — not from the agent's own summary.

## Links

- GitHub repo (public, topic `relate`): _to fill after push_
- Demo video (≤2 min): _to fill after recording_
- Live demo: run locally — `pip install -r requirements.txt && python demo.py` (no keys needed, works offline)

## Description (paste into Devpost)

### Inspiration

AI agents are starting to spend real money — paying invoices, buying API credits, reimbursing purchases. Before money moves, someone has to answer: is this payment justified by the evidence? The usual approach, letting the agent summarize its own evidence, fails in ways that are all about *relationships*: the same receipt submitted three times looks like three corroborations; three "independent" confirmations all cite one source; a carrier says "delivered" while the warehouse scan says "never received" and nobody notices; the same evidence ID gets reused with a different amount. Relate's theme — Context, Connected — is exactly the fix: keep the connections, and decide from them.

### What it does

EvidenceGraph Gate is a pre-payment checkpoint for AI agents. The agent submits a payment request with claims ("the invoice is genuine", "the goods were delivered") and evidence that supports or contradicts each claim, including which other evidence each item cites. The gate stores the case as a graph in Relate, computes every decision input with Cypher queries, and returns ALLOW, REVIEW or BLOCK with machine-readable reason codes:

- distinct evidence counting defeats padding (one receipt ×3 counts once);
- independent-root detection over CITES edges defeats echo chambers (B and C citing A = one root);
- SUPPORTS/CONTRADICTS patterns surface silent disagreements between systems;
- duplicate-ID grouping blocks recycled evidence IDs with conflicting content;
- citation-cycle and unresolved-citation checks catch circular or phantom justification;
- budget and owner-approval edges enforce the human owner's limits.

The decision is written back into the same graph as a Decision node with BASED_ON edges to the exact evidence relied on. When an owner approves a REVIEW, re-adjudication supersedes the old decision instead of overwriting it — the audit trail is permanent and queryable. The gate also exposes an LLM function-calling interface, so an agent can call `adjudicate_payment` before paying and only proceed on ALLOW.

### How we built it

Python + Relate's embedded client (`relate-db`): the graph engine runs in-process, in memory or as a single `.rl` file, so the gate ships inside the agent with no server to deploy and works offline. All decision metrics are Cypher: `count(DISTINCT ...)` for corroboration, variable-length `[:CITES*1..8]` paths with `[n IN nodes(path) | ...]` for citation chains, `EXISTS` patterns for independent roots and unsupported claims, `collect(DISTINCT content_hash)` for duplicate conflicts, plus uniqueness constraints and an index. Python only applies policy thresholds and persists the decision atomically. The same store can be served with `relate serve` over HTTP Query API v2, Bolt and MCP, so judges and other agents can inspect the audit graph with standard Neo4j tooling — `scripts/explore.cypher` has seven ready-made queries.

### Challenges we ran into

Modeling duplicates honestly: if evidence were merged by ID, padding and conflicting reuse would be invisible, so each submission is its own node and the graph reasons about ID groups. Citations to non-existent evidence become explicit "missing" nodes so unresolved references are a queryable pattern rather than a silent gap. Independence had to be defined structurally (per claim, over citation edges) so cross-claim citations don't falsely reduce corroboration.

### Accomplishments

A complete, tested adjudication loop: 21 automated tests, a six-scenario demo that asserts its own expected outcomes (ALLOW, contradiction REVIEW, duplicate-ID BLOCK, over-budget BLOCK, padding REVIEW, owner-approval REVIEW→ALLOW), JSON audit receipts, and verified Relate surfaces (embedded Python, CLI, HTTP Query API, Bolt, MCP) against Relate 1.6.0.

### What we learned

Graph structure turns "trust the agent's summary" into checkable facts. The most valuable query was the smallest: counting roots instead of items. Corroboration is a property of the citation topology, not of the evidence count.

### What's next

Signed evidence envelopes verified before ingest; issuer-reliability weighting learned from past adjudications in the same graph; rolling-window budgets that aggregate split payments across requests; and an MCP server wrapper so any agent host can call the gate as a native tool.

### Reused work & AI tools disclosure

The adjudication concept (distinct-evidence counting, budget + owner approval, ALLOW/REVIEW/BLOCK) comes from the author's earlier SpendProof/COUNTERTRACE project; no code was copied. The Relate graph schema, all Cypher, citation/independence analysis, audit persistence, agent-tool interface, tests and demo were built new for this hackathon. Built with AI coding assistance (Muse), as permitted by the rules. No paid APIs are used; judges need no keys.

## Built with

Relate by Neo4j (embedded Python client `relate-db`, Cypher, Relate CLI, HTTP Query API v2, Bolt, MCP), Python 3.12, pytest.

## Demo video script (≤2:00)

Record a terminal screen-share at 1080p. Speak or caption each beat; keep total ≤1:55.

| Time | On screen | Narration |
|---|---|---|
| 0:00–0:15 | Title slide / README header | "AI agents are starting to spend money. EvidenceGraph Gate checks the evidence before they pay — using a graph, in Relate." |
| 0:15–0:30 | `pip install -r requirements.txt && python demo.py` starts | "One command. No server, no API keys — Relate runs embedded in the process." |
| 0:30–0:50 | Scenario 1 ALLOW + citation chain line | "Clean invoice: three issuers corroborate two claims. The graph traces the citation chain and allows the payment." |
| 0:50–1:10 | Scenario 2 REVIEW (contradiction) | "Here the carrier says delivered, the warehouse says never received. A SUPPORTS-versus-CONTRADICTS pattern catches it — REVIEW for a human." |
| 1:10–1:30 | Scenarios 3+5 BLOCK/REVIEW (duplicate ID, padding) | "Same evidence ID with two amounts? Blocked. One receipt pasted three times? The graph counts distinct IDs and independent roots — padding and echo chambers don't fake corroboration." |
| 1:30–1:45 | Scenario 6 REVIEW → owner approves → ALLOW, decision history | "Over the auto-approve limit, the owner approves in the graph and the gate re-decides. History is superseded, never rewritten." |
| 1:45–2:00 | `relate query -d out/evidence-gate.rl < scripts/explore.cypher` output + audit JSON | "Every decision stays in the graph with BASED_ON edges to its evidence — a permanent audit trail any Neo4j tool can query. EvidenceGraph Gate: context, connected, before money moves." |

## Submission checklist

- [ ] Push public GitHub repo, add topic `relate`
- [ ] Verify clone-from-scratch: fresh venv, `pip install -r requirements.txt`, `python demo.py`, `python -m pytest -q`
- [ ] Record video ≤2 min per script, upload (YouTube unlisted or Devpost upload)
- [ ] Devpost: title, tagline, description above, Built With, repo link, video link
- [ ] Team/solo info, country Vietnam; confirm ≥18 eligibility
- [ ] Submit before 09:00 2026-12-12 VN (target evening 2026-12-11); screenshot confirmation
- [ ] Note: prizes are hardware shipped by Neo4j; winner bears import taxes/fees — accepted risk recorded in sweep file
