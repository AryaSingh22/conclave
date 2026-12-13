#!/usr/bin/env python3
"""Read-only epoch health for a local Conclave validator or the four-node drill."""

import argparse
import base64
import hashlib
import http.client
import json
import sys
import time
from calendar import timegm

EPOCH = "/conclave/epoch/v1/"
MAX_BYTES = 1 << 20


def require(ok, message):
    if not ok:
        raise ValueError(message)


def get(port, path, height=None, optional=False):
    # Use only the local node. No proxies, redirects or user-supplied hosts.
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=3)
    try:
        headers = {} if height is None else {"x-cosmos-block-height": str(height)}
        conn.request("GET", path, headers=headers)
        response = conn.getresponse()
        data = response.read(MAX_BYTES + 1)
        require(len(data) <= MAX_BYTES, "oversized node response")
        if height is not None:
            require(
                (
                    response.getheader("x-cosmos-block-height")
                    or response.getheader("grpc-metadata-x-cosmos-block-height")
                )
                == str(height),
                "node did not confirm query height",
            )
        if optional and response.status == 404 and json.loads(data)["code"] == 5:
            return None
        require(response.status == 200, f"HTTP {response.status} on {path}")
        return json.loads(data)
    finally:
        conn.close()


def block_height(status, chain, now, max_age):
    require(status["node_info"]["network"] == chain, "unexpected network")
    sync = status["sync_info"]
    require(sync["catching_up"] is False, "node syncing")
    stamp = sync["latest_block_time"]
    require(stamp.endswith("Z"), "expected UTC time")
    timestamp = timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
    require(
        -5 <= now - timestamp <= max_age,
        "stale block or clock skew",
    )
    height = int(sync["latest_block_height"])
    require(height > 0, "no committed block")
    return height


def inspect_epoch(api, height):
    record = get(api, EPOCH + "current", height)["epoch"]
    active = int(record["id"])
    if active == 0:
        return {"state": "plaintext", "epoch": 0}
    require(
        active > 0 and record["status"] == "EPOCH_STATUS_ACTIVE", "invalid active epoch"
    )
    key = base64.b64decode(record["epoch_pub_key"], validate=True)
    committee = record["committee"]
    threshold = record["threshold"]
    require(
        len(key) == 96
        and any(key)
        and committee
        and threshold == (2 * len(committee)) // 3 + 1
        and len(record["commits"]) == threshold
        and record["commits"][0] == record["epoch_pub_key"],
        "invalid committee or key commitment",
    )
    # Epoch IDs increase consecutively. Following the first failure, the old
    # key stays current until a successful rotation, even across more failures.
    successor = get(api, EPOCH + "epochs/" + str(active + 1), height, optional=True)
    state = "active"
    if successor is not None:
        nxt = successor["epoch"]
        require(int(nxt["id"]) == active + 1, "wrong successor")
        if nxt["status"] == "EPOCH_STATUS_FAILED":
            state = "degraded"
        else:
            require(
                nxt["status"] == "EPOCH_STATUS_FORMING", "unexpected successor state"
            )
    return {
        "state": state,
        "epoch": active,
        "members": len(committee),
        "threshold": threshold,
        "key_sha256": hashlib.sha256(key).hexdigest(),
    }


def probe(nodes, chain, max_age):
    statuses = [get(rpc, "/status")["result"] for rpc, _ in nodes]
    heights = [block_height(s, chain, time.time(), max_age) for s in statuses]
    require(
        len({s["node_info"]["id"] for s in statuses}) == len(nodes), "duplicate node"
    )
    require(max(heights) - min(heights) <= 3, "validator lag")
    height = min(heights)
    reports = [inspect_epoch(api, height) for _, api in nodes]
    require(all(r == reports[0] for r in reports), "epoch disagreement")
    return {**reports[0], "height": height, "nodes": len(nodes)}


def metrics(report):
    print(
        "# HELP conclave_epoch_state Current epoch observation, one when the labeled state applies."
    )
    print("# TYPE conclave_epoch_state gauge")
    for state in ("plaintext", "active", "degraded", "unknown"):
        print(
            f'conclave_epoch_state{{state="{state}"}} {int(report["state"] == state)}'
        )
    print(
        "# HELP conclave_epoch_probe_timestamp_seconds Unix time of the last probe attempt."
    )
    print("# TYPE conclave_epoch_probe_timestamp_seconds gauge")
    print(f"conclave_epoch_probe_timestamp_seconds {int(time.time())}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chain", default="conclave-dev-1")
    parser.add_argument("--rpc", type=int, default=26657)
    parser.add_argument("--api", type=int, default=1317)
    parser.add_argument("--max-age", type=int, default=30)
    parser.add_argument(
        "--localnet4", action="store_true", help="compare all four loopback nodes"
    )
    parser.add_argument(
        "--metrics", action="store_true", help="emit Prometheus text instead of JSON"
    )
    args = parser.parse_args()
    nodes = [
        (args.rpc + 100 * i, args.api + 10 * i)
        for i in range(4 if args.localnet4 else 1)
    ]
    try:
        report = probe(nodes, args.chain, args.max_age)
    except (
        KeyError,
        AttributeError,
        ValueError,
        TypeError,
        OverflowError,
        OSError,
        http.client.HTTPException,
        RecursionError,
    ) as exc:
        print(f"Epoch check unavailable ({type(exc).__name__}): {exc}", file=sys.stderr)
        report = {"state": "unknown"}
    if args.metrics:
        metrics(report)
    else:
        print(json.dumps(report, sort_keys=True))
    return {"active": 0, "plaintext": 1, "degraded": 2, "unknown": 3}[report["state"]]


if __name__ == "__main__":
    sys.exit(main())
