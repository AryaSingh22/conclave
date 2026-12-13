#!/usr/bin/env bash
#
# F-1 / D-063 determinism gate.
#
# Runs TestAppStateDeterminism over the committed seed vector TWICE, in two
# independent passes (one process per seed by default), and FAILS (non-zero exit) on:
#   - any SKIP                  (the harness must never skip itself — runSimSeed
#                                converts a sim SKIP to a failure, and we also
#                                guard against the package being skipped wholesale)
#   - any abort / non-zero rc   (invariant break, hard failure, build error)
#   - fewer hashes than seeds   (a seed silently dropped)
#   - any app-hash MISMATCH     within a run (asserted in-test) or ACROSS the two
#                                runs (cross-process reproducibility — checked here)
#
# Not part of `make test`: the simulation is -Enabled-gated (D-057), so this gate
# is invoked explicitly via `make sim-determinism`.
set -uo pipefail

cd "$(dirname "$0")/.."

SEEDS="${CONCLAVE_SIM_SEEDS:-1,2,7,12,42}"
NSEEDS=$(awk -F, '{print NF}' <<<"$SEEDS")

# A full vector retains several in-memory chains. On small WSL instances,
# compile once and start a fresh test process per seed in each pass. Each
# process still compares two complete simulations, with the same test flags.
isolated=${CONCLAVE_SIM_ISOLATE_SEEDS:-1}
if [[ "$isolated" == 1 ]]; then
    tmpdir=$(mktemp -d "$PWD/.sim-test.XXXXXXXX") || exit 1
    trap 'rm -f -- "$tmpdir/app.test"; rmdir -- "$tmpdir"' EXIT
    go test -c -o "$tmpdir/app.test" ./app || exit 1
fi

run_pass() {
    if [[ "$isolated" != 1 ]]; then
        go test -count=1 ./app -run '^TestAppStateDeterminism$' -v -timeout 30m \
            -Enabled -ConclaveSimSeeds="$SEEDS"
        return
    fi
    local seed
    local -a seeds
    IFS=, read -ra seeds <<<"$SEEDS"
    for seed in "${seeds[@]}"; do
        echo "== isolated seed $seed ==" >&3
        (cd app && "$tmpdir/app.test" -test.run '^TestAppStateDeterminism$' \
            -test.v -test.count=1 -test.timeout=30m -Enabled -ConclaveSimSeeds="$seed") || return $?
    done
}

fail() {
	echo "SIM-DETERMINISM FAIL: $1" >&2
	exit 1
}

exec 3>&1
echo "== sim-determinism: $NSEEDS seeds [$SEEDS], two independent passes, isolate=$isolated =="

echo "== pass 1 =="
OUT1="$(run_pass 2>&1)"
RC1=$?
echo "$OUT1"

echo "== pass 2 =="
OUT2="$(run_pass 2>&1)"
RC2=$?
echo "$OUT2"

# A directly invoked test binary returns 137 on SIGKILL. The go test
# wrapper instead reports the signal in its output. Neither supplies a
# complete vector, even if the other pass succeeded.
if [[ "$RC1" == 137 || "$RC2" == 137 ]] || grep -qE "signal: killed|^Killed$" <<<"$OUT1$OUT2"; then
    fail "a test was killed. Check available memory and rerun with CONCLAVE_SIM_ISOLATE_SEEDS=1."
fi
[ "$RC1" -eq 0 ] || fail "pass 1 exited non-zero ($RC1) — abort / hard failure"
[ "$RC2" -eq 0 ] || fail "pass 2 exited non-zero ($RC2) — abort / hard failure"

# A SKIP must never appear (runSimSeed should have turned a sim skip into a
# failure; this also catches the whole package/test being skipped).
if grep -Eq -- '^--- SKIP|^=== SKIP|^ok .*\[no tests to run\]|no tests to run' <<<"$OUT1$OUT2"; then
	fail "a SKIP / no-tests-run appeared — the gate must never skip"
fi

H1="$(grep -oE 'DETERMINISM-HASH seed=[0-9-]+ hash=[0-9A-F]+' <<<"$OUT1" | sort)"
H2="$(grep -oE 'DETERMINISM-HASH seed=[0-9-]+ hash=[0-9A-F]+' <<<"$OUT2" | sort)"

NH1=$(grep -c . <<<"$H1")
[ "$NH1" -eq "$NSEEDS" ] || fail "pass 1 emitted $NH1 hashes, expected $NSEEDS (a seed was skipped/dropped)"

if [ "$H1" != "$H2" ]; then
	echo "--- pass 1 hashes ---"; echo "$H1"
	echo "--- pass 2 hashes ---"; echo "$H2"
	fail "cross-process app-hash MISMATCH between the two invocations"
fi

echo
echo "SIM-DETERMINISM PASS: $NSEEDS seeds byte-identical across independent test processes"
echo "$H1"
