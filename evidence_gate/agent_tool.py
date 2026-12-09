"""LLM-agent tool interface for EvidenceGraph Gate.

An autonomous purchasing agent calls ``adjudicate_payment`` *before*
moving money. The tool returns ALLOW / REVIEW / BLOCK with machine
readable reason codes and the graph audit trail, so the agent (and its
human owner) can see exactly which evidence justified the decision.

``TOOL_SCHEMA`` is an OpenAI-style function schema; the same shape maps
directly onto MCP tool definitions and other agent frameworks.
"""

from __future__ import annotations

from .gate import EvidenceGate
from .models import ClaimInput, EvidenceInput, PaymentRequestInput

TOOL_SCHEMA = {
    "type": "function",
    "function": {
        "name": "adjudicate_payment",
        "description": (
            "Check a planned payment against its evidence graph before "
            "paying. Returns ALLOW, REVIEW or BLOCK with reason codes. "
            "Only pay when the outcome is ALLOW."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "request_id": {"type": "string"},
                "agent_id": {"type": "string"},
                "owner": {"type": "string"},
                "amount_cents": {"type": "integer"},
                "budget_cents": {"type": "integer"},
                "payee": {"type": "string"},
                "purpose": {"type": "string"},
                "owner_approved": {"type": "boolean"},
                "claims": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "string"},
                            "text": {"type": "string"},
                        },
                        "required": ["id", "text"],
                    },
                },
                "evidence": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "evidence_id": {"type": "string"},
                            "issuer": {"type": "string"},
                            "statement": {"type": "string"},
                            "claim_id": {"type": "string"},
                            "stance": {
                                "type": "string",
                                "enum": ["supports", "contradicts"],
                            },
                            "cites": {
                                "type": "array",
                                "items": {"type": "string"},
                            },
                        },
                        "required": ["evidence_id", "issuer", "statement",
                                     "claim_id"],
                    },
                },
            },
            "required": ["request_id", "agent_id", "owner", "amount_cents",
                         "budget_cents", "payee", "purpose", "claims",
                         "evidence"],
        },
    },
}


def adjudicate_payment(gate: EvidenceGate, arguments: dict) -> dict:
    """Run one tool call: dict in (as an LLM would emit), receipt out."""
    req = PaymentRequestInput(
        id=arguments["request_id"],
        agent_id=arguments["agent_id"],
        agent_name=arguments.get("agent_name", arguments["agent_id"]),
        owner=arguments["owner"],
        amount_cents=int(arguments["amount_cents"]),
        budget_cents=int(arguments["budget_cents"]),
        payee=arguments["payee"],
        purpose=arguments["purpose"],
        currency=arguments.get("currency", "USD"),
        owner_approved=bool(arguments.get("owner_approved", False)),
        claims=[ClaimInput(c["id"], c["text"]) for c in arguments["claims"]],
        evidence=[
            EvidenceInput(
                evidence_id=e["evidence_id"],
                issuer=e["issuer"],
                statement=e["statement"],
                claim_id=e["claim_id"],
                stance=e.get("stance", "supports"),
                cites=list(e.get("cites", [])),
            )
            for e in arguments["evidence"]
        ],
    )
    result = gate.submit(req)
    return {
        "outcome": result.outcome,
        "may_pay": result.outcome == "ALLOW",
        "reasons": result.reasons,
        "notes": result.notes,
        "metrics": {
            k: result.metrics[k]
            for k in ("distinct_support_ids", "independent_roots",
                      "distinct_issuers", "contradictions",
                      "duplicate_groups", "unsupported_claims",
                      "unresolved_citations", "citation_cycles",
                      "citation_chains")
        },
        "audit": result.audit,
    }
