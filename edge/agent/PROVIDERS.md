# Compare private offers and buy one report

An agent can discover approved providers by service name, compare their
prices locally and pay one of them under a spending cap. A request for
quotes cannot move funds. The buyer must explicitly accept a signed offer.

## Run the two-provider demo

Use a Linux or WSL checkout with the [agent prerequisites](README.md).
Start at the repository root. This uses a disposable local chain and
mock USDC. It opens two extra loopback ports, 18403 and 18404.

```bash
make build
cd edge/agent
uv sync --locked --python 3.13
npm ci --ignore-scripts --prefix typescript
bash tests/localnet.sh --market --serve
```

In a second terminal in `edge/agent`, paste the activation and export
lines printed by the first. Request offers and save them privately.
An empty list means there is no eligible offer. Check `overLimit` and
`unavailable` before deciding whether to try again.

```bash
umask 077
orders=$(mktemp -d)
id=$(python -c 'import uuid; print(uuid.uuid4())')
conclave-agent discover weather.daily
conclave-agent quotes weather.daily "$id" 800 > "$orders/$id.json"
jq '.offers[] | {service,payTo,amount,fee,expiresAt}' "$orders/$id.json"
```

The demo returns prices of 460 and 740 mock `uusdc`, with a one-unit fee
on either purchase. To spend at most 461 on the cheaper option, run the
following within three minutes.

```bash
jq -e '.offers[0]' "$orders/$id.json" | conclave-agent accept 461 > "$orders/$id.paid.json"
jq '.report' "$orders/$id.paid.json"
conclave-agent receipt "$id"
conclave-agent budget
```

The provider named `operator` receives 460 and the remaining window falls
from 3,003 to 2,542. Repeat the exact accept command to recover the original
receipt. A different offer under the same paid order ID is rejected.
Ctrl+C in the first terminal stops the gateway, both providers and the
node and removes the temporary chain, keys and ledger. The private quote
file in your second terminal remains under your control.

## Verify a delivery

Keep the local chain running. The saved purchase includes the report,
the payment receipt with the signed offer and dispatch, and the buyer’s
signed acknowledgement. Keep the file private. A verifier needs the file
and a trusted local node with transaction indexing. It needs no wallet,
agent key or gateway. The demo node listens on port 1517.

```bash
conclave-verify --api-port 1517 < "$orders/$id.paid.json"
conclave-agent verify_delivery "$id"
sigil=$(jq -r '.offers[0].sigil' "$orders/$id.json")
conclave-agent reputation "$sigil"
```

The first command verifies the export. The second asks the gateway to
check its own stored copy. Both verify the current Sigil document, the
provider’s signatures, the canonical JSON report, the buyer key from the
offer and the transaction on `conclave-dev-1`. The transaction must have
succeeded at the claimed height with the exact transfer, fee and dispatch
commitment. Verification returns `verified: true` on success. An altered
report, missing signature, unavailable record or changed identity prevents
verification. Preserve the original export to avoid changing numeric
values during JSON conversion.

Before the first transfer the provider signs the current report digest,
size and hash of the selected offer. The gateway checks its own copy,
saves the bytes and signed statement with the transaction hash, then
submits payment. Only the dispatch commitment appears in the memo. The
SDK checks the returned bytes and signs an acknowledgement covering that
commitment, transaction hash and height. A lost acknowledgement can leave
a payment settled. Repeat the same offer to finish confirmation.

### Read provider history

Discovery includes a `history` object per provider. The reputation command
returns that history under `local` and the native Sigil record under
`chain`. Local counts apply to this gateway ledger, delegated payer,
Sigil and service. Each order counts once.

| Field | Meaning |
| --- | --- |
| `verified` | A settled order with a valid buyer acknowledgement. |
| `unconfirmed` | Payment settled but an acknowledgement is still missing. |
| `mismatched` | The provider signed a different digest for the same offer. The gateway refused the payment. |
| `requiresApproval` | A signed mismatch requires operator approval until a later order is confirmed. Normal amount limits still apply. |

An outage, invalid signature or stale gateway copy gives no reputation
penalty. A mismatch is final for that order. Resolve the discrepancy,
obtain a fresh offer and use the operator approval process below. Direct
bank sends do not change the native score or its settlement and dispute
counts. The gateway keeps local history separate from those chain events.

## Agent interfaces

| Action | Python and TypeScript method | MCP tool |
| --- | --- | --- |
| List approved providers | `discover(service)` | `discover_providers` |
| Collect offers without paying | `quotes(service, id, cap)` | `request_quotes` |
| Pay and acknowledge the report | `accept(offer, cap)` | `accept_quote` |
| Inspect provider history | `reputation(sigil)` | `provider_reputation` |
| Recheck the purchase | `verify_delivery(id)` or `verifyDelivery(id)` | `verify_delivery` |

Use `Agent.from_env()` in Python or `Agent.fromEnv()` in Node.js. Await
TypeScript methods. The MCP request takes `service`, `request_id` and
`max_total`. Acceptance takes the complete `offer` object and `max_total`.
Keep the agent's private key in the host process. Provide a fresh random
order ID for each purchase and save the selected offer before paying.

Both SDKs filter on the lower of the requested and configured caps,
including the fee. Offers sort by amount and then Sigil ID. Each provider
has the same one-unit fee. An invalid, stale or unreachable provider is
reported separately. Discovery can report unavailable Sigils even when
their service is unknown. A caller can choose any eligible offer. The
gateway repeats the checks against the provider record, its local report,
the gateway's automatic limit and the current delegated budget. Use the
[existing operator approval command](README.md#operator-controls) if the
order needs approval. Approval cannot extend a quote's expiry.

### Retry rules

Keep the original signed offer and order ID. A fresh round of quotes
generates new reply keys and signatures, even at the same price. The
gateway binds each order to a single offer. If submission was interrupted,
check the receipt first and retry the original offer. Once the gateway has
saved a transaction hash, an expired offer can only reconcile that hash.
A new charge requires a live signature. If an unpaid approval expires,
confirm there is no submitted transaction before starting a new order.
New orders with a transaction hash use the saved report even if the
quote service is offline. Keep the gateway ledger, buyer key and provider
configuration available. A missing or changed Sigil can prevent recovery.
Orders from older gateways lack a signed dispatch. Use the original
client for those orders. They earn no delivery credit.

## Register providers

The [working example](tests/market.sh) registers two distinct Sigils. Each
operator starts a separate quote service. It only needs its own identity
file, a price file containing a positive integer, a JSON report and the
authorized buyer's public key. Use private directories for the keys,
prices, order files and database. The public record contains no price.

1. Run `conclave-provider --identity seller.key init --payee ADDRESS --service weather.daily --port 18403`.
   This creates a new mode-0600 file and prints the public document hash
   and data URI. It refuses to overwrite an existing file.
2. As the provider's controller, submit `conclaved tx sigil register-sigil`
   with the returned `--did-doc-hash` and `--metadata-uri`. Save the Sigil
   ID from the committed event. The example uses a fresh controller per
   provider. The public service name is a lowercase ASCII identifier.
3. Run `conclave-provider --identity seller.key serve --sigil ID --agent-public-key HEX --price-file seller.price --report seller.json`.
   Only the public buyer key is used. The quote service needs no chain
   wallet. The provider reads its configuration at startup and
   reads the report again before dispatch.
4. Add the provider to an operator-controlled JSON list. Each entry contains
   a 64-character lowercase hex Sigil ID in `sigil`, its controller address
   in `payTo`, an integer `port` and a `report` path relative to that file.
   The gateway hosts a copy of each sample report. Only use trusted config.
5. Add `--providers providers.json --api-port 1517` to the gateway's
   `serve` arguments, choosing the actual local node API port. The original
   direct checkout remains separately configured. The private quote
   service never publishes its price through the direct checkout.

## Confidentiality boundary

The directory supports 1–16 operator-approved entries. It reads Sigils
from the local node, verifies the current controller and SHA-256 document
commitment, and matches the payee and port against the operator's list.
Enabling this list permits additional payment recipients beyond
`CONCLAVE_PAYEE`, which still pins the direct checkout. Only inline
metadata is parsed. No listing can select an arbitrary URL.
The buyer trusts the gateway for this key directory, wallet and report
delivery. The service and provider identities are public.

Requests and replies are Ed25519-signed JSON padded to 1,024 bytes before
libsodium sealed-box encryption. The buyer generates a separate ephemeral
reply key per provider and verifies that the signed response matches the
inquiry. The relay receives only fixed-size encrypted packets on the quote
route. The buyer never sends its spending cap in the inquiry. The provider
learns the requesting account, order ID and service. The relay can observe
routing and timing. Providers can correlate the shared order ID. A client
or MCP host sees decrypted offers, so keep its logs and transcripts private.

At checkout the buyer signs the selected offer in a Conclave payment
envelope. The gateway learns that offer. The resulting bank transfer
reveals the accounts and amount on chain. A loopback receipt lookup can
also disclose the accepted terms. This demo supplies static JSON reports
and uses local HTTP on a trusted machine. The selected offer travels to
the provider on this connection. The gateway database contains report
copies and signed evidence. Protect it like the exports. The proof checks
the agreed content and acknowledgement. It cannot establish factual
accuracy or prove that a human read the report. The gateway still controls
delivery. There is no escrow, automatic refund or dispute process here.

## Repeat the checks

From `edge/agent` run `bash tests/localnet.sh --market` with the interactive
demo stopped. It tests Python checkout across a restart, TypeScript quote
verification, MCP selection of the higher bid, conflicting-order refusal,
independent verification, report tampering, a signed mismatch, one
offline provider and both merchant balances. Run the client and gateway tests with
`uv run --locked pytest -q` and `npm test --prefix typescript`.
