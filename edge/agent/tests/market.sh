# Sourced by localnet.sh --market. Publish identities, never price files.
register_provider() {
    local name=$1 port=$2 amount=$3 account document sigil pid
    account=$(address "$name")
    echo "$amount" >"$work/$name.price"
    jq -nc --arg provider "$name" '{provider:$provider, observations:24}' >"$work/$name.json"
    document=$(conclave-provider --identity "$work/$name.key" init \
        --payee "$account" --service weather.daily --port "$port")
    sigil=$(run_tx "$name" sigil register-sigil \
        --did-doc-hash "$(jq -r .hash <<<"$document")" --metadata-uri "$(jq -r .uri <<<"$document")" |
        jq -er '.events[].attributes[] | select(.key=="sigil_id").value')
    jq -nc --arg id "$sigil" --arg to "$account" --argjson port "$port" --arg report "$name.json" \
        '{sigil:$id, payTo:$to, port:$port, report:$report}' >>"$work/listings.ndjson"
    env -u CONCLAVE_KEY -u CONCLAVED_HOME conclave-provider --identity "$work/$name.key" serve \
        --sigil "$sigil" --agent-public-key "$pub" --price-file "$work/$name.price" --report "$work/$name.json" &
    pid=$!
    providers+=("$pid")
    for i in {1..60}; do
        kill -0 "$pid"
        if [[ $(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$port/quote") == 403 ]]; then return; fi
        sleep 0.3
    done
    return 1
}
register_provider carol 18403 740
register_provider operator 18404 460
jq -s . "$work/listings.ndjson" >"$work/providers.json"
gateway_flags=(--api-port "$API_PORT" --providers "$work/providers.json")
start_gateway 1100
if [[ ${2:-} == --serve ]]; then
    show_client
    echo 'conclave-agent discover weather.daily'
    echo 'Use Ctrl+C here to stop and discard this devnet'
    wait "$gateway"
    return
fi
conclave-agent discover weather.daily | jq -e '.providers|length==2'
conclave-agent quotes weather.daily market-purchase-001 800 >"$work/offers.json"
jq -e '(.offers|map(.amount))==[460,740]' "$work/offers.json"
conclave-agent budget | jq -e '.windowRemaining==3003'
jq '.offers[0]' "$work/offers.json" | conclave-agent accept 461 > "$work/first.json"
jq -e '.report.provider=="operator" and .receipt.amount=="460"' "$work/first.json"
conclave-verify --api-port "$API_PORT" < "$work/first.json" | jq -e '.verified'
if jq '.report.observations=25' "$work/first.json" | conclave-verify --api-port "$API_PORT"; then
    echo "accepted altered report" >&2
    exit 1
fi
kill "$gateway"
wait "$gateway" || true
start_gateway 1100
jq '.offers[0]' "$work/offers.json" | conclave-agent accept 461 > "$work/retry.json"
diff <(jq -S . "$work/first.json") <(jq -S . "$work/retry.json")
conclave-agent budget | jq -e '.windowRemaining==2542'
echo 'PASS Python discovery, private offers, selected purchase and restart'
node typescript/market.ts
CONCLAVE_MARKET=1 python tests/mcp_smoke.py
conclave-agent quotes weather.daily market-mismatch-001 800 | jq -e '.offers[1]' > "$work/mismatch.json"
echo '{"observations":99}' > "$work/carol.json"
if conclave-agent accept 741 < "$work/mismatch.json" 2>"$work/mismatch.log"; then
    echo "accepted changed report" >&2
    exit 1
fi
conclave-agent receipt market-mismatch-001 | jq -e '.status=="mismatch" and .transaction==null'
conclave-agent reputation "$(jq -r .sigil "$work/mismatch.json")" |
    jq -e '.local.verified==1 and .local.mismatched==1 and .local.requiresApproval and (.chain.score|tonumber)==0'
echo 'PASS independent proof verification, signed mismatch and reputation gate'
kill "${providers[0]}"
wait "${providers[0]}" || true
providers=("${providers[1]}")
conclave-agent quotes weather.daily private-offline-001 800 |
  jq -e '(.offers|map(.amount))==[460] and (.unavailable|length)==1'
conclave-agent budget | jq -e '.windowRemaining==1340 and .balance==9999998337'
for name in carol operator; do
    expected=10000000740
    if [[ $name == operator ]]; then expected=10000000920; fi
    conclaved query bank balances "$(address "$name")" "${query[@]}" |
        jq -e --arg n "$expected" 'any(.balances[]; .denom=="uusdc" and .amount==$n)'
done
echo 'PASS provider outage, both merchant balances and fee-inclusive budget'
