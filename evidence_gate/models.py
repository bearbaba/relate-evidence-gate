"""Data models for EvidenceGraph Gate.

The gate adjudicates a payment request made by an AI agent. The agent
asserts one or more claims ("the invoice is genuine", "the goods were
delivered") and attaches evidence. EvidenceGraph Gate stores the whole
case as a graph in Relate (Neo4j's embedded graph database) and derives
its decision from graph queries, not from trusting the agent's summary.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field


def content_hash(statement: str) -> str:
    """Stable hash of an evidence statement.

    Two submissions that reuse the same evidence_id but hash differently
    are treated as a conflicting duplicate (a BLOCK signal).
    """
    return hashlib.sha256(statement.strip().encode("utf-8")).hexdigest()[:16]


@dataclass
class ClaimInput:
    id: str
    text: str


@dataclass
class EvidenceInput:
    """One piece of evidence submitted by the agent.

    ``cites`` lists evidence_ids this item relies on, forming the
    citation chains the gate traces in the graph. ``stance`` is
    ``"supports"`` or ``"contradicts"`` relative to ``claim_id``.
    """

    evidence_id: str
    issuer: str
    statement: str
    claim_id: str
    stance: str = "supports"
    cites: list[str] = field(default_factory=list)

    @property
    def hash(self) -> str:
        return content_hash(self.statement)


@dataclass
class PaymentRequestInput:
    id: str
    agent_id: str
    agent_name: str
    owner: str
    amount_cents: int
    budget_cents: int
    payee: str
    purpose: str
    claims: list[ClaimInput]
    evidence: list[EvidenceInput]
    currency: str = "USD"
    owner_approved: bool = False


@dataclass
class Policy:
    """Deterministic adjudication policy (all amounts in cents)."""

    min_distinct_evidence: int = 2
    min_independent_roots: int = 2
    min_distinct_issuers: int = 2
    # Above this amount a human owner's approval is mandatory.
    owner_approval_above_cents: int = 5_000


@dataclass
class DecisionResult:
    request_id: str
    outcome: str  # ALLOW | REVIEW | BLOCK
    reasons: list[str]
    notes: list[str]
    metrics: dict
    audit: dict

    def to_dict(self) -> dict:
        return {
            "request_id": self.request_id,
            "outcome": self.outcome,
            "reasons": self.reasons,
            "notes": self.notes,
            "metrics": self.metrics,
            "audit": self.audit,
        }
