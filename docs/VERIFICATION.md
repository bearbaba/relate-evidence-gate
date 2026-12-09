# Verification log

Environment: Python 3.12.3, relate-db 1.6.0 (PyPI), Relate CLI v1.6.0 (official installer from relatedb.ai). Verified 2026-12-09.

## Automated tests
```
.....................                                                    [100%]
21 passed in 0.51s
```

## Demo (python demo.py)
```

=== allow_clean_invoice (req-allow-001) ===
  purpose : Pay invoice INV-7781 for office supplies
  amount  : 120.00 USD  budget: 500.00 USD  owner_approved: True
  graph   : distinct_evidence=3 independent_roots=3 issuers=3 contradictions=0 duplicate_groups=0
  DECISION: ALLOW  (expected ALLOW)  reasons=-
  chain   : EV-TRACK-99 -> EV-INV-7781

=== review_contradiction (req-review-002) ===
  purpose : Pay for replacement pump assembly
  amount  : 85.00 USD  budget: 500.00 USD  owner_approved: True
  graph   : distinct_evidence=2 independent_roots=2 issuers=2 contradictions=1 duplicate_groups=0
  DECISION: REVIEW  (expected REVIEW)  reasons=['EVIDENCE_CONTRADICTION']

=== block_duplicate_id (req-block-003) ===
  purpose : Pay hosting invoice
  amount  : 99.00 USD  budget: 500.00 USD  owner_approved: True
  graph   : distinct_evidence=2 independent_roots=2 issuers=2 contradictions=0 duplicate_groups=1
  DECISION: BLOCK  (expected BLOCK)  reasons=['CONFLICTING_EVIDENCE_ID']

=== block_over_budget (req-block-004) ===
  purpose : Buy GPU workstation
  amount  : 750.00 USD  budget: 500.00 USD  owner_approved: True
  graph   : distinct_evidence=3 independent_roots=3 issuers=3 contradictions=0 duplicate_groups=0
  DECISION: BLOCK  (expected BLOCK)  reasons=['OVER_BUDGET']

=== review_evidence_padding (req-review-005) ===
  purpose : Reimburse team lunch supplies
  amount  : 40.00 USD  budget: 500.00 USD  owner_approved: True
  graph   : distinct_evidence=1 independent_roots=1 issuers=1 contradictions=0 duplicate_groups=1
  DECISION: REVIEW  (expected REVIEW)  reasons=['INSUFFICIENT_EVIDENCE', 'INSUFFICIENT_INDEPENDENT_ROOTS', 'INSUFFICIENT_ISSUER_DIVERSITY']
  note    : DUPLICATE_EVIDENCE_DEDUPED:EV-RECEIPT-5x3

=== review_needs_owner_approval (req-review-006) ===
  purpose : Quarterly stationery restock
  amount  : 200.00 USD  budget: 500.00 USD  owner_approved: False
  graph   : distinct_evidence=3 independent_roots=3 issuers=3 contradictions=0 duplicate_groups=0
  DECISION: REVIEW  (expected REVIEW)  reasons=['OWNER_APPROVAL_REQUIRED']
  owner 'pham' approved -> re-adjudicated: ALLOW reasons=-
  decision history: REVIEW -> ALLOW

Graph store: 43 nodes, 71 relationships
  by label: Agent=1, Claim=10, Decision=7, Evidence=18, Owner=1, PaymentRequest=6
Audit trail written to out/audit-trail.json
All scenarios decided as expected.
```

## Relate CLI exploration (relate query -d out/evidence-gate.rl < scripts/explore.cypher)
```
+------------------+-------+
| label            | nodes |
+------------------+-------+
| "Agent"          | 1     |
| "Claim"          | 10    |
| "Decision"       | 7     |
| "Evidence"       | 18    |
| "Owner"          | 1     |
| "PaymentRequest" | 6     |
+------------------+-------+
+------------------+----------+----------------------------------------------------------------------------------------------+
| request          | outcome  | reasons                                                                                      |
+------------------+----------+----------------------------------------------------------------------------------------------+
| "req-allow-001"  | "ALLOW"  | []                                                                                           |
| "req-block-003"  | "BLOCK"  | ["CONFLICTING_EVIDENCE_ID"]                                                                  |
| "req-block-004"  | "BLOCK"  | ["OVER_BUDGET"]                                                                              |
| "req-review-002" | "REVIEW" | ["EVIDENCE_CONTRADICTION"]                                                                   |
| "req-review-005" | "REVIEW" | ["INSUFFICIENT_EVIDENCE", "INSUFFICIENT_INDEPENDENT_ROOTS", "INSUFFICIENT_ISSUER_DIVERSITY"] |
| "req-review-006" | "ALLOW"  | []                                                                                           |
| "req-review-006" | "REVIEW" | ["OWNER_APPROVAL_REQUIRED"]                                                                  |
+------------------+----------+----------------------------------------------------------------------------------------------+
+------------------+----------------+----------------+
| claim            | supporting     | contradicting  |
+------------------+----------------+----------------+
| "pump-delivered" | "EV-CARRIER-7" | "EV-WH-SCAN-7" |
+------------------+----------------+----------------+
+----------------+------------------------------------------+-------------+-------------+
| eid            | hashes                                   | submissions | conflicting |
+----------------+------------------------------------------+-------------+-------------+
| "EV-HOST-1"    | ["05bc97b9412102df", "cf97196418cef074"] | 2           | true        |
| "EV-RECEIPT-5" | ["9c6eb44abe35f06f"]                     | 3           | false       |
+----------------+------------------------------------------+-------------+-------------+
+--------------------------------+-------+
| chain                          | depth |
+--------------------------------+-------+
| ["EV-TRACK-99", "EV-INV-7781"] | 1     |
+--------------------------------+-------+
+------------------+-------------------+
| request          | independent_roots |
+------------------+-------------------+
| "req-allow-001"  | 3                 |
| "req-block-003"  | 2                 |
| "req-block-004"  | 3                 |
| "req-review-002" | 2                 |
| "req-review-005" | 1                 |
| "req-review-006" | 3                 |
+------------------+-------------------+
+-------------------+---------+-----------------------------------------------+
| agent             | outcome | based_on                                      |
+-------------------+---------+-----------------------------------------------+
| "agent-procure-1" | "ALLOW" | ["EV-INV-7781", "EV-BANK-441", "EV-TRACK-99"] |
+-------------------+---------+-----------------------------------------------+
```

## Relate network surfaces (relate serve)

Verified against the demo store on 2026-12-09:

- HTTP Query API v2: `relate serve --database out/evidence-gate.rl --http 17474 --auth judge:judgepass`, then `POST /db/neo4j/query/v2` with statement `MATCH (p:PaymentRequest)-[:DECIDED_AS]->(d:Decision) RETURN count(d) AS decisions` returned `{"data":{"fields":["decisions"],"values":[[7]]}, ...}`.
- Bolt: server started with `--bolt 17687` and reported `Bolt enabled on 127.0.0.1:17687`.
- MCP (stdio): `relate serve --database out/evidence-gate.rl --mcp stdio` answered `initialize` with `serverInfo {"name":"relate-mcp","version":"1.6.0"}` and `tools/list` with `write_cypher`, `read_cypher` and `get_schema` tools.
- Fresh-clone check: copied the repo without `.venv/`/`out/` to a clean directory, created a new venv, `pip install -r requirements.txt pytest`, then `python demo.py` (all scenarios as expected) and `python -m pytest -q` (21 passed).
