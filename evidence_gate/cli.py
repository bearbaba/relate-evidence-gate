"""Command-line demo for EvidenceGraph Gate.

Runs every sample scenario end-to-end against a real Relate store,
prints the decision receipt for each, writes the full audit trail to
``out/audit-trail.json`` and asserts the expected outcomes (exit code
is non-zero if any scenario decides differently).

Usage:
    python -m evidence_gate.cli              # fresh demo store in out/
    python -m evidence_gate.cli --db :memory:
    python -m evidence_gate.cli --scenario block_duplicate_id
"""

from __future__ import annotations

import argparse
import json
import os
import sys

from .gate import EvidenceGate
from .scenarios import SCENARIOS


def _fmt_cents(cents: int, currency: str = "USD") -> str:
    return f"{cents / 100:,.2f} {currency}"


def run(db_path: str, only: str | None = None, out_dir: str = "out") -> int:
    if db_path != ":memory:" and os.path.exists(db_path):
        os.remove(db_path)
    receipts = []
    failures = []
    with EvidenceGate(db_path) as gate:
        for name, factory, expected in SCENARIOS:
            if only and name != only:
                continue
            req = factory()
            result = gate.submit(req)
            receipts.append(result.to_dict())
            m = result.metrics
            print(f"\n=== {name} ({req.id}) ===")
            print(f"  purpose : {req.purpose}")
            print(f"  amount  : {_fmt_cents(req.amount_cents, req.currency)}"
                  f"  budget: {_fmt_cents(req.budget_cents, req.currency)}"
                  f"  owner_approved: {req.owner_approved}")
            print(f"  graph   : distinct_evidence={m['distinct_support_ids']}"
                  f" independent_roots={m['independent_roots']}"
                  f" issuers={m['distinct_issuers']}"
                  f" contradictions={len(m['contradictions'])}"
                  f" duplicate_groups={len(m['duplicate_groups'])}")
            print(f"  DECISION: {result.outcome}"
                  f"  (expected {expected})"
                  f"  reasons={result.reasons or '-'}")
            for note in result.notes:
                print(f"  note    : {note}")
            for start, chain in m["citation_chains"].items():
                if len(chain) > 1:
                    print(f"  chain   : {' -> '.join(chain)}")
            if result.outcome != expected:
                failures.append(name)

            # Scenario 6 continues: the owner approves in the graph and
            # the gate re-adjudicates, superseding the REVIEW decision.
            if name == "review_needs_owner_approval" and not only:
                approved = gate.approve(req.id, owner=req.owner)
                receipts.append(approved.to_dict())
                print(f"  owner '{req.owner}' approved -> re-adjudicated:"
                      f" {approved.outcome} reasons={approved.reasons or '-'}")
                hist = approved.audit["decision_history"]
                print(f"  decision history: "
                      + " -> ".join(h["outcome"] for h in hist))
                if approved.outcome != "ALLOW":
                    failures.append(name + ":after-approval")

        stats = gate.graph_stats()
        print(f"\nGraph store: {stats['nodes']} nodes,"
              f" {stats['relationships']} relationships")
        print("  by label: " + ", ".join(
            f"{r['label']}={r['n']}" for r in stats["by_label"]))

    os.makedirs(out_dir, exist_ok=True)
    audit_path = os.path.join(out_dir, "audit-trail.json")
    with open(audit_path, "w", encoding="utf-8") as fh:
        json.dump(receipts, fh, indent=2, ensure_ascii=False)
    print(f"Audit trail written to {audit_path}")

    if failures:
        print(f"FAILED scenarios: {failures}", file=sys.stderr)
        return 1
    print("All scenarios decided as expected.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="EvidenceGraph Gate demo")
    parser.add_argument("--db", default=os.path.join("out", "evidence-gate.rl"),
                        help="Relate store path, or :memory: (default: out/evidence-gate.rl)")
    parser.add_argument("--scenario", default=None,
                        help="run only one scenario by name")
    args = parser.parse_args(argv)
    if args.db != ":memory:":
        os.makedirs(os.path.dirname(args.db) or ".", exist_ok=True)
    return run(args.db, only=args.scenario)


if __name__ == "__main__":
    raise SystemExit(main())
