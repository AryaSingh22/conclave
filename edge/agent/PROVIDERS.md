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
jq -e '.offers[0]' "$orders/$id.json" | conclave-agent accept 461
conclave-agent receipt "$id"
conclave-agent budget
```

The provider named `operator` receives 460 and the remaining window falls
from 3,003 to 2,542. Repeat the exact accept command to recover the original
receipt. A different offer under the same paid order ID is rejected.
Ctrl+C in the first terminal stops the gateway, both providers and the
node and removes the temporary chain, keys and ledger. The private quote
file in your second terminal remains under your control.

## Agent interfaces

| Action | Python and TypeScript method | MCP tool |
| --- | --- | --- |
| List approved providers | `discover(service)` | `discover_providers` |
| Collect offers without paying | `quotes(service, id, cap)` | `request_quotes` |
| Pay the selected offer | `accept(offer, cap)` | `accept_quote` |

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
A missing provider record or changed report can prevent redelivery. Keep
the gateway ledger and original report files available during recovery.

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
   wallet. The provider reads its configuration at startup.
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
and uses local HTTP on a trusted machine. It offers no private settlement,
independent delivery proof, dispute handling or provider reputation.

## Repeat the checks

From `edge/agent` run `bash tests/localnet.sh --market` with the interactive
demo stopped. It tests Python checkout across a restart, TypeScript quote
verification, MCP selection of the higher bid, conflicting-order refusal,
one offline provider and both merchant balances. Run the client and gateway tests with
`uv run --locked pytest -q` and `npm test --prefix typescript`.
