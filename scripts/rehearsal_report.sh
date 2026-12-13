#!/usr/bin/env bash
# Only summarize completed local runs. Never export private homes or raw logs.
set -euo pipefail
base=$1
pkg=$2
revision=$("$pkg/conclaved" version --long --output json | jq -er .commit)
log="$base/rehearsal.log"
for pass in 'VEIL-E2E OK' 'VEIL-F4 OK' 'PASS: missed registration' 'LOCALNET4 OK'; do
  grep -q "^$pass" "$log"
done
genesis="$base/node0/config/genesis.json"
for i in 1 2 3; do cmp "$genesis" "$base/node$i/config/genesis.json"; done
jq -e '.chain_id=="conclave-dev-1" and (.app_state.veil.params.max_intents_per_session|tonumber)>0
       and .app_state.epoch.params.min_committee_size==4
       and .consensus.params.abci.vote_extensions_enable_height=="1"' "$genesis" >/dev/null
hash() { sha256sum "$1" | cut -d' ' -f1; }
heights=$(awk '/^all 4 nodes agree on app_hash at height / {print $9}' "$log" | jq -s .)
sed -n 's/^EPOCH //p' "$log" | jq -se --arg revision "$revision" \
  --arg genesis "$(hash "$genesis")" --arg package "$(hash "$pkg/SHA256SUMS")" \
  --argjson heights "$heights" '
  if (map(.state)==["plaintext","active","active","degraded","active"]
      and all(.nodes==4) and .[0].epoch==0 and .[1].epoch==1
      and .[4].epoch>.[3].epoch+1 and .[4].key_sha256!=.[3].key_sha256
      and ($heights|length)==4 and ($heights|unique)==$heights
      and $heights[2]>.[3].height and $heights[3]>.[4].height)
  then {scope:"localnet4",binaryCommit:$revision,genesisSHA256:$genesis,
        packageManifestSHA256:$package,agreementHeights:$heights,
        epochs:map({state,epoch,height,key_sha256}),encryptedSwap:true,earlyRevealRefused:true}
  else error("incomplete drill") end' >"$base/rehearsal.json.tmp"
mv -- "$base/rehearsal.json.tmp" "$base/rehearsal.json"
cat "$base/rehearsal.json"
