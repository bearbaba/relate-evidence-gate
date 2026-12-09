"""EvidenceGraph Gate core: graph-backed payment adjudication on Relate.

Graph schema (Relate / Cypher):

Nodes
    (:Agent {id, name})
    (:Owner {id})
    (:PaymentRequest {id, amount_cents, budget_cents, currency, payee,
                      purpose, owner_approved})
    (:Claim {id, text})
    (:Evidence {uid, evidence_id, issuer, statement, content_hash, missing})
    (:Decision {id, outcome, reasons, decided_at})

Relationships
    (Agent)-[:SUBMITTED]->(PaymentRequest)
    (Agent)-[:OWNED_BY]->(Owner)
    (Owner)-[:APPROVED]->(PaymentRequest)
    (PaymentRequest)-[:ASSERTS]->(Claim)
    (Evidence)-[:SUPPORTS]->(Claim)
    (Evidence)-[:CONTRADICTS]->(Claim)
    (Evidence)-[:CITES]->(Evidence)
    (PaymentRequest)-[:DECIDED_AS]->(Decision)
    (Decision)-[:BASED_ON]->(Evidence)
    (Decision)-[:SUPERSEDED_BY]->(Decision)

Every metric that drives the decision is computed by a Cypher query over
this graph (distinct evidence counting, contradiction detection,
duplicate-id conflict grouping, citation-chain tracing, independent-root
detection). Python only applies the policy thresholds to the numbers the
graph returns, then writes the Decision node and its BASED_ON audit
edges back into the same graph.
"""

from __future__ import annotations

import datetime as _dt
import uuid

import relate

from .models import DecisionResult, PaymentRequestInput, Policy

SCHEMA_STATEMENTS = [
    "CREATE CONSTRAINT agent_id IF NOT EXISTS FOR (a:Agent) REQUIRE a.id IS UNIQUE",
    "CREATE CONSTRAINT owner_id IF NOT EXISTS FOR (o:Owner) REQUIRE o.id IS UNIQUE",
    "CREATE CONSTRAINT request_id IF NOT EXISTS FOR (p:PaymentRequest) REQUIRE p.id IS UNIQUE",
    "CREATE CONSTRAINT claim_key IF NOT EXISTS FOR (c:Claim) REQUIRE c.key IS UNIQUE",
    "CREATE CONSTRAINT evidence_uid IF NOT EXISTS FOR (e:Evidence) REQUIRE e.uid IS UNIQUE",
    "CREATE INDEX evidence_id_idx IF NOT EXISTS FOR (e:Evidence) ON (e.evidence_id)",
]


class EvidenceGate:
    def __init__(self, database: str = ":memory:", policy: Policy | None = None):
        self.conn = relate.connect(database)
        self.policy = policy or Policy()
        for stmt in SCHEMA_STATEMENTS:
            self.conn.execute(stmt)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "EvidenceGate":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Ingest
    # ------------------------------------------------------------------
    def submit(self, req: PaymentRequestInput) -> DecisionResult:
        """Store a payment request as a graph and adjudicate it."""
        self._ingest(req)
        return self._decide(req.id)

    def _ingest(self, req: PaymentRequestInput) -> None:
        c = self.conn
        c.execute(
            """
            MERGE (a:Agent {id: $agent_id})
            SET a.name = $agent_name
            MERGE (o:Owner {id: $owner})
            MERGE (a)-[:OWNED_BY]->(o)
            CREATE (p:PaymentRequest {
                id: $id, amount_cents: $amount, budget_cents: $budget,
                currency: $currency, payee: $payee, purpose: $purpose,
                owner_approved: $approved
            })
            CREATE (a)-[:SUBMITTED]->(p)
            """,
            {
                "agent_id": req.agent_id,
                "agent_name": req.agent_name,
                "owner": req.owner,
                "id": req.id,
                "amount": req.amount_cents,
                "budget": req.budget_cents,
                "currency": req.currency,
                "payee": req.payee,
                "purpose": req.purpose,
                "approved": req.owner_approved,
            },
        )
        if req.owner_approved:
            c.execute(
                "MATCH (o:Owner {id: $owner}), (p:PaymentRequest {id: $id}) "
                "CREATE (o)-[:APPROVED]->(p)",
                {"owner": req.owner, "id": req.id},
            )
        for claim in req.claims:
            c.execute(
                """
                MATCH (p:PaymentRequest {id: $pid})
                CREATE (cl:Claim {key: $key, id: $cid, text: $text})
                CREATE (p)-[:ASSERTS]->(cl)
                """,
                {"pid": req.id, "key": f"{req.id}:{claim.id}",
                 "cid": claim.id, "text": claim.text},
            )
        # Evidence nodes: uid is unique per submission instance, so the
        # same evidence_id can appear twice (padding / conflicting reuse)
        # and the graph can tell those cases apart.
        uids: list[str] = []
        for i, ev in enumerate(req.evidence):
            uid = f"{req.id}:ev{i}"
            uids.append(uid)
            rel = "SUPPORTS" if ev.stance == "supports" else "CONTRADICTS"
            c.execute(
                f"""
                MATCH (cl:Claim {{key: $key}})
                CREATE (e:Evidence {{
                    uid: $uid, evidence_id: $eid, issuer: $issuer,
                    statement: $statement, content_hash: $hash, missing: false
                }})
                CREATE (e)-[:{rel}]->(cl)
                """,
                {"key": f"{req.id}:{ev.claim_id}", "uid": uid,
                 "eid": ev.evidence_id, "issuer": ev.issuer,
                 "statement": ev.statement, "hash": ev.hash},
            )
        # Citation edges. A citation to an evidence_id that does not exist
        # anywhere in the graph becomes an explicit "missing" node, so the
        # unresolved-citation query is a plain graph pattern.
        for uid, ev in zip(uids, req.evidence):
            for cited_id in ev.cites:
                c.execute(
                    """
                    MATCH (src:Evidence {uid: $uid})
                    OPTIONAL MATCH (tgt:Evidence {evidence_id: $cid})
                    WHERE tgt.uid <> $uid AND tgt.missing = false
                    WITH src, collect(tgt) AS targets
                    FOREACH (t IN targets | CREATE (src)-[:CITES]->(t))
                    WITH src, targets
                    WHERE size(targets) = 0
                    MERGE (m:Evidence {uid: $missing_uid})
                    SET m.evidence_id = $cid, m.missing = true,
                        m.issuer = '', m.statement = '', m.content_hash = ''
                    CREATE (src)-[:CITES]->(m)
                    """,
                    {"uid": uid, "cid": cited_id,
                     "missing_uid": f"missing:{cited_id}"},
                )

    # ------------------------------------------------------------------
    # Graph analysis (all decision inputs come from Cypher)
    # ------------------------------------------------------------------
    def analyze(self, request_id: str) -> dict:
        c = self.conn
        p = {"pid": request_id}

        head = c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})
            RETURN p.amount_cents AS amount, p.budget_cents AS budget,
                   p.owner_approved AS approved
            """, p).single()

        counts = c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
            OPTIONAL MATCH (cl)<-[:SUPPORTS]-(s:Evidence)
            OPTIONAL MATCH (cl)<-[:CONTRADICTS]-(x:Evidence)
            RETURN count(DISTINCT s.evidence_id) AS distinct_support_ids,
                   count(DISTINCT s.issuer) AS distinct_issuers,
                   count(DISTINCT s.uid) AS support_nodes,
                   count(DISTINCT x.uid) AS contradict_nodes
            """, p).single()

        # Independent roots: supporting evidence that does not merely cite
        # another supporting item for the same claim. An agent cannot fake
        # corroboration by re-quoting its own source.
        roots = c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS]-(e:Evidence)
            WHERE NOT EXISTS {
                MATCH (e)-[:CITES]->(o:Evidence)-[:SUPPORTS]->(cl)
            }
            RETURN count(DISTINCT e.evidence_id) AS independent_roots,
                   collect(DISTINCT e.evidence_id) AS root_ids
            """, p).single()

        contradictions = [dict(r) for r in c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
            MATCH (s:Evidence)-[:SUPPORTS]->(cl)<-[:CONTRADICTS]-(x:Evidence)
            RETURN cl.id AS claim_id,
                   collect(DISTINCT s.evidence_id) AS supporting,
                   collect(DISTINCT x.evidence_id) AS contradicting
            """, p)]

        duplicate_groups = [dict(r) for r in c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS|CONTRADICTS]-(e:Evidence)
            WITH e.evidence_id AS eid,
                 collect(DISTINCT e.content_hash) AS hashes,
                 count(DISTINCT e.uid) AS submissions
            WHERE submissions > 1
            RETURN eid AS evidence_id, hashes, submissions,
                   size(hashes) > 1 AS conflicting
            """, p)]

        unsupported = [r["claim_id"] for r in c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
            WHERE NOT EXISTS { MATCH (cl)<-[:SUPPORTS]-(:Evidence) }
            RETURN cl.id AS claim_id
            """, p)]

        cycles = [r["evidence_id"] for r in c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS|CONTRADICTS]-(e:Evidence)
            MATCH (e)-[:CITES*1..8]->(e)
            RETURN DISTINCT e.evidence_id AS evidence_id
            """, p)]

        unresolved = [dict(r) for r in c.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS|CONTRADICTS]-(e:Evidence)
            MATCH (e)-[:CITES]->(m:Evidence {missing: true})
            RETURN DISTINCT e.evidence_id AS from_id, m.evidence_id AS missing_id
            """, p)]

        chains = self._citation_chains(request_id)

        return {
            "amount_cents": head["amount"],
            "budget_cents": head["budget"],
            "owner_approved": bool(head["approved"]),
            "distinct_support_ids": counts["distinct_support_ids"],
            "distinct_issuers": counts["distinct_issuers"],
            "support_nodes": counts["support_nodes"],
            "contradict_nodes": counts["contradict_nodes"],
            "independent_roots": roots["independent_roots"],
            "root_ids": sorted(roots["root_ids"] or []),
            "contradictions": contradictions,
            "duplicate_groups": duplicate_groups,
            "unsupported_claims": unsupported,
            "citation_cycles": cycles,
            "unresolved_citations": unresolved,
            "citation_chains": chains,
        }

    def _citation_chains(self, request_id: str) -> dict[str, list[str]]:
        """Longest CITES chain per supporting evidence item (graph paths)."""
        rows = self.conn.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS]-(e:Evidence)
            MATCH path = (e)-[:CITES*0..8]->(t:Evidence)
            RETURN e.evidence_id AS start_id,
                   [n IN nodes(path) | n.evidence_id] AS chain,
                   length(path) AS depth
            ORDER BY depth DESC
            """, {"pid": request_id})
        best: dict[str, list[str]] = {}
        for r in rows:
            if r["start_id"] not in best:
                best[r["start_id"]] = list(r["chain"])
        return best

    # ------------------------------------------------------------------
    # Policy + decision persistence
    # ------------------------------------------------------------------
    def _decide(self, request_id: str) -> DecisionResult:
        m = self.analyze(request_id)
        pol = self.policy
        block: list[str] = []
        review: list[str] = []
        notes: list[str] = []

        if m["amount_cents"] > m["budget_cents"]:
            block.append("OVER_BUDGET")
        for g in m["duplicate_groups"]:
            if g["conflicting"]:
                block.append("CONFLICTING_EVIDENCE_ID")
            else:
                notes.append(
                    f"DUPLICATE_EVIDENCE_DEDUPED:{g['evidence_id']}"
                    f"x{g['submissions']}")

        if m["distinct_support_ids"] < pol.min_distinct_evidence:
            review.append("INSUFFICIENT_EVIDENCE")
        if m["independent_roots"] < pol.min_independent_roots:
            review.append("INSUFFICIENT_INDEPENDENT_ROOTS")
        if m["distinct_issuers"] < pol.min_distinct_issuers:
            review.append("INSUFFICIENT_ISSUER_DIVERSITY")
        if m["contradictions"]:
            review.append("EVIDENCE_CONTRADICTION")
        if m["unsupported_claims"]:
            review.append("UNSUPPORTED_CLAIM")
        if m["unresolved_citations"]:
            review.append("UNRESOLVED_CITATION")
        if m["citation_cycles"]:
            review.append("CITATION_CYCLE")
        if (m["amount_cents"] > pol.owner_approval_above_cents
                and not m["owner_approved"]):
            review.append("OWNER_APPROVAL_REQUIRED")

        if block:
            outcome, reasons = "BLOCK", sorted(set(block + review))
        elif review:
            outcome, reasons = "REVIEW", sorted(set(review))
        else:
            outcome, reasons = "ALLOW", []

        decision_id = f"dec-{uuid.uuid4().hex[:12]}"
        decided_at = _dt.datetime.now(_dt.timezone.utc).isoformat()
        self.conn.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})
            OPTIONAL MATCH (p)-[:DECIDED_AS]->(old:Decision)
            WHERE NOT EXISTS { MATCH (old)-[:SUPERSEDED_BY]->(:Decision) }
            CREATE (d:Decision {id: $did, outcome: $outcome,
                                reasons: $reasons, decided_at: $at})
            CREATE (p)-[:DECIDED_AS]->(d)
            FOREACH (o IN CASE WHEN old IS NULL THEN [] ELSE [old] END |
                CREATE (o)-[:SUPERSEDED_BY]->(d))
            WITH d
            MATCH (p:PaymentRequest {id: $pid})-[:ASSERTS]->(cl:Claim)
                  <-[:SUPPORTS|CONTRADICTS]-(e:Evidence)
            CREATE (d)-[:BASED_ON]->(e)
            """,
            {"pid": request_id, "did": decision_id, "outcome": outcome,
             "reasons": reasons, "at": decided_at},
        )
        audit = self.audit_trail(request_id)
        return DecisionResult(request_id, outcome, reasons, notes, m, audit)

    def approve(self, request_id: str, owner: str) -> DecisionResult:
        """Record owner approval in the graph and re-adjudicate.

        The previous Decision stays in the graph, linked by
        SUPERSEDED_BY, so the audit trail shows the full history.
        """
        self.conn.execute(
            """
            MATCH (o:Owner {id: $owner}), (p:PaymentRequest {id: $pid})
            SET p.owner_approved = true
            MERGE (o)-[:APPROVED]->(p)
            """,
            {"owner": owner, "pid": request_id},
        )
        return self._decide(request_id)

    # ------------------------------------------------------------------
    # Audit
    # ------------------------------------------------------------------
    def audit_trail(self, request_id: str) -> dict:
        rows = [dict(r) for r in self.conn.execute(
            """
            MATCH (a:Agent)-[:SUBMITTED]->(p:PaymentRequest {id: $pid})
                  -[:DECIDED_AS]->(d:Decision)
            WHERE NOT EXISTS { MATCH (d)-[:SUPERSEDED_BY]->(:Decision) }
            OPTIONAL MATCH (d)-[:BASED_ON]->(e:Evidence)
            RETURN a.id AS agent_id, d.id AS decision_id,
                   d.outcome AS outcome, d.reasons AS reasons,
                   d.decided_at AS decided_at,
                   collect(DISTINCT e.evidence_id) AS based_on
            """, {"pid": request_id})]
        history = [dict(r) for r in self.conn.execute(
            """
            MATCH (p:PaymentRequest {id: $pid})-[:DECIDED_AS]->(d:Decision)
            RETURN d.id AS decision_id, d.outcome AS outcome,
                   d.reasons AS reasons, d.decided_at AS decided_at
            ORDER BY d.decided_at
            """, {"pid": request_id})]
        head = rows[0] if rows else {}
        return {
            "agent_id": head.get("agent_id"),
            "decision_id": head.get("decision_id"),
            "outcome": head.get("outcome"),
            "reasons": head.get("reasons") or [],
            "decided_at": head.get("decided_at"),
            "based_on_evidence_ids": sorted(
                x for x in (head.get("based_on") or []) if x),
            "decision_history": history,
        }

    def graph_stats(self) -> dict:
        row = self.conn.execute(
            """
            MATCH (n) WITH count(n) AS nodes
            MATCH ()-[r]->() RETURN nodes, count(r) AS relationships
            """).single()
        labels = [dict(r) for r in self.conn.execute(
            "MATCH (n) RETURN labels(n)[0] AS label, count(n) AS n "
            "ORDER BY label")]
        return {"nodes": row["nodes"], "relationships": row["relationships"],
                "by_label": labels}
