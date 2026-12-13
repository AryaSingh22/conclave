# Local testnet rehearsal and recovery

**Public launch remains on hold.** This drill uses four processes on one
Linux host, test keys, simulated balances and a fresh `conclave-dev-1`
genesis. It does not provision public endpoints. Never reuse this genesis,
the test keyring or a signing home for a public network.

## Observed local result

In the [recorded run](evidence/phase-6-localnet.json), the probe observed
plaintext at height 2 and a shared active key at 57. After a validator
missed registration, epoch 3 failed. The probe observed the previous
key still in use at 96 and a new epoch 4 key at 146. All four nodes
agreed on the state committed by headers 97 and 147. This was a
two-party encrypted swap on one host. The public three-party exercise
remains outstanding.

## Run the drill

Use a clean Git checkout on an isolated Linux or WSL host. Install the
Go toolchain from `go.mod`, CGO, standard Linux build tools, Bash, jq,
patchelf, Python 3.10 or later and GNU coreutils. Leave ports 26656 and
26657 plus increments of 100 free for nodes 0–3. Their gRPC and REST ports
start at 9090 and 1317 and increment by 10. Run one drill at a time.

```bash
make testnet-rehearsal
```

This builds both binaries with the selected Wasm library, checks the
package manifest and binary commit, and uses a new private workspace.
It registers four validators with a threshold of three, enables vote
extensions, sets a finite cap of 25 intents and shortens the windows for
local testing. No funds or remote credentials are required.

1. Look for the plaintext alarm before the first key exists. Wait for
   all four nodes to report epoch 1 active with the same key.
2. Check `VEIL-E2E OK` and `VEIL-F4 OK`. These exercise the encrypted
   swap and the rejection of early decryption with zero or one share.
3. The script stops node 3, waits for it to exit and restarts the same
   home with voting enabled and its key-generation daemon disabled.
   An already registered round may still finish. The next round with
   insufficient registrations must fail and leave the previous key active.
4. Check the degraded alert and matching state hashes. The script then
   restarts the same validator with key generation enabled. It waits
   for a later epoch, a new shared key and matching committed state
   across four validators. The header at height H+1 commits state at H.
5. Require exit code zero and a new `rehearsal.json` in the printed
   directory. It records the binary commit, package and genesis digests,
   transitions, agreement heights and demo results. This is a local
   observation. A reviewer should reproduce it independently.

The processes stop on exit. Preserve the private directory for diagnosis
if needed. Share only the reviewed JSON summary. Node homes contain
consensus keys, local DKG material, test wallets and logs. Never rewind
validator signing state or start a second signer with the same key.
After an interruption, confirm the original processes have exited and
use a fresh run. This exercises same-version restart and catch-up. A live
software upgrade and snapshot rollback require a separate rehearsal.

## Check a running node

Run the probe beside the node. It does not send transactions or alter the
node. For the four-node comparison add `--localnet4`. Set `--chain`,
`--rpc` and `--api` explicitly for other local configurations. The probe
reads the latest committed height common to all selected nodes. It rejects
a lag above three blocks and blocks older than 30 seconds by default.
Use `--max-age` to set the threshold for a different block cadence.

```bash
python3 -B scripts/epoch_guard.py
```

| Exit | Signal | Operator action |
| --- | --- | --- |
| 0 | active | Check the expected chain, epoch, committee and alert status before resuming confidential submissions. |
| 1 | plaintext | Pause confidential submissions. Inspect committee registration, daemon status and DKG deadlines. |
| 2 | degraded | The prior key is still selected after a failed successor. Pause new confidential submissions, inspect the failed round and restore registration before the next boundary. |
| 3 | unknown | Treat health as unconfirmed. Check node sync, time, REST history availability, network identity and disagreement across nodes. |

These readings cover the Veil encryption epoch. A healthy epoch cannot
establish the confidentiality of a direct bank transfer. The monitor
does not enforce a transaction policy. A skipped boundary that opens
no successor record needs separate monitoring.

## Import alerts

Use a node exporter textfile collector on each validator host. Write
the output of `--metrics` atomically every 10 seconds into its configured
directory. Preserve output for all four exit codes. The following example
assumes the job account can write to the collector directory.

```bash
set -eu
dir=${TEXTFILE_DIR:?set the collector directory}
tmp=$(mktemp "$dir/conclave.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
rc=0
python3 -B scripts/epoch_guard.py --metrics >"$tmp" || rc=$?
test "$rc" -le 3 && test -s "$tmp" || exit 1
chmod 0644 "$tmp"
mv -f -- "$tmp" "$dir/conclave.prom"
```

Configure the Prometheus scrape job as `conclave-validators`. Import
[epoch.rules.yml](../ops/epoch.rules.yml) and configure alert routing.
The probe emits four fixed state series and one timestamp per target.
No key, account, height or epoch ID appears in a metric label. Alerting
covers the plaintext window, failed rotation, unknown state, missing
targets and probe output older than 45 seconds. Test the rules locally.

```bash
promtool check rules ops/epoch.rules.yml
promtool test rules ops/epoch.test.yml
```

## What still blocks launch

| Required evidence | Current status |
| --- | --- |
| Independent review with a pinned revision and documented findings | [Scope updated](AGENT_REVIEW.md). Reviewer selection, construction decision and sign-off remain open. |
| Platform migration approval, relayer and upgrade recovery | A fresh network works locally. An in-place migration, governance-driven upgrade and rollback drill remain open. |
| Approved genesis and operations | Require ratified economics, finite caps measured on target hardware, operator custody plans, governance, naming clearance and a public RPC, explorer and faucet policy. |
| Hosted verification | Run the manual CI workflow at the selected commit and inspect build, agent payments, vector and rehearsal jobs individually. |
| Independent infrastructure | Rehearse across at least four independently hosted validators with monitoring, on-call responders, an agreed soak duration and explicit launch approval. |

See the [protocol plan](PHASE3_PLAN.md) for further acceptance criteria.
No local report can authorize a public launch.
