"""Local devnet only. Keyring test and RPC must never hold real funds."""

import base64
import json
import subprocess
import tempfile
import time
from pathlib import Path

import httpx

from .protocol import ASSET, CHAIN, FEE, address, digest, origin, require


def quantity(coins):
    return next((int(c["amount"]) for c in coins or [] if c["denom"] == ASSET), 0)


def limits(mandate, payer, height, balance):
    m = mandate
    require(
        m.get("grantee_addr") == payer
        and not m.get("revoked")
        and height + 1 < int(m["expiry_height"]),
        "inactive mandate",
    )
    require(
        m.get("allowed_msg_types") == ["/cosmos.bank.v1beta1.MsgSend"]
        and ASSET in (m.get("fee_denoms") or [])
        and not m.get("fee_sponsor"),
        "requires a send-only mandate with self-paid uusdc fees",
    )
    window = int(m["window_blocks"])
    require(window > 0, "missing window")
    spent = quantity(m.get("window_spent"))
    if height >= int(m["window_start_height"]) + window:
        spent = 0
    remaining = max(
        0,
        quantity(m["spend_ceiling_window"])
        - spent
        - quantity(m.get("outstanding_commitment")),
    )
    per_tx = quantity(m["spend_ceiling_per_tx"])
    return {
        "height": height,
        "asset": ASSET,
        "payer": payer,
        "balance": balance,
        "perTx": per_tx,
        "windowRemaining": remaining,
        "expiryHeight": int(m["expiry_height"]),
        "availableTotal": min(balance, per_tx, remaining),
    }


class Devnet:
    def __init__(self, home: Path, rpc_port: int, payer: str):
        self.payer = address(payer)
        self.rpc = origin(rpc_port)
        self.flags = [
            "--home",
            str(home),
            "--node",
            self.rpc.replace("http:", "tcp:"),
            "-o",
            "json",
        ]

    def cli(self, *args):
        return subprocess.check_output(
            ["conclaved", *args, *self.flags], timeout=10, stderr=subprocess.PIPE
        )

    def budget(self):
        info = (
            httpx.get(self.rpc + "/status", trust_env=False)
            .raise_for_status()
            .json()["result"]
        )
        require(
            info["node_info"]["network"] == CHAIN
            and not info["sync_info"]["catching_up"],
            "wrong network or syncing",
        )
        height = int(info["sync_info"]["latest_block_height"])
        m = json.loads(
            self.cli("query", "mandate", "mandate-by-grantee", "--grantee", self.payer)
        )["mandate"]
        bank = json.loads(self.cli("query", "bank", "balances", self.payer))
        return limits(m, self.payer, height, quantity(bank["balances"]))

    def prepare(self, payee, amount, memo, height):
        flags = ["--chain-id", CHAIN, "--keyring-backend", "test"]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "tx.json"
            path.write_bytes(
                self.cli(
                    "tx",
                    "bank",
                    "send",
                    self.payer,
                    payee,
                    f"{amount}{ASSET}",
                    "--fees",
                    f"{FEE}{ASSET}",
                    "--note",
                    memo,
                    "--gas",
                    "300000",
                    "--timeout-height",
                    str(height + 20),
                    "--generate-only",
                    *flags,
                )
            )
            signed = self.cli("tx", "sign", str(path), "--from", self.payer, *flags)
            path.write_bytes(signed)
            encoded = subprocess.check_output(
                ["conclaved", "tx", "encode", str(path)],
                timeout=10,
                stderr=subprocess.PIPE,
            ).strip()
            raw = base64.b64decode(encoded, validate=True)
            return digest(raw).upper(), encoded.decode()

    def broadcast(self, txhash, encoded):
        result = (
            httpx.post(
                self.rpc + "/",
                trust_env=False,
                json={
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "broadcast_tx_sync",
                    "params": {"tx": encoded},
                },
            )
            .raise_for_status()
            .json()["result"]
        )
        if result["hash"] != txhash or result["code"] != 0:
            raise RuntimeError("submission not confirmed")

    def confirm(self, txhash):
        with httpx.Client(base_url=self.rpc, trust_env=False) as rpc:
            for _ in range(48):
                reply = rpc.get("/tx", params={"hash": "0x" + txhash}).json()
                if "result" in reply:
                    tx = reply["result"]
                    require(
                        tx["hash"] == txhash
                        and int(tx["height"]) > 0
                        and digest(base64.b64decode(tx["tx"])).upper() == txhash,
                        "transaction mismatch",
                    )
                    return int(tx["height"]), int(tx["tx_result"]["code"])
                time.sleep(0.25)
        return None
