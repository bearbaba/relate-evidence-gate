"""Tests for the LLM-agent tool interface."""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from evidence_gate import EvidenceGate
from evidence_gate.agent_tool import TOOL_SCHEMA, adjudicate_payment

CALL = {
    "request_id": "req-tool-1",
    "agent_id": "agent-9",
    "owner": "owner-9",
    "amount_cents": 2_500,
    "budget_cents": 10_000,
    "payee": "vendor-x",
    "purpose": "buy API credits",
    "owner_approved": True,
    "claims": [{"id": "credits-needed", "text": "API credit balance is low"}],
    "evidence": [
        {"evidence_id": "EV-BAL-1", "issuer": "billing-api",
         "statement": "credit balance 3.10 USD", "claim_id": "credits-needed"},
        {"evidence_id": "EV-USE-1", "issuer": "usage-meter",
         "statement": "usage 41 USD this week", "claim_id": "credits-needed"},
    ],
}


def test_tool_schema_is_well_formed():
    fn = TOOL_SCHEMA["function"]
    assert fn["name"] == "adjudicate_payment"
    assert "evidence" in fn["parameters"]["required"]


def test_tool_call_allows_clean_payment():
    with EvidenceGate(":memory:") as gate:
        out = adjudicate_payment(gate, CALL)
    assert out["outcome"] == "ALLOW"
    assert out["may_pay"] is True
    assert out["metrics"]["distinct_support_ids"] == 2


def test_tool_call_blocks_over_budget():
    call = dict(CALL, request_id="req-tool-2", amount_cents=50_000)
    with EvidenceGate(":memory:") as gate:
        out = adjudicate_payment(gate, call)
    assert out["outcome"] == "BLOCK"
    assert out["may_pay"] is False
    assert "OVER_BUDGET" in out["reasons"]
