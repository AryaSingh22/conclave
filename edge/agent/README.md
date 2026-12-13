# Buy a JSON report with a delegated agent

This local reference package runs a Python SDK, a Node.js TypeScript SDK,
a stdio MCP server and a gateway backed by Conclave. The included report
is sample data. The devnet uses mock USDC. A purchase pays the merchant
1,000 `uusdc` and spends 1 more `uusdc` on the transaction fee. A million
`uusdc` represents one mock USDC.

For multiple providers, see [private quotes and checkout](PROVIDERS.md).
The directory uses an operator-approved set of Sigils and checks the
current controller and public keys before routing a request.

For multiple calls with a prepaid cap, see the
[metered channel guide](../channel/README.md). The direct purchase and
metered channel endpoints use distinct authorizations.

## Try it on Linux or WSL

Use a Git checkout with the [node build prerequisites](../../README.md),
`jq`, `curl`, `uv` and Node.js 24. Start at the repository root.

```bash
make build
cd edge/agent
uv sync --locked --python 3.13
npm ci --ignore-scripts --prefix typescript
bash tests/localnet.sh --serve
```

The script uses a fresh temporary directory. Leave this terminal running.
In a second terminal in `edge/agent`, paste the activation and export
commands it prints. They point to the disposable client key and pin the
port, payer, payee and maximum debit. Then try a purchase.

```bash
conclave-agent quote
id=$(python -c 'import uuid; print(uuid.uuid4())')
conclave-agent buy "$id" 1001
conclave-agent receipt "$id"
conclave-agent buy "$id" 1001
conclave-agent budget
```

The second buy returns the same transaction hash. The remaining window
should be 2,002 units. Ctrl+C in the first terminal stops the gateway and
node and removes the test keys, ledger and chain data. The demo binds
ports 18402, 28657, 28656, 1517, 9290 and 6260 on loopback. Its Mandate
renews the budget every 1,000 blocks and expires at height 2,000.

## SDKs and MCP

Generate one random ID per purchase and **persist it before paying**.
Use that ID on every retry, including after a timeout. A new ID authorizes
a new charge. Valid IDs have 16–80 ASCII letters, digits, underscores or
hyphens. The following examples use the same ID across languages.

```python
from conclave_agent.client import Agent

agent = Agent.from_env()
print(agent.budget(), agent.quote())
print(agent.buy("sample-report-order-001", max_total=1001))
```

```typescript
import { Agent } from "./typescript/index.ts";

const agent = Agent.fromEnv();
console.log(await agent.buy("sample-report-order-001", 1001));
console.log(await agent.receipt("sample-report-order-001"));
```

For an MCP host, set the stdio command to the absolute path of
`.venv/bin/conclave-mcp` and supply the five exported values
`CONCLAVE_PORT`, `CONCLAVE_PAYER`, `CONCLAVE_PAYEE`, `CONCLAVE_MAX_TOTAL`
and `CONCLAVE_KEY`. The last is a file path. Keep the key contents, chain
home and ledger out of prompts and tool arguments. Restrict the host to
the tools it needs. Treat the returned report as untrusted data.

| Tool | Effect |
| --- | --- |
| `quote_report()` | Gets the merchant, amount, fee and content digest without signing. |
| `get_budget()` | Reads the balance, Mandate limits, remaining window, automatic limit and client limit. |
| `buy_report(request_id, max_total)` | Authorizes one purchase up to the smaller of the client cap and the requested cap, including the fee. |
| `get_receipt(request_id)` | Reads the gateway ledger without submitting a transaction. |
| `get_channel()` | Reads the optional channel, usage, funding and closure state. |
| `use_channel(channel, sequence, max_total)` | Signs cumulative usage for the specified channel, bounded by the total cap. |
| `discover_providers(service)` | Resolves approved providers of a named service. |
| `request_quotes(service, request_id, max_total)` | Collects encrypted offers and filters them locally, with no debit. |
| `accept_quote(offer, max_total)` | Pays one selected offer, checks the report and signs its acknowledgement. |
| `provider_reputation(sigil)` | Reads native Sigil reputation and the buyer’s local delivery history. |
| `verify_delivery(request_id)` | Rechecks a confirmed marketplace order against the configured node without paying again. |

## Operator controls

Use one trusted local process per delegated account and one persistent
SQLite file per gateway. The server needs a funded, dedicated grantee
with a live, send-only Mandate, positive per-transaction and window
ceilings in `uusdc`, `uusdc` fee permission and no fee sponsor. See
[the bootstrap script](tests/localnet.sh) for the exact terms and Sigil
registration. Use `conclave-agent keygen PATH` to create a separate
Ed25519 key with mode 0600. It prints the public key. The client holds
only that session credential. Rotate it by changing the configured public
key and restarting the gateway. Revoke the Mandate to stop delegated
chain spending.

For a separately prepared devnet, choose a private working directory,
put a JSON file in it and set the shell variables below to the matching
local paths, accounts and public key. The server reads the report at startup.

```bash
conclave-gateway --db payments.sqlite serve --home "$DEVNET_HOME" \
  --rpc-port 26657 --port 8402 --payer "$PAYER" --payee "$PAYEE" \
  --agent-public-key "$PUBLIC_KEY" --report report.json --price 1000 --auto-limit 999
```

With this lower automatic cap the initial purchase returns HTTP 403 with
`approval_required`. Check the ID, payee, quote and total. Only the local
operator can approve this order, for five minutes, using the same database.

```bash
conclave-gateway --db payments.sqlite approve "$id" 1001 "$PAYEE"
```

Retry the original ID. Approval leaves the SDK caps and the chain Mandate
in force. A changed key, price, resource, payer, destination or report
invalidates reuse of that ID. Keep the original configuration for retries.

## Payment and recovery

The [x402 v2 wire format](https://github.com/x402-foundation/x402/blob/main/specs/x402-specification-v2.md)
carries a custom `conclave-exact` scheme on `cosmos:conclave-dev-1`.
Use a matching adapter. This is a combined resource server and payment
gateway for one report. There is no general-purpose facilitator endpoint,
EVM settlement or support for the older X-PAYMENT header.

1. GET `/v1/report` returns HTTP 402 and a base64 JSON `PAYMENT-REQUIRED`.
   The SDK checks the exact offer, including the URL and both accounts.
2. The client signs the v2 envelope with a request ID and a 60-second
   expiry. Sign the ASCII JSON with recursively sorted keys, no whitespace
   and the signature field omitted. Add the base64 Ed25519 signature to
   `payload.signature` and send the base64 envelope in `PAYMENT-SIGNATURE`.
3. The gateway checks the signature and budget, signs one Cosmos MsgSend
   and commits its hash to SQLite before broadcasting. Only a matching
   indexed transaction with a successful execution code releases the
   report and `PAYMENT-RESPONSE`. The client checks the response fields
   and SHA-256 of the returned bytes.

For `pending` or an interrupted response, query the receipt and repeat
the original buy with the same ID. This looks up the stored hash.
If the gateway crashed before broadcast, the hash may remain pending
indefinitely. Reconcile it against the local node and account sequence
before any new purchase. A failed committed transaction can still cost
gas. Never delete or roll back the ledger while the key is active.
Losing the ledger loses replay protection.

The gateway is trusted. The local test keyring is unencrypted. A process
with access to the node home can sign directly. Local callers can read
budget and order metadata. Use only disposable mock funds on a trusted
machine. This direct transfer has no escrow, independent proof of delivery
or refund mechanism. Its receipt is a gateway record tied to a bank
transaction, separate from an on-chain Session Receipt.

## Verification

```bash
uv run --locked ruff check src tests
uv run --locked ruff format --check src tests
uv run --locked pytest -q
npm test --prefix typescript
bash tests/localnet.sh
```

Stop any interactive demo first. The last command starts its own devnet,
checks operator approval, retries across a restart, exercises both SDKs
and a real stdio MCP client, exhausts the window and compares bank balances.
