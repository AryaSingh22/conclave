# Conclave development and release checklist

This checkout is for local development. The [Phase 3 plan](PHASE3_PLAN.md)
defines the release criteria. The [ledger](../CLAUDE.md) tracks tasks and
[decisions](DECISIONS.md) records design rationale.

## Agent payments roadmap

The product phases below are separate from the protocol task numbers.

| Phase | Deliverable | Status |
| --- | --- | --- |
| 1 | SDK migration for a fresh network and delegated spend enforcement | Review branch, D-104 and D-105 |
| 2 | Python and TypeScript SDKs, MCP tools and x402 client and gateway | [Local reference implementation](../edge/agent/README.md), D-106 |
| 3 | Metered payment channels, batching and cost benchmarks | [Local contract and benchmark](../edge/channel/README.md), D-107 |
| 4 | Provider discovery and confidential quotes | [Local directory, encrypted offers and checkout](../edge/agent/PROVIDERS.md), D-108 |
| 5 | Verifiable delivery and provider reputation | [Signed reports, independent verification and local history](../edge/agent/PROVIDERS.md#verify-a-delivery), D-109 |
| 6 | Independent review, deployment rehearsals and public testnet | Pending |

For example, a delegated account with 500 units left can transfer 450
and pay a 50-unit fee in that same denom. A fee of 51 exceeds the cap.
A completed purchase counts its full reserved price for the current
window. Cancelling an unfilled purchase returns the reservation. Its
already paid fee stays spent. See the [gateway rules](edge/X402_SURFACE.md)
before issuing terms. Use a fresh genesis for these changes.

## What changed in this checkout

| Task | Result | How to verify |
| --- | --- | --- |
| 2.19 | Receipts, escrow links and dispute commitments survive a genesis restart. | `go test -count=1 ./app -run '^TestReceiptGenesis'` |
| F-18 and 3.16 | Explicit TODO owners are checked separately from historical mentions. The 21 missing references are linked in the ledger. | `make inventory-rederive` in a full clone |
| 3.15 | The Go syntax check covers floats and time references in returns, struct fields, signatures, conversions and aliased imports. | `make guards` and `go test ./internal/cmd/determinism` |
| 3.3b, partial | SDK v0.53.9, IBC v10 and wasmd v0.60 now run together. The lane and replay tests cover the extension format and rejection of native and mixed unordered requests. | `make lint test guards sim-determinism` |

## Local verification

Run these checks in the Git checkout to exercise the spending changes.

```bash
go test -count=1 ./x/mandate/... ./x/veil/keeper
go test -count=1 ./app -run 'TestX402SurfaceConformance|TestUnorderedMandateIntersection|TestIBCUSDCVoucherEndToEnd'
```


All 20 packages with tests passed. Go vet, lint, dependency guards, module tidiness
and inventory checks passed. All five simulation seeds matched across two
independent passes. Phase 1 reproduced the D-104 hashes, which differ from D-103. D-105
in the [decision log](DECISIONS.md) records both the results and the
remaining review. The four local validators generated a shared key,
cleared the encrypted swap and agreed on the state before and after it.

### Four-validator rehearsal

On Linux with Go, CGO, jq and patchelf, run the following from the Git root.
The package includes both binaries and the selected shared Wasm library.
Keep the directory together when copying it. It requires a compatible Linux
host and libc. The checksums detect changes during the copy.

```bash
pkg=$(make --silent package-linux)
(cd "$pkg" && sha256sum -c SHA256SUMS)
LOCALNET4_BASE="$(mktemp -d)" CONCLAVED_BIN="$pkg/conclaved" \
  CONCLAVE_DEMO_BIN="$pkg/conclave-demo" RUN_E2E=1 bash scripts/localnet4.sh
```

The manual CI workflow includes this rehearsal. It leaves the test keys on
the ephemeral runner and publishes no artifacts. The commands passed locally
on Linux x86-64. All four validators agreed at heights 54 and 67 in the Phase 1 run.
A hosted run is still due.

Use a fresh directory each time. The script stops its validators on exit
and leaves the test keys and logs there. Keep those keys local. Check for
both VEIL pass messages and four matching hashes before and after the swap.
This rehearsal uses a fresh genesis. The previous database includes a
capability store that the new chain no longer mounts. Do not start this
binary on the previous data directory. A live store migration, the external
relayer demo and cross-version state import remain separate checks.

## Restart procedure

1. Keep the original data directory and export from the updated binary at the
   next block height. Include session, escrow, bank, sigil and the other app
   modules together. The restart tests use the complete app export.
2. Validate the archive and initialize a fresh database. Older exports lack
   receipts. Recover those by exporting again from the original state.
   A live OPTIMISTIC escrow without its commitment cannot be safely restored.
3. Compare both parties' receipt IDs, heights and outcomes. Verify a fresh
   receipt proof against the restarted chain's root. The old proof remains
   specific to the old height and root. A zero-height restart and a live
   binary upgrade require their own rehearsals.

## Next work in dependency order

1. **Complete the platform migration (3.3b).** Review the D-098, D-103 and
   D-104 hash changes, revalidate the cryptographic dependencies and decide
   who maintains Block SDK and the Conclave verifier. Confirm release-family
   support and the live relayer before accepting the migration.
2. **Run the independent review in parallel (3.1, 3.2).** Verify the
   [scope](AUDIT_SCOPE_1.8.md) against the current tree, resolve the
   adopt-or-audit decision and engage external reviewers. Record independent
   circuit review and trusted-setup evidence before mainnet.
3. **Prepare the private rehearsal (3.4–3.7).** Exercise live epoch transitions and fuzz inputs, rehearse a
   version migration, and prove the epoch-zero alert fires. Resolve the
   vesting policy and lint scope decisions (3.13, 3.14).
4. **Before any public deployment (3.8–3.10)** settle economic parameters,
   governance, operating procedures and naming clearance. Require evidence
   of a multi-host rehearsal and hosted CI. Local test results alone cannot
   establish deployment readiness.
5. **Keep design work explicit.** Chambers (3.11) needs a design review
   before cross-chamber settlement. The typed circuit (3.12) depends on the
   setup decision. The remaining Phase 2 follow-ups are 2.8, 2.10, 2.12,
   2.15 and 2.18. See the ledger for their individual acceptance criteria.
