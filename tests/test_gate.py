"""Tests for EvidenceGraph Gate. Run: python -m pytest -q"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from evidence_gate import EvidenceGate
from evidence_gate.models import ClaimInput, EvidenceInput, PaymentRequestInput
from evidence_gate.scenarios import (
    SCENARIOS,
    allow_clean_invoice,
    review_needs_owner_approval,
)


def make_request(**overrides) -> PaymentRequestInput:
    base = dict(
        id="req-test",
        agent_id="agent-1",
        agent_name="TestBot",
        owner="owner-1",
        amount_cents=1_000,
        budget_cents=10_000,
        payee="vendor",
        purpose="test payment",
        owner_approved=True,
        claims=[ClaimInput("c1", "claim one")],
        evidence=[
            EvidenceInput("EV-A", "issuer-a", "statement a", "c1"),
            EvidenceInput("EV-B", "issuer-b", "statement b", "c1"),
        ],
    )
    base.update(overrides)
    return PaymentRequestInput(**base)


def decide(req: PaymentRequestInput):
    with EvidenceGate(":memory:") as gate:
        return gate.submit(req)


# -- scenario pack ------------------------------------------------------

def test_all_scenarios_match_expected_outcome():
    with EvidenceGate(":memory:") as gate:
        for name, factory, expected in SCENARIOS:
            result = gate.submit(factory())
            assert result.outcome == expected, (
                f"{name}: got {result.outcome} {result.reasons}")


def test_allow_scenario_metrics():
    result = decide(allow_clean_invoice())
    assert result.outcome == "ALLOW"
    assert result.reasons == []
    assert result.metrics["distinct_support_ids"] == 3
    assert result.metrics["distinct_issuers"] == 3
    # EV-TRACK-99 cites EV-INV-7781, but they support *different* claims,
    # so the citation does not make EV-TRACK-99 a mere echo for its own
    # claim: all three items are independent roots.
    assert result.metrics["independent_roots"] == 3
    assert result.metrics["citation_chains"]["EV-TRACK-99"] == [
        "EV-TRACK-99", "EV-INV-7781"]


# -- individual policy rules --------------------------------------------

def test_over_budget_blocks_even_with_clean_evidence():
    result = decide(make_request(amount_cents=10_001))
    assert result.outcome == "BLOCK"
    assert "OVER_BUDGET" in result.reasons


def test_amount_equal_to_budget_is_allowed():
    result = decide(make_request(amount_cents=10_000))
    assert result.outcome == "ALLOW"


def test_conflicting_duplicate_evidence_id_blocks():
    req = make_request(evidence=[
        EvidenceInput("EV-A", "issuer-a", "total 10.00", "c1"),
        EvidenceInput("EV-A", "issuer-a", "total 99.00", "c1"),
        EvidenceInput("EV-B", "issuer-b", "statement b", "c1"),
    ])
    result = decide(req)
    assert result.outcome == "BLOCK"
    assert "CONFLICTING_EVIDENCE_ID" in result.reasons


def test_identical_duplicate_is_deduped_not_blocked():
    ev = EvidenceInput("EV-A", "issuer-a", "statement a", "c1")
    req = make_request(evidence=[
        ev, ev,
        EvidenceInput("EV-B", "issuer-b", "statement b", "c1"),
    ])
    result = decide(req)
    assert result.outcome == "ALLOW"
    assert any(n.startswith("DUPLICATE_EVIDENCE_DEDUPED")
               for n in result.notes)
    assert result.metrics["distinct_support_ids"] == 2
    assert result.metrics["support_nodes"] == 3


def test_evidence_padding_cannot_fake_corroboration():
    ev = EvidenceInput("EV-A", "issuer-a", "statement a", "c1")
    result = decide(make_request(evidence=[ev, ev, ev, ev]))
    assert result.outcome == "REVIEW"
    assert "INSUFFICIENT_EVIDENCE" in result.reasons
    assert result.metrics["distinct_support_ids"] == 1


def test_contradiction_forces_review():
    req = make_request(evidence=[
        EvidenceInput("EV-A", "issuer-a", "delivered", "c1"),
        EvidenceInput("EV-B", "issuer-b", "confirmed", "c1"),
        EvidenceInput("EV-X", "issuer-c", "not delivered", "c1",
                      stance="contradicts"),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "EVIDENCE_CONTRADICTION" in result.reasons
    assert result.metrics["contradictions"][0]["claim_id"] == "c1"


def test_citation_echo_chamber_has_one_root():
    # B and C only cite A: three items, one independent root.
    req = make_request(evidence=[
        EvidenceInput("EV-A", "issuer-a", "root statement", "c1"),
        EvidenceInput("EV-B", "issuer-b", "per EV-A, true", "c1",
                      cites=["EV-A"]),
        EvidenceInput("EV-C", "issuer-c", "per EV-A, agreed", "c1",
                      cites=["EV-A"]),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "INSUFFICIENT_INDEPENDENT_ROOTS" in result.reasons
    assert result.metrics["independent_roots"] == 1
    assert result.metrics["distinct_support_ids"] == 3


def test_single_issuer_forces_review():
    req = make_request(evidence=[
        EvidenceInput("EV-A", "same-issuer", "statement a", "c1"),
        EvidenceInput("EV-B", "same-issuer", "statement b", "c1"),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "INSUFFICIENT_ISSUER_DIVERSITY" in result.reasons


def test_unsupported_claim_forces_review():
    req = make_request(claims=[
        ClaimInput("c1", "claim one"),
        ClaimInput("c2", "claim with no evidence"),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "UNSUPPORTED_CLAIM" in result.reasons
    assert result.metrics["unsupported_claims"] == ["c2"]


def test_unresolved_citation_forces_review():
    req = make_request(evidence=[
        EvidenceInput("EV-A", "issuer-a", "see EV-GHOST", "c1",
                      cites=["EV-GHOST"]),
        EvidenceInput("EV-B", "issuer-b", "statement b", "c1"),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "UNRESOLVED_CITATION" in result.reasons
    assert result.metrics["unresolved_citations"][0]["missing_id"] == "EV-GHOST"


def test_citation_cycle_forces_review():
    req = make_request(evidence=[
        EvidenceInput("EV-A", "issuer-a", "per EV-B", "c1", cites=["EV-B"]),
        EvidenceInput("EV-B", "issuer-b", "per EV-A", "c1", cites=["EV-A"]),
        EvidenceInput("EV-C", "issuer-c", "statement c", "c1"),
    ])
    result = decide(req)
    assert result.outcome == "REVIEW"
    assert "CITATION_CYCLE" in result.reasons


def test_owner_approval_flow_supersedes_decision():
    with EvidenceGate(":memory:") as gate:
        req = review_needs_owner_approval()
        first = gate.submit(req)
        assert first.outcome == "REVIEW"
        assert "OWNER_APPROVAL_REQUIRED" in first.reasons

        second = gate.approve(req.id, owner=req.owner)
        assert second.outcome == "ALLOW"
        history = second.audit["decision_history"]
        assert [h["outcome"] for h in history] == ["REVIEW", "ALLOW"]
        # audit trail points at the current decision only
        assert second.audit["decision_id"] == history[-1]["decision_id"]


def test_small_amount_needs_no_owner_approval():
    result = decide(make_request(amount_cents=4_999, owner_approved=False))
    assert result.outcome == "ALLOW"


# -- audit + persistence --------------------------------------------------

def test_audit_trail_lists_based_on_evidence():
    result = decide(allow_clean_invoice())
    assert result.audit["agent_id"] == "agent-procure-1"
    assert result.audit["based_on_evidence_ids"] == [
        "EV-BANK-441", "EV-INV-7781", "EV-TRACK-99"]


def test_persistence_across_reopen(tmp_path):
    db = str(tmp_path / "gate.rl")
    with EvidenceGate(db) as gate:
        gate.submit(allow_clean_invoice())
    with EvidenceGate(db) as gate:
        trail = gate.audit_trail("req-allow-001")
        assert trail["outcome"] == "ALLOW"
        stats = gate.graph_stats()
        assert stats["nodes"] > 0 and stats["relationships"] > 0


def test_block_reasons_include_review_reasons_too():
    # Over budget AND contradicted: BLOCK, but the contradiction is
    # still reported so a human sees every problem at once.
    req = make_request(
        amount_cents=99_999,
        evidence=[
            EvidenceInput("EV-A", "issuer-a", "delivered", "c1"),
            EvidenceInput("EV-B", "issuer-b", "confirmed", "c1"),
            EvidenceInput("EV-X", "issuer-c", "not delivered", "c1",
                          stance="contradicts"),
        ],
    )
    result = decide(req)
    assert result.outcome == "BLOCK"
    assert "OVER_BUDGET" in result.reasons
    assert "EVIDENCE_CONTRADICTION" in result.reasons
