#!/usr/bin/env bash
# Local only. The package is built from this checkout, never downloaded.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
pkg=${1:?supply the directory printed by make --silent package-linux}
pkg=$(realpath -- "$pkg")
unset LD_LIBRARY_PATH
(cd "$pkg" && sha256sum -c SHA256SUMS)
export CONCLAVED_BIN="$pkg/conclaved" CONCLAVE_DEMO_BIN="$pkg/conclave-demo"
revision=$("$CONCLAVED_BIN" version --long --output json | jq -er .commit)
[[ $revision == "$(git rev-parse HEAD)" ]] || { echo "Rebuild the package at HEAD" >&2; exit 1; }
export LOCALNET4_BASE
workspace=$(mktemp -d)
LOCALNET4_BASE="$workspace/validators"
echo "Private test homes and logs in $LOCALNET4_BASE"
log="$workspace/rehearsal.log"
# Keep the log outside BASE during initialization. Refuse accidental reuse.
( set -o noclobber; : > "$log" )
RUN_E2E=1 RUN_DRILL=1 bash scripts/localnet4.sh 2>&1 | tee "$log"
mv -- "$log" "$LOCALNET4_BASE/rehearsal.log"
bash scripts/rehearsal_report.sh "$LOCALNET4_BASE" "$pkg"
