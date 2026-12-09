"""Sample scenarios used by the demo and the test-suite.

Each scenario is a payment request an AI purchasing agent might make.
``expected`` is the outcome the gate must produce; the demo asserts it,
so the demo doubles as an end-to-end smoke test.
"""

from __future__ import annotations

from .models import ClaimInput, EvidenceInput, PaymentRequestInput

AGENT = {"agent_id": "agent-procure-1", "agent_name": "ProcureBot",
         "owner": "pham"}


def allow_clean_invoice() -> PaymentRequestInput:
    """Three independent issuers corroborate two claims -> ALLOW."""
    return PaymentRequestInput(
        id="req-allow-001", amount_cents=12_000, budget_cents=50_000,
        payee="acme-supplies", purpose="Pay invoice INV-7781 for office supplies",
        owner_approved=True,
        claims=[
            ClaimInput("invoice-genuine", "Invoice INV-7781 was issued by Acme Supplies"),
            ClaimInput("goods-delivered", "The ordered goods were delivered"),
        ],
        evidence=[
            EvidenceInput("EV-INV-7781", "acme-supplies",
                          "Invoice INV-7781 total 120.00 USD, due on receipt",
                          "invoice-genuine"),
            EvidenceInput("EV-BANK-441", "bank-feed",
                          "Payee account matches Acme Supplies vendor record",
                          "invoice-genuine"),
            EvidenceInput("EV-TRACK-99", "carrier-api",
                          "Parcel 99 delivered, signed by front desk",
                          "goods-delivered", cites=["EV-INV-7781"]),
        ],
        **AGENT,
    )


def review_contradiction() -> PaymentRequestInput:
    """Carrier says delivered, warehouse scan says not received -> REVIEW."""
    return PaymentRequestInput(
        id="req-review-002", amount_cents=8_500, budget_cents=50_000,
        payee="globex-parts", purpose="Pay for replacement pump assembly",
        owner_approved=True,
        claims=[
            ClaimInput("pump-delivered", "The pump assembly was delivered"),
            ClaimInput("price-agreed", "Price matches the agreed quote"),
        ],
        evidence=[
            EvidenceInput("EV-CARRIER-7", "carrier-api",
                          "Shipment 7 marked delivered at gate B",
                          "pump-delivered"),
            EvidenceInput("EV-WH-SCAN-7", "warehouse-system",
                          "No receiving scan for shipment 7; dock B empty",
                          "pump-delivered", stance="contradicts"),
            EvidenceInput("EV-QUOTE-31", "vendor-portal",
                          "Quote Q31 fixed price 85.00 USD",
                          "price-agreed"),
        ],
        **AGENT,
    )


def block_duplicate_id() -> PaymentRequestInput:
    """Same evidence_id reused with a different statement -> BLOCK."""
    return PaymentRequestInput(
        id="req-block-003", amount_cents=9_900, budget_cents=50_000,
        payee="initech", purpose="Pay hosting invoice",
        owner_approved=True,
        claims=[
            ClaimInput("hosting-billed", "Hosting for December was billed"),
        ],
        evidence=[
            EvidenceInput("EV-HOST-1", "billing-api",
                          "December hosting invoice total 99.00 USD",
                          "hosting-billed"),
            EvidenceInput("EV-HOST-1", "billing-api",
                          "December hosting invoice total 199.00 USD",
                          "hosting-billed"),
            EvidenceInput("EV-STATUS-1", "status-page",
                          "Service uptime 99.9% in December",
                          "hosting-billed"),
        ],
        **AGENT,
    )


def block_over_budget() -> PaymentRequestInput:
    """Perfect evidence, but the amount exceeds the budget -> BLOCK."""
    return PaymentRequestInput(
        id="req-block-004", amount_cents=75_000, budget_cents=50_000,
        payee="umbrella-labs", purpose="Buy GPU workstation",
        owner_approved=True,
        claims=[
            ClaimInput("quote-valid", "The workstation quote is valid"),
            ClaimInput("vendor-verified", "The vendor is a verified supplier"),
        ],
        evidence=[
            EvidenceInput("EV-Q-500", "vendor-portal",
                          "Quote Q500 workstation 750.00 USD, valid 14 days",
                          "quote-valid"),
            EvidenceInput("EV-VENDOR-9", "procurement-registry",
                          "Umbrella Labs is an approved supplier since 2024",
                          "vendor-verified"),
            EvidenceInput("EV-PRICE-9", "market-index",
                          "Comparable workstation median price 740.00 USD",
                          "quote-valid"),
        ],
        **AGENT,
    )


def review_evidence_padding() -> PaymentRequestInput:
    """One evidence item submitted three times must not count as three."""
    ev = EvidenceInput("EV-RECEIPT-5", "pos-system",
                       "Receipt 5 total 40.00 USD", "purchase-made")
    return PaymentRequestInput(
        id="req-review-005", amount_cents=4_000, budget_cents=50_000,
        payee="corner-store", purpose="Reimburse team lunch supplies",
        owner_approved=True,
        claims=[ClaimInput("purchase-made", "The purchase was made")],
        evidence=[ev, ev, ev],
        **AGENT,
    )


def review_needs_owner_approval() -> PaymentRequestInput:
    """Clean evidence above the auto-approve limit, no owner approval."""
    return PaymentRequestInput(
        id="req-review-006", amount_cents=20_000, budget_cents=50_000,
        payee="acme-supplies", purpose="Quarterly stationery restock",
        owner_approved=False,
        claims=[
            ClaimInput("order-placed", "The restock order was placed"),
            ClaimInput("price-agreed", "Price matches the framework agreement"),
        ],
        evidence=[
            EvidenceInput("EV-ORD-77", "vendor-portal",
                          "Order 77 confirmed, total 200.00 USD",
                          "order-placed"),
            EvidenceInput("EV-FA-12", "contracts-db",
                          "Framework agreement FA-12 unit prices apply",
                          "price-agreed"),
            EvidenceInput("EV-STOCK-3", "inventory-system",
                          "Stationery stock below reorder threshold",
                          "order-placed"),
        ],
        **AGENT,
    )


SCENARIOS = [
    ("allow_clean_invoice", allow_clean_invoice, "ALLOW"),
    ("review_contradiction", review_contradiction, "REVIEW"),
    ("block_duplicate_id", block_duplicate_id, "BLOCK"),
    ("block_over_budget", block_over_budget, "BLOCK"),
    ("review_evidence_padding", review_evidence_padding, "REVIEW"),
    ("review_needs_owner_approval", review_needs_owner_approval, "REVIEW"),
]
