# PortfolioMandateReceipt

Consensus-bound mandate compliance receipts for AI-generated portfolio proposals and rebalance plans on GenLayer (`portfoliomandatereceipt.1`).

Built on the principle that **the AI that picks shouldn't be the one that checks**: a portfolio manager freezes explicit mandate rules on-chain, an authorized proposer AI agent submits a snapshot-pinned allocation proposal, and GenLayer validators independently audit every rule using `gl.nondet.exec_prompt` + `gl.vm.run_nondet` before a compliance receipt can be finalized.

## Scope & Trust Boundaries

- **What it proves**: That a specific proposal snapshot (`snapshot_hash`) and structured allocation claims were independently checked against an immutable mandate (`rules_hash`) under GenLayer consensus, producing a `compliant`, `breach`, or `inconclusive` verdict.
- **Fail-closed verdict derivation**: Top-level `verdict` is deterministically derived from per-rule `rows` inside the equivalence-checked function (`derive_verdict`), preventing a leader from attesting `compliant` alongside a `breach` or `inconclusive` finding.
- **Ambiguity handling**: Missing, contradictory, or malformed evidence fails closed to `inconclusive`, allowing one bounded `supplement_proposal` retry (`attempt = 1 -> 2`) within the 24-hour window.
- **What it does NOT do**: Does not custody funds, execute swaps, verify real-world token prices/liquidity off-chain beyond the submitted evidence, or provide financial/investment advice.

## Contract Methods (`contracts/portfolio_mandate_receipt.py`)

- `create_mandate(label, parent, proposer, rules_json) -> mid`: Manager freezes 1–6 unique mandate rules and binds a `proposer` address (optionally superseding `parent`).
- `submit_proposal(mid, snapshot_hash, items_json, nonce) -> pid`: Designated `proposer` submits a SHA-256-pinned proposal and 1–6 allocation items; validators run `evaluate_bundle` via `gl.vm.run_nondet`.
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

## Live Deployment & Verified Workflow (Studionet 61999)

- **Contract address**: [`0xB63aCEFb8497aFFf1bC24533Cc2e1Daba9Ca07B5`](https://explorer-studio.genlayer.com/address/0xB63aCEFb8497aFFf1bC24533Cc2e1Daba9Ca07B5)
- **Source SHA-256** (LF-normalized, trimmed): `84ec18d9f879cbc81fce495386986a0423d3aa0a77f8cfbc19c1b13d363ed6da`
- **Controlled 5-transaction lifecycle** (`demo.json`, verified via `node scripts/verify.mjs`):
  - `deploy`: `0x2454bae85c3e277c13628298757b1b53a5502caf8aafb075a9e402ca5f0e7cbf`
  - `create_mandate` (`manager` `0xe22d...156b`): `0x263fb1ec397819024a90c29f0260eb7817e917ce52dd46765de2c0e9299b25ab` (`mid`: `e211ea095785b935d391ea92cf41a96b96bb868bed7ca21d93a8c5bb6d434bb7`)
  - `submit_proposal` (`proposer` `0x1ca1...c271`): `0x549462c3de42983acaee57366a861e831bdce9f0ea4d615eb9ebfa4cb4a311b1` (`pid`: `95b96229e0188f87efdb8667fd6fd680547c3b9a34224a540f95e7e4262f4a6d`, `verdict: "compliant"`)
  - `finalize_receipt`: `0xc796d02f21637f33ed98118df1eab3a6b582f38d56b46f3e515c8e121b38b02c`
  - `revoke_mandate` (`manager`): `0x37893306fda69e7a2ec2ab54bf5cb9af8857f20b31230a8a1f5155a49252e243` (receipt retained, `usable(pid) == false`)

```bash
npm ci --ignore-scripts
node scripts/verify.mjs
```
