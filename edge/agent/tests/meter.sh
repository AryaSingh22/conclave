# Sourced from localnet.sh --meter, with the disposable home and keys.
price=10
export CONCLAVE_UNITS=8
capacity=$((CONCLAVE_UNITS + 2))
wasm=../channel/target/wasm32-unknown-unknown/release/conclave_meter.wasm
test -f "$wasm"
echo 'Submitting channel code through local governance'
deposit=$(jq -r '.app_state.gov.params.min_deposit[0]|.amount+.denom' "$CONCLAVED_HOME/config/genesis.json")
run_tx carol wasm submit-proposal wasm-store "$wasm" --title 'Meter test' \
    --summary 'Authorize this devnet merchant to instantiate the meter' \
    --instantiate-anyof-addresses "$CONCLAVE_PAYEE" --deposit "$deposit" --gas 60000000 > "$work/proposal.json"
run_tx validator gov vote 1 yes >/dev/null
for i in {1..50}; do
    if conclaved query wasm list-code "${query[@]}" | jq -e '.code_infos|length==1' >/dev/null; then break; fi
    sleep 1
done
conclaved query gov proposal 1 "${query[@]}" | jq -e '.proposal|{status,failed_reason}|select(.status=="PROPOSAL_STATUS_PASSED")'
key64=$(python -c 'import base64,sys;print(base64.b64encode(bytes.fromhex(sys.argv[1])).decode())' "$pub")
sha=$(python -c 'from conclave_agent.protocol import canonical,digest;import json,sys;print(digest(canonical(json.load(open(sys.argv[1])))))' "$work/report.json")
args=$(jq -nc --arg p "$CONCLAVE_PAYER" --arg key "$key64" --arg sha "$sha" --argjson n "$capacity" --argjson price "$price" \
  '{payer:$p,key:$key,capacity:$n,price:$price,sha256:$sha,expires:900}')
run_tx carol wasm instantiate 1 "$args" --no-admin --label metered-reports --fees 1uclv --gas 1000000 >"$work/create.json"
channel=$(conclaved query wasm list-contract-by-code 1 "${query[@]}" | jq -er '.contracts[0]')
export CONCLAVE_CHANNEL="$channel"
channel_flags=(--api-port "$API_PORT" --channel "$channel" --channel-code "$wasm")
# Validate the immutable instance and operator-selected code before the bank transfer.
start_gateway 1100
conclave-agent channel | jq -e --argjson n "$capacity" \
    '.terms.capacity==$n and .balance=="0" and .closedAtUnits==null and .height+100<.terms.expires'
run_tx bob bank send bob "$channel" "$((price * capacity))uusdc" --fees 1uusdc --gas 300000 >"$work/fund.json"
echo 'Channel funded'
settle_channel() {
    local claim
    claim=$(conclave-gateway --db "$work/payments.sqlite" seal "$channel")
    run_tx carol wasm execute "$channel" "$claim" --fees 1uclv --gas 1000000 >"$work/settle.json"
}
if [[ ${2:-} == --serve ]]; then
    show_client
    printf 'export CONCLAVE_CHANNEL=%q\n' "$channel"
    echo 'conclave-agent use "$CONCLAVE_CHANNEL" 1 100'
    echo 'Press Enter here to settle usage and discard the test network'
    read -r
    if conclave-agent channel | jq -e '.sequence > 0' >/dev/null; then
        settle_channel
        conclave-agent channel | jq -e 'select(.balance=="0" and .closedAtUnits==.sequence)'
    fi
    return
fi
python tests/benchmark.py "$RPC_PORT"
kill "$gateway"
wait "$gateway" || true
start_gateway 1100
conclave-agent use "$channel" "$CONCLAVE_UNITS" 100 | jq -e '.cumulative==80'
node typescript/meter.ts
python tests/mcp_smoke.py
settle_channel
conclave-agent channel | jq -e '.closedAtUnits==8 and .balance=="0" and .sealed'
conclave-agent budget | jq -e '.balance==9999999831 and .windowRemaining==2814'
conclaved query bank balances "$CONCLAVE_PAYEE" "${query[@]}" |
    jq -e 'any(.balances[]; .denom=="uusdc" and .amount=="10000000160")'
jq -s 'map(.gas_used|tonumber) as $g | {instantiate:$g[0],fund:$g[1],settle:$g[2],channelGas:($g|add)}' \
    "$work/create.json" "$work/fund.json" "$work/settle.json"
echo 'PASS cumulative settlement, 20 uusdc refund and Mandate accounting'
