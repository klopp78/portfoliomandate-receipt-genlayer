# PortfolioMandateReceipt

Consensus-bound mandate compliance receipts for AI-generated portfolio proposals and rebalance plans on GenLayer (`portfoliomandatereceipt.1`).

Built on the principle that **the AI that picks shouldn't be the one that checks**: a portfolio manager freezes explicit mandate rules on-chain, an authorized proposer AI agent submits a snapshot-pinned allocation proposal, and GenLayer validators independently audit every rule using `gl.nondet.exec_prompt` + `gl.eq_principle.strict_eq` before a compliance receipt can be finalized.

## Scope & Trust Boundaries

- **What it proves**: That a specific proposal snapshot (`snapshot_hash`) and structured allocation claims were independently checked against an immutable mandate (`rules_hash`) under GenLayer consensus, producing a `compliant`, `breach`, or `inconclusive` verdict.
- **Fail-closed verdict derivation**: Top-level `verdict` is deterministically derived from per-rule `rows` inside the equivalence-checked function (`derive_verdict`), preventing a leader from attesting `compliant` alongside a `breach` or `inconclusive` finding.
- **Ambiguity handling**: Missing, contradictory, or malformed evidence fails closed to `inconclusive`, allowing one bounded `supplement_proposal` retry (`attempt = 1 -> 2`) within the 24-hour window.
- **What it does NOT do**: Does not custody funds, execute swaps, verify real-world token prices/liquidity off-chain beyond the submitted evidence, or provide financial/investment advice.

## Contract Methods (`contracts/portfolio_mandate_receipt.py`)

- `create_mandate(label, parent, proposer, rules_json) -> mid`: Manager freezes 1–6 unique mandate rules and binds a `proposer` address (optionally superseding `parent`).
- `submit_proposal(mid, snapshot_hash, items_json, nonce) -> pid`: Designated `proposer` submits a SHA-256-pinned proposal and 1–6 allocation items; validators run `evaluate_bundle` via `gl.eq_principle.strict_eq`.
- `supplement_proposal(pid, snapshot_hash, items_json) -> verdict`: Allows one retry if `verdict == "inconclusive"` and before `expires`.
- `finalize_receipt(pid, expected_snapshot) -> receipt_hash`: Manager or proposer mints an immutable compliance receipt when `verdict == "compliant"` and the mandate is still `current`.
- `revoke_mandate(mid) -> mid`: Manager revokes a mandate, disabling `usable(pid)` while preserving historical `receipt(pid)`.
- Views: `version()`, `current(manager, label)`, `mandate(mid)`, `status(mid)`, `proposal(pid)`, `audit(pid)`, `receipt(pid)`, `usable(pid)`, `events(offset)`.

## Local Verification

```bash
pip install -r requirements-test.txt
GENVM_VERSION=v0.6.0-rc19 pytest tests -q
genvm-lint lint contracts/portfolio_mandate_receipt.py
```

## Live Deployment (Studionet 61999)

- Status: Pending deployment & live verification.
