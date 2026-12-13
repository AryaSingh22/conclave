# Conclave

Conclave is a Layer-1 blockchain whose transaction layer is a consensus-native
sealed-bid exchange for autonomous agents — agents submit Sealed Intents under
Mandates, Sessions convene behind the Veil, and the conclave Concludes
atomically.

**The single source of truth for this repository is [docs/SPEC.md](docs/SPEC.md)
(Conclave Architecture & Build Specification v1.0).** If code and spec
conflict, the spec wins.

## Development status

Conclave is a development network. The [release checklist](docs/READINESS.md)
lists the verified work and the remaining steps before a public testnet.
See [Phase 3](docs/PHASE3_PLAN.md) for the dependency order and
[decisions](docs/DECISIONS.md) for the protocol rationale.

The working tree uses Go 1.26.5, Cosmos SDK v0.53.9, CometBFT v0.38.27,
ibc-go v10.7.0, wasmd v0.60.11 and Block SDK v2.1.5. The SDK family migration
is in progress. Check `go.mod` for the exact build inputs.

Run `make testnet-rehearsal` on an isolated Linux host to check four
local validators through bootstrap, an encrypted swap, a failed key
rotation and recovery. The [runbook](docs/TESTNET_REHEARSAL.md) covers
alerts, evidence and the remaining public launch requirements.

## Try an agent purchase

The [agent quickstart](edge/agent/README.md) starts a disposable devnet and
a local x402 v2 gateway. Use the Python client, TypeScript client or MCP
tools to inspect the spending budget, buy a sample JSON report with mock
USDC and recover its transaction after a retry. Use the supplied
`conclave-exact` adapter. The gateway runs independently of the node build.

Use the [provider discovery demo](edge/agent/PROVIDERS.md) to find
approved services by Sigil, request encrypted offers from two providers
and pay one of them. Discovery and comparison spend no funds. On-chain
payment amounts and recipients remain public. Buyers can
[verify a delivery](edge/agent/PROVIDERS.md#verify-a-delivery) against
their own node and check a provider’s history before buying again.

For repeated purchases, the [metered channel demo](edge/channel/README.md)
locks a fixed budget, signs cumulative usage off chain and pays the
provider in one settlement. Its benchmark compares the same eight calls
with direct payments and checks the unused balance comes back.

## Quickstart on Linux or WSL2

Use the Git checkout in Linux. The Windows browsing mirror is overwritten
when refreshed. Install Go, a C compiler for Wasm, Make, Bash and Python 3.
Add `$(go env GOPATH)/bin` to `PATH`.

```bash
make build                   # build/conclaved
make lint test guards         # local checks used by CI
make inventory-rederive       # requires full Git history
make sim-determinism          # two independent five-seed runs
```

For a fresh development network, review `scripts/localnet.sh` before running
`make install localnet`. The dev chain ID is `conclave-dev-1`, the address
prefix is `conc`, and 1 CLV equals 1,000,000 uclv.

## Repository layout

The application and consensus integration tests live in `app/`. Protocol
modules under `x/` implement Sigils, Mandates, the Veil, Sessions, Escrow,
Receipts and epoch keys. The reference solver lives in `solver/`, the
threshold and proof libraries in `crypto/`, and the CLI programs in `cmd/`.
For a demonstration see [the end-to-end walkthrough](docs/EXIT_DEMO.md).
