# Sourced by localnet4.sh only for the disposable four-validator drill.
# Log just the public transition, never the validator config or key material.
observe_epoch() {
  local expected=$1 attempts=$2 report rc attempt
  for ((attempt=1; attempt<=attempts; attempt++)); do
    rc=0
    report=$(python3 -B "$REPO/scripts/epoch_guard.py" --localnet4 2>"$BASE/probe.err") || rc=$?
    if [[ $rc == "$expected" ]]; then
      echo "EPOCH $report"
      EPOCH_REPORT=$report
      return
    fi
    sleep 2
  done
  echo "FAIL: expected epoch guard exit $expected, saw $rc ($report)" >&2
  cat "$BASE/probe.err" >&2
  return 1
}

# Wait for the old process before reusing its home. Never rewind signing
# state, copy keys, or start two signers for one validator.
restart_validator() {
  local mode=$1 pid=${PIDS[3]} status=0
  local -a args=()
  if [[ $mode == enabled ]]; then
    args=(--dkg-daemon --dkg-from val3)
  fi
  kill -TERM "$pid"
  wait "$pid" || status=$?
  unset 'PIDS[3]'
  [[ $status == 0 || $status == 143 ]] || { echo "FAIL: validator exited $status" >&2; return 1; }
  "$BIN" start --home "$(home 3)" --keyring-backend test "${args[@]}" >>"$(home 3)/node.log" 2>&1 &
  PIDS[3]=$!
  echo "${PIDS[*]}" > "$BASE/pids"
  echo "Restarted node3 with DKG $mode"
}

# The header at H+1 commits the state at H. check_agreement looks back two
# heights to allow for peer lag, so let three more blocks commit first.
check_after_transition() {
  local observed height
  observed=$(jq -er .height <<<"$EPOCH_REPORT")
  for _ in {1..40}; do
    height=$("$BIN" status --node "$RPC0" | jq -er .sync_info.latest_block_height)
    if ((height >= observed + 3)); then
      check_agreement
      return
    fi
    sleep 1
  done
  echo "FAIL: chain stopped after epoch transition" >&2
  return 1
}

rotation_drill() {
  local initial degraded
  observe_epoch 0 12
  initial=$EPOCH_REPORT
  restart_validator disabled
  # Four registrations are mandatory. A new round must fail while this
  # validator continues voting but cannot register a DKG key.
  observe_epoch 2 90
  degraded=$EPOCH_REPORT
  jq -e --argjson start "$initial" '
      .state=="degraded" and .epoch >= $start.epoch and .height > $start.height
      and (if .epoch==$start.epoch then .key_sha256==$start.key_sha256 else true end)
  ' <<<"$degraded" >/dev/null
  check_after_transition
  restart_validator enabled
  observe_epoch 0 100
  jq -e --argjson old "$degraded" '
      .state=="active" and .epoch > ($old.epoch+1) and .height > $old.height
      and .key_sha256!=$old.key_sha256 and .members==4 and .threshold==3
  ' <<<"$EPOCH_REPORT" >/dev/null
  check_after_transition
  echo "PASS: missed registration, failed rotation alarm, new shared key and validator recovery"
}
