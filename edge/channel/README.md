# One payment for a batch of agent calls

This devnet example sells a sample JSON report at a fixed price per call.
The agent signs a running total for one provider. The provider saves the
latest voucher, then submits it once. A CosmWasm contract pays the provider
and returns the unused deposit to the payer in the same transaction.

## Try it

Use the Linux or WSL checkout with [agent prerequisites](../agent/README.md)
plus rustup. The channel pins Rust 1.81.0 and its Wasm target. The example
uses a temporary single-validator chain, test keys and mock USDC. Start in
the repository root.

```bash
make build
(cd edge/channel && cargo build --locked --release --target wasm32-unknown-unknown)
cd edge/agent
uv sync --locked --python 3.13
npm ci --ignore-scripts --prefix typescript
bash tests/localnet.sh --meter --serve
```

Wait for local governance to approve the code. In another terminal in
`edge/agent`, paste the activation and export lines printed by the script.
The example deposits 100 `uusdc` for up to ten calls at 10 units each.

```bash
conclave-agent channel
conclave-agent use "$CONCLAVE_CHANNEL" 1 100
conclave-agent use "$CONCLAVE_CHANNEL" 2 100
conclave-agent use "$CONCLAVE_CHANNEL" 2 100
```

Press Enter in the first terminal to settle the two unique calls. The
merchant gets 20, the payer gets 80 back, and the contract balance drops
to zero. The duplicate sequence adds no charge. The script then discards
the network. Finish before height 900. Stopping the disposable demo early
discards its keys and all its data.

### Agent integration

For Python and Node.js, use `Agent.from_env()` or `Agent.fromEnv()` as in
the [SDK guide](../agent/README.md). The two SDKs expose `channel()` and
`use(channel, sequence, limit)`. Pass the three arguments positionally.
For example, `agent.use(channel, 1, 100)` authorizes the first unit in
Python. In TypeScript, use `await agent.use(channel, 1, 100)`. The corresponding stdio MCP tools are
`get_channel()` and `use_channel(channel, sequence, max_total)`. The channel
address comes from the operator. Keep a durable copy with your next sequence.

- Start with 1. Increment once per new report. Serialize calls per channel.
  Retry an interrupted call with the same contract and sequence. A higher
  number authorizes a higher total. A sequence cannot skip a call.
- The limit is **cumulative service spend** in integer `uusdc`. The gateway
  enforces its automatic limit and the clients enforce the lower of their
  configured limit and the call's limit. Funding fees are separate.
- `sequence` records the highest voucher saved by the provider. A returned
  report acknowledges that voucher. Check `closedAtUnits` for the on-chain
  outcome. Null means open, zero means refunded at expiry and a positive
  value means settled. `sealed` means the local provider stopped accepting
  new units. It can still be waiting for settlement.
- The optional `/v1/channel` endpoint uses the Conclave voucher format.
  The original x402 checkout at `/v1/report` remains independent. Buying
  through both endpoints creates separate charges.

## Reproduce the cost comparison

Stop the interactive example first. From `edge/agent` run the following.

```bash
bash tests/localnet.sh --meter
```

The local run on the Phase 3 branch used the same delegated payer, provider,
mock asset, report, eight calls and 10-unit price in both paths. The script
reads gas from committed transactions and checks final balances. One run
on a fresh chain produced the following results.

| Measure | Direct checkout | Prepaid channel |
| --- | ---: | ---: |
| Provider sales in mock uusdc | 80 | 80 |
| On-chain transactions per eight calls | 8 | 3 |
| Total gas used | 966,880 | 485,571 |
| Payer fees in mock uusdc | 8 | 1 |
| Provider fees in uclv | 0 | 2 |
| Payer net debit in mock uusdc | 88 | 81 |
| Payer Mandate window charged in mock uusdc | 88 | 101 |

The channel used **49.8% less gas** in this run. It cost 179,082 gas to
create the channel, 133,177 to fund it and 173,312 to close it. Funding
locked 100 units. Settlement returned 20. The bank refund leaves the
original Mandate window charge intact. Fee amounts are fixed demo settings
in two different assets. Gas savings do not predict a market price.

Two runs produced identical gas totals. The eight direct calls took
17.208 and 18.302 seconds including confirmation. The eight metered
responses took 0.518 and 0.523 seconds with the local REST read path,
after funding and before settlement. The timings have different
completion points. Both gas totals exclude shared network setup,
Sigil registration and Mandate issuance. The channel total also excludes
the one-time code upload governance proposal and vote. One code upload
can serve many channel instances. Short sessions can cost more gas than
direct purchases. Measure your workload before choosing a path.

## Operator lifecycle

[The runnable script](../agent/tests/meter.sh) shows all commands. It uses
the devnet governance process to permit only the merchant to instantiate
the uploaded code. Each channel is a fresh instance without an admin.

1. Bind the payer, session public key, price, capacity, expiry height and
   report SHA-256 at instantiation. The sender becomes the merchant. Use
   a fresh session key on every new network.
2. Run the gateway with `--channel ADDRESS --channel-code PATH_TO_WASM`.
   Add `--api-port PORT` for local REST status reads, otherwise it uses
   the CLI. Check the code checksum, accounts, key, price, report digest,
   empty balance, capacity and expiry before authorizing the deposit.
3. Fund exactly once with a normal bank send from the delegated account.
   A send-only Mandate covers the whole deposit and fee up front. Each
   call verifies the contract state, then records an Ed25519 voucher in
   SQLite before delivering the sample report. No per-call chain write
   occurs. The gateway stops accepting new units ten blocks before expiry.
4. Run `conclave-gateway --db payments.sqlite seal ADDRESS` locally. This
   atomically freezes the sequence and exports the highest signed claim.
   Submit that JSON through `conclaved tx wasm execute` as the merchant
   before expiry. On interruption, check contract state first. Sealing
   again exports the same claim. A closed instance rejects a second payout.
5. If the merchant misses expiry, anyone can execute `{"refund":{}}` at or
   after the expiry height. The full remaining mock USDC goes only to the
   original payer. A transaction is needed to trigger this refund.

The contract verifies the Ed25519 signature over the following ASCII
fields joined literally by pipes. Integers are unsigned decimal without
leading zeroes. The hash is lowercase hexadecimal over the exact JSON
response bytes. The contract accepts at most the funded number of units.

```text
conclave-meter-v1|chain_id|contract|payer|payee|uusdc|price|capacity|expiry_height|sha256|sequence
```

**Limits.** This is unaudited local software. Keep the node, gateway and
ledger on a trusted machine. Protect the session key until the contract
closes. Mandate revocation prevents new delegated funding but cannot
cancel funds already deposited or invalidate signed claims. A submitted
claim is public on chain. This local demo allows signed retries, so use
public sample data only. The merchant can redeem a valid voucher even if delivery fails. Only the merchant can
settle early, and it can choose a lower signed total. Losing its ledger
risks losing payment. Never top up, reuse or send other assets to a channel.
Funds sent after closure or in unsupported assets can be stranded.

## Contract checks

From `edge/channel` run `cargo test --locked`, `cargo fmt --check` and
`cargo clippy --locked --all-targets -- -D warnings`. The Rust tests cover
invalid signatures and terms, insufficient funding, seller authorization,
expiry, split payouts and repeated settlement. The gateway tests also cover
concurrent retries, restart, caps, binding and sealing.
