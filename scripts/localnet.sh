#!/usr/bin/env bash
# scripts/localnet.sh — init + start a single-node Conclave devnet (SPEC §12).
#
# Genesis per SPEC §12:
#   - 1 validator, self-delegated 1M CLV
#   - test accounts operator, alice, bob, carol, solver1: 10k CLV + 10k mock USDC each
#   - faucet account holding a top-up pool
#   - fast blocks (timeout_commit = 1s), minimum-gas-prices = "0uclv", API + gRPC enabled
set -euo pipefail

# Chain identity, listen ports and pruning are OPTIONAL overrides whose
# defaults are exactly what this script has always used, so every existing
# caller is byte-for-byte unaffected. scripts/exit_demo_ibc.sh (§6b) sets them
# to run a SECOND node (conclave-dev-2) beside the first for the IBC leg.
CHAIN_ID="${CHAIN_ID:-conclave-dev-1}"
DENOM="uclv"
HOME_DIR="${CONCLAVED_HOME:-$HOME/.conclaved}"
MONIKER="${MONIKER:-conclave-dev}"
BIN="${CONCLAVED_BIN:-conclaved}"
KEYRING=(--keyring-backend test)

RPC_PORT="${RPC_PORT:-26657}"
P2P_PORT="${P2P_PORT:-26656}"
GRPC_PORT="${GRPC_PORT:-9090}"
API_PORT="${API_PORT:-1317}"
PPROF_PORT="${PPROF_PORT:-6060}"
# PRUNING is unset by default (the node keeps conclaved's own default). §6b
# sets "nothing": a light-client-driven bridge fetches ICS-23 proofs at the
# heights its client actually holds, and a pruned version cannot serve one.
# That constraint is contract-relevant, not demo plumbing — see docs/EXIT_DEMO.md.
PRUNING="${PRUNING:-}"

# amounts (10^6 uclv = 1 CLV per SPEC §0)
VALIDATOR_SUPPLY="1100000000000${DENOM}"            # 1.1M CLV (1M self-delegation + fee float)
SELF_DELEGATION="1000000000000${DENOM}"             # 1M CLV
ACCOUNT_FUNDS="10000000000${DENOM},10000000000uusdc" # 10k CLV + 10k mock USDC each
FAUCET_FUNDS="1000000000000${DENOM},1000000000000uusdc" # 1M CLV + 1M USDC top-up pool

if ! command -v "$BIN" >/dev/null 2>&1; then
  echo "error: $BIN not found in PATH — run 'make install' first" >&2
  exit 1
fi

if [ -d "$HOME_DIR" ]; then
  echo "Removing existing localnet home at $HOME_DIR"
  rm -rf "$HOME_DIR"
fi

$BIN init "$MONIKER" --chain-id "$CHAIN_ID" --default-denom "$DENOM" --home "$HOME_DIR"

for name in validator operator alice bob carol solver1 faucet; do
  $BIN keys add "$name" "${KEYRING[@]}" --home "$HOME_DIR"
done

$BIN genesis add-genesis-account validator "$VALIDATOR_SUPPLY" "${KEYRING[@]}" --home "$HOME_DIR"
for name in operator alice bob carol solver1; do
  $BIN genesis add-genesis-account "$name" "$ACCOUNT_FUNDS" "${KEYRING[@]}" --home "$HOME_DIR"
done
$BIN genesis add-genesis-account faucet "$FAUCET_FUNDS" "${KEYRING[@]}" --home "$HOME_DIR"

# SPEC §12 pre-registered solver (solver1): its x/session registry record and
# bonded stake are written into genesis below (after genesis.json exists), so the
# demo can exercise the registered-solver path before testing fallback.

$BIN genesis gentx validator "$SELF_DELEGATION" --chain-id "$CHAIN_ID" "${KEYRING[@]}" --home "$HOME_DIR"
$BIN genesis collect-gentxs --home "$HOME_DIR"

GENESIS="$HOME_DIR/config/genesis.json"
TMP="$GENESIS.tmp"

# bank denom metadata: 10^6 uclv = 1 CLV (SPEC §0); mock uusdc (SPEC §3)
jq '.app_state.bank.denom_metadata = [
  {
    "description": "Native staking/gas token of Conclave.",
    "denom_units": [
      { "denom": "uclv", "exponent": 0 },
      { "denom": "clv", "exponent": 6 }
    ],
    "base": "uclv", "display": "clv", "name": "CLV", "symbol": "CLV"
  },
  {
    "description": "Mock USDC settlement asset for the local devnet (SPEC §3).",
    "denom_units": [
      { "denom": "uusdc", "exponent": 0 },
      { "denom": "usdc", "exponent": 6 }
    ],
    "base": "uusdc", "display": "usdc", "name": "Mock USDC", "symbol": "USDC"
  }
]' "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"

# fast dev governance
jq '.app_state.gov.params.voting_period = "30s"
  | .app_state.gov.params.expedited_voting_period = "15s"' "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"

# OPTIONAL session-window widening, default OFF (both unset ⇒ genesis untouched,
# so every existing script keeps the SPEC §6.4 dev defaults of 3/2 blocks).
# scripts/exit_demo.sh sets these: its driver must WIN the auction with a
# conditioned solution, and a 2-block window on a 1s-block node is a race it can
# lose to the in-consensus fallback — which would clear the pair UNCONDITIONED
# and open no escrow. This is demo timing only; no code path changes.
if [ -n "${SESSION_LENGTH_BLOCKS:-}" ]; then
  jq --arg v "$SESSION_LENGTH_BLOCKS" '.app_state.session.params.session_length_blocks = $v' \
    "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"
fi
if [ -n "${SOLUTION_WINDOW_BLOCKS:-}" ]; then
  jq --arg v "$SOLUTION_WINDOW_BLOCKS" '.app_state.session.params.solution_window_blocks = $v' \
    "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"
fi

# Task 1.6: ENABLE vote extensions — the reveal share transport (PHASE1_DESIGN
# §2, AUDIT F-4) requires them. Without this the chain runs but no encrypted
# (epoch_id!=0) intent can ever reveal. enable_height=1 turns them on from the
# first block; the genesis→first-ACTIVE-epoch window still reveals via StubScheme
# (epoch_id==0, the honest plaintext-bootstrap window — D-069).
jq '.consensus.params.abci.vote_extensions_enable_height = "1"' "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"

# fund the x/mandate fee-conversion pool (SPEC §6.2: "the module holds a CLV
# float funded at genesis"). The balance is written directly into bank
# genesis — never via add-genesis-account, which would create a BaseAccount
# at the module address and break GetModuleAccount; x/mandate InitGenesis
# materializes the proper module account before any fee abstraction runs.
FEE_POOL_AMOUNT="1000000000" # 1000 CLV, matching x/mandate DefaultParams fee_pool
MANDATE_ADDR_HEX=$(echo -n "mandate" | sha256sum | cut -c1-40)
MANDATE_ADDR=$($BIN debug addr "$MANDATE_ADDR_HEX" | awk '/Bech32 Acc:/ {print $3}')
jq --arg addr "$MANDATE_ADDR" --arg amt "$FEE_POOL_AMOUNT" --arg denom "$DENOM" '
  .app_state.bank.balances += [{ "address": $addr, "coins": [{ "denom": $denom, "amount": $amt }] }]
  | .app_state.bank.supply = (.app_state.bank.supply | map(
      if .denom == $denom then .amount = ((.amount | tonumber) + ($amt | tonumber) | tostring) else . end
    ))' "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"

# SPEC §12 / §6.4: pre-register solver1 in x/session genesis with the minimum
# bond (100 CLV), and move that bond from solver1's account into the session
# module account (the §6.4 bond custodian / fee pool). Supply-neutral: the bond
# is solver1's own stake, not minted. Direct bank-balance edits (never
# add-genesis-account) keep the session module account a true ModuleAccount,
# exactly as the x/mandate fee pool above; x/session InitGenesis rebuilds the
# solver's unbonding/state indexes from this record.
SOLVER_BOND_AMT="100000000" # 100 CLV = x/session DefaultSolverMinBond
SOLVER1_ADDR=$($BIN keys show solver1 -a "${KEYRING[@]}" --home "$HOME_DIR")
SESSION_ADDR_HEX=$(echo -n "session" | sha256sum | cut -c1-40)
SESSION_ADDR=$($BIN debug addr "$SESSION_ADDR_HEX" | awk '/Bech32 Acc:/ {print $3}')
jq --arg saddr "$SOLVER1_ADDR" --arg maddr "$SESSION_ADDR" --arg bond "$SOLVER_BOND_AMT" --arg denom "$DENOM" '
  .app_state.session.solvers = [{
    "addr": $saddr,
    "bond": [{ "denom": $denom, "amount": $bond }],
    "status": "SOLVER_STATUS_ACTIVE",
    "slashed_count": "0",
    "lifetime_surplus": "0",
    "unbond_height": "0"
  }]
  | .app_state.bank.balances = (.app_state.bank.balances | map(
      if .address == $saddr then
        .coins = (.coins | map(
          if .denom == $denom then .amount = ((.amount | tonumber) - ($bond | tonumber) | tostring) else . end))
      else . end))
  | .app_state.bank.balances += [{ "address": $maddr, "coins": [{ "denom": $denom, "amount": $bond }] }]
' "$GENESIS" > "$TMP" && mv "$TMP" "$GENESIS"

$BIN genesis validate --home "$HOME_DIR"

APP_TOML="$HOME_DIR/config/app.toml"
CONFIG_TOML="$HOME_DIR/config/config.toml"

# SPEC §12: zero min gas price, API + gRPC enabled, 1s blocks
sed -i 's/^minimum-gas-prices = .*/minimum-gas-prices = "0uclv"/' "$APP_TOML"
sed -i '/^\[api\]/,/^\[/ s/^enable = .*/enable = true/' "$APP_TOML"
sed -i '/^\[api\]/,/^\[/ s/^swagger = .*/swagger = true/' "$APP_TOML"
sed -i '/^\[grpc\]/,/^\[/ s/^enable = .*/enable = true/' "$APP_TOML"
sed -i 's/^timeout_commit = .*/timeout_commit = "1s"/' "$CONFIG_TOML"

# listen addresses (defaults reproduce the historical values exactly)
sed -i "/^\[api\]/,/^\[/ s|^address = .*|address = \"tcp://localhost:${API_PORT}\"|" "$APP_TOML"
sed -i "/^\[grpc\]/,/^\[/ s|^address = .*|address = \"localhost:${GRPC_PORT}\"|" "$APP_TOML"
sed -i "s|^laddr = \"tcp://127.0.0.1:26657\"|laddr = \"tcp://127.0.0.1:${RPC_PORT}\"|" "$CONFIG_TOML"
sed -i "s|^laddr = \"tcp://0.0.0.0:26656\"|laddr = \"tcp://${P2P_HOST:-0.0.0.0}:${P2P_PORT}\"|" "$CONFIG_TOML"
sed -i "s|^pprof_laddr = .*|pprof_laddr = \"localhost:${PPROF_PORT}\"|" "$CONFIG_TOML"
if [ -n "$PRUNING" ]; then
  sed -i "s|^pruning = .*|pruning = \"${PRUNING}\"|" "$APP_TOML"
fi

echo
echo "Localnet initialized: chain-id=$CHAIN_ID home=$HOME_DIR"
echo "Starting conclaved..."
exec $BIN start --home "$HOME_DIR"
