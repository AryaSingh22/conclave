#!/usr/bin/env bash
# Isolated, disposable mock funds. Never use an existing chain home.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export PATH="$PWD/.venv/bin:$PWD/../../build:$PATH"
export CHAIN_ID=conclave-dev-1 RPC_PORT=28657 P2P_PORT=28656 P2P_HOST=127.0.0.1
export API_PORT=1517 GRPC_PORT=9290 PPROF_PORT=6260 CONCLAVE_PORT=18402
export CONCLAVED_BIN="$(command -v conclaved)"
work=$(mktemp -d)
export CONCLAVED_HOME="$work/node" CONCLAVE_KEY="$work/agent.pem"
providers=()
cleanup() {
    for pid in "${providers[@]}"; do
        kill "$pid" 2>/dev/null || true
        wait "$pid" || true
    done
    if [[ -n ${gateway:-} ]]; then kill "$gateway" 2>/dev/null || true; wait "$gateway" || true; fi
    if [[ -n ${node:-} ]]; then kill "$node" 2>/dev/null || true; wait "$node" || true; fi
    rm -rf -- "$work"
}
trap cleanup EXIT
trap 'exit 130' INT TERM
python - "${1:-}" <<'PY'
import socket, sys
extra = [18403,18404] if sys.argv[1]=="--market" else []
for port in [28657,28656,1517,9290,6260,18402]+extra:
    with socket.socket() as s:
        s.bind(("127.0.0.1",port))
PY
bash ../../scripts/localnet.sh >"$work/node.log" 2>&1 &
node=$!
rpc="http://127.0.0.1:$RPC_PORT"
for i in {1..90}; do
    kill -0 "$node"
    if curl -sf "$rpc/status" | jq -e '.result.sync_info.latest_block_height|tonumber>1' >/dev/null; then break; fi
    sleep 1
done
keys=(--home "$CONCLAVED_HOME" --keyring-backend test)
query=(--node "tcp://127.0.0.1:$RPC_PORT" -o json)
address() { conclaved keys show "$1" -a "${keys[@]}"; }
submit() {
    run_tx alice "$@"
}
run_tx() {
    local signer=$1
    shift
    local hash
    hash=$(conclaved tx "$@" --from "$signer" "${keys[@]}" "${query[@]}" --chain-id "$CHAIN_ID" -y |
      jq -er 'select(.code==0)|.txhash')
    for i in {1..30}; do
        if conclaved query tx "$hash" "${query[@]}" >"$work/committed.json" 2>/dev/null; then
            jq -e 'if .code==0 then . else error(.raw_log) end' "$work/committed.json"
            return
        fi
        sleep 0.5
    done
    echo "Setup transaction did not commit successfully" >&2
    return 1
}
unset CONCLAVE_CHANNEL CONCLAVE_UNITS CONCLAVE_MARKET
export CONCLAVE_MAX_TOTAL=1200
CONCLAVE_PAYER=$(address bob)
CONCLAVE_PAYEE=$(address carol)
export CONCLAVE_PAYER CONCLAVE_PAYEE
sigil=$(submit sigil register-sigil --did-doc-hash "$(printf 'aa%.0s' {1..32})" |
    jq -er '.events[].attributes[] | select(.key=="sigil_id").value')
terms=$(jq -nc --arg s "$sigil" --arg g "$CONCLAVE_PAYER" '{
    sigil_id:$s, grantee_addr:$g, allowed_msg_types:["/cosmos.bank.v1beta1.MsgSend"],
    spend_ceiling_per_tx:[{denom:"uusdc",amount:"1200"}],
    spend_ceiling_window:[{denom:"uusdc",amount:"3003"}],
    window_blocks:"1000", expiry_height:"2000", fee_denoms:["uusdc"]}')
submit mandate issue-mandate --terms "$terms" >/dev/null
pub=$(conclave-agent keygen "$CONCLAVE_KEY")
echo '{"sample":"devnet","observations":24}' > "$work/report.json"
price=1000
gateway_flags=()
start_gateway() {
    env -u CONCLAVE_KEY conclave-gateway --db "$work/payments.sqlite" serve \
        --port "$CONCLAVE_PORT" --rpc-port "$RPC_PORT" --home "$CONCLAVED_HOME" \
        --payer "$CONCLAVE_PAYER" --payee "$CONCLAVE_PAYEE" --agent-public-key "$pub" \
        --price "$price" --auto-limit "$1" "${gateway_flags[@]}" --report "$work/report.json" &
    gateway=$!
    for i in {1..60}; do
        kill -0 "$gateway"
        if [[ $(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$CONCLAVE_PORT/v1/report") == 402 ]]; then return; fi
        sleep 0.3
    done
    return 1
}
show_client() {
    echo "In a second terminal in edge/agent run the following commands"
    printf 'source .venv/bin/activate\n'
    for name in CONCLAVE_PORT CONCLAVE_PAYER CONCLAVE_PAYEE CONCLAVE_MAX_TOTAL CONCLAVE_KEY; do
        printf 'export %s=%q\n' "$name" "${!name}"
    done
    echo "conclave-agent budget"
}
if [[ ${1:-} == --market ]]; then
    source tests/market.sh
    exit
fi
if [[ ${1:-} == --meter ]]; then
    source tests/meter.sh
    exit
fi
if [[ ${1:-} == --serve ]]; then
    start_gateway 1100
    show_client
    echo "Use Ctrl+C here to stop and discard this devnet"
    wait "$gateway"
    exit
fi
start_gateway 999
id=python-purchase-001
conclave-agent budget | jq -e '.windowRemaining==3003 and .balance==10000000000'
if conclave-agent buy "$id" 1001 2>"$work/blocked.log"; then
    echo "Operator approval bypassed" >&2
    exit 1
fi
conclave-agent receipt "$id" | jq -e '.status=="approval_required" and .transaction==null'
conclave-gateway --db "$work/payments.sqlite" approve "$id" 1001 "$CONCLAVE_PAYEE"
conclave-agent buy "$id" 1001 > "$work/first.json"
jq -e '.report.observations==24 and .receipt.success' "$work/first.json"
kill "$gateway"
wait "$gateway" || true
start_gateway 1100
conclave-agent buy "$id" 1001 > "$work/retry.json"
diff <(jq -S . "$work/first.json") <(jq -S . "$work/retry.json")
conclave-agent budget | jq -e '.windowRemaining==2002 and .balance==9999998999'
echo 'PASS operator approval, Python purchase and restart replay'
node typescript/smoke.ts
python tests/mcp_smoke.py
balance() {
    conclaved query bank balances "$1" "${query[@]}" |
        jq -er '.balances[]|select(.denom=="uusdc").amount'
}
[[ $(balance "$CONCLAVE_PAYER") == 9999996997 ]]
[[ $(balance "$CONCLAVE_PAYEE") == 10000003000 ]]
echo 'PASS three purchases, 3000 uusdc to merchant, 3 uusdc in fees'
