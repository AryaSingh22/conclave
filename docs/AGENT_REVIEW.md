# Independent review brief for agent payments

**Independent review is pending.** This is an internal scope
update and a list of questions. No audit opinion has been issued.

## Freeze the inputs

The [original scope](AUDIT_SCOPE_1.8.md) describes `5f5feb8`. The agent
implementation at `d19cfd2` and its merge `9234099` have the same Git tree.
The diff from the original baseline touches 185 files under the six
directories below. Review changes under `cmd/` and `go.mod` separately. Include the new operator scripts, workflow, build inputs
and runbook at the handoff commit too. Record the full SHA and tree ID,
tool versions and hashes of the binaries under review.

```bash
git rev-parse HEAD 'HEAD^{tree}'
git status --short
git diff --stat 5f5feb8 d19cfd2 -- crypto x app solver proto edge
git diff --stat 5f5feb8 d19cfd2 -- cmd go.mod go.sum
git diff --stat d19cfd2 HEAD
make inventory-rederive
make guards lint test sim-determinism
make testnet-rehearsal
```

Use a clean, full clone. The first five inventory sections require human
review. They cover Go code and omit the separate Python, TypeScript and
Rust signing and settlement paths. The current Go sweep found eight panic
recovery sites across Veil lifecycle, Mandate ante, Session solution,
Escrow sweep and the proof verifier. Check the failure behavior of each.
Reconcile the results with [protocol plan §3.1](PHASE3_PLAN.md)
and the open findings in [AUDIT.md](AUDIT.md).

## Review questions and evidence

| Area | What the independent reviewer should establish | Entry points and regression evidence |
| --- | --- | --- |
| Veil and Reveal | Revisit the original O1–O4, T1–T4 and L1–L3 obligations. Does the order-before-reveal argument hold for each coalition size below threshold when partial decryptions are published? How do failure, rotation and draining affect the answer? | `crypto/threshold/`, `crypto/reveal/`, `app/dkgdaemon/`, `app/dkgshare/`, `app/vote_extensions_internal_test.go`, `x/epoch/keeper/` |
| Delegated spend | Trace amounts, bonds, sponsorship, fees, reservations, cancellation and failed execution through each layer. Check unordered replay semantics, nested messages and the Wasm boundary. | `app/ante.go`, `app/unordered/`, `app/cvm/`, `x/mandate/ante/`, `x/veil/keeper/budget_test.go`, `app/x402_surface_conformance_test.go` |
| Settlement and escrow | Check that both sides consent to conditions, that fallback and solver paths agree and that the same outcome and receipt survive restart. Review the ZK statement, circuit and verifier separately from the setup process. | `solver/condition/`, `x/session/keeper/condition_binding.go`, `x/escrow/keeper/`, `crypto/zkdelivery/`, `app/receipt_genesis_test.go` |
| Paid agent tools | Check operator identity pins, the private quote boundary, fee-inclusive caps, signature domains and crash recovery before and after broadcast. Compare both SDKs and the MCP surface. | `edge/agent/src/conclave_agent/`, `edge/agent/typescript/index.ts`, `edge/agent/tests/test_payments.py`, `edge/agent/tests/test_quotes.py` |
| Delivery | Check the offer, canonical report bytes, signed dispatch, memo, exact transfer, acknowledgement, persistence and replay as a single flow. Assess trusted-node and current-Sigil assumptions. Buyer history stays local. | `delivery.py`, `history.py`, `gateway.py`, `tests/market.sh` under `edge/agent` |
| Metered payment | Check cumulative authorization, expiry, sealing, settlement and unused balance recovery against the exact deployed contract hash. | `edge/channel/src/lib.rs`, `edge/agent/src/conclave_agent/meter.py`, `edge/agent/tests/meter.sh` |
| Operator controls | Review the genesis settings, custody boundaries, alert loss, restart sequencing, package provenance and the split between test-only and public infrastructure. | [Rehearsal runbook](TESTNET_REHEARSAL.md), `scripts/localnet4.sh`, `scripts/rotation_drill.sh`, `scripts/epoch_guard.py`, `ops/` |

## Decisions and closure

Before an engagement, record whether the maintainers will retain the
current construction for independent analysis or change it first. Carry
the caution in the protocol plan §3.1 into the engagement letter. An
analogy to an existing construction is insufficient to establish the
security of this implementation. Keep circuit review, trusted setup and
the external cryptographic audit as distinct mainnet obligations.

For each finding record the reviewer, revision, severity, affected property,
evidence, remediation owner, fix commit and independent retest verdict.
List exclusions, unresolved risks and the person accountable for accepting
each risk. Reopen affected questions whenever the binary, consensus
parameters, verifier or agent protocol changes. Include only sanitized
evidence. Keep key files, report data and raw node homes private.
