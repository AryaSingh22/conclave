"""Prepaid report channel. A signed sequence is the total payable usage."""

import base64
import json
import re
import sqlite3
from contextlib import closing

import httpx
from cryptography.exceptions import InvalidSignature
from starlette.responses import JSONResponse, Response

from .protocol import (
    ASSET,
    CHAIN,
    Denied,
    address,
    decode,
    digest,
    origin,
    require,
    units,
)

PATH = "/v1/channel"


def contract(value):
    require(
        isinstance(value, str) and re.fullmatch("conc1[ac-hj-np-z02-9]{58}", value),
        "invalid channel",
    )
    return value


def voucher(terms, sequence):
    """Match Channel::voucher exactly. Every field has a restricted alphabet."""
    price, capacity = units(terms["price"]), units(terms["capacity"])
    units(price * capacity + 1)
    require(units(sequence) <= capacity <= 2**32 - 1, "channel capacity exceeded")
    sha = terms["sha256"]
    require(
        isinstance(sha, str) and re.fullmatch("[0-9a-f]{64}", sha),
        "invalid report hash",
    )
    fields = [
        "conclave-meter-v1",
        CHAIN,
        contract(terms["contract"]),
        address(terms["payer"]),
        address(terms["payee"]),
        ASSET,
        price,
        capacity,
        units(terms["expires"]),
        sha,
        sequence,
    ]
    return "|".join(map(str, fields)).encode("ascii")


def seal(path, channel):
    """Stop accepting new usage before exporting the highest voucher to the merchant."""
    with closing(sqlite3.connect(path, timeout=20)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT sequence,signature FROM meters WHERE channel=?",
            (contract(channel),),
        ).fetchone()
        require(row and row[0], "no signed usage")
        db.execute("UPDATE meters SET sealed=1 WHERE channel=?", (channel,))
        return {"settle": {"units": row[0], "signature": row[1]}}


class Meter:
    def __init__(self, gateway, channel, checksum, api_port=None):
        self.gateway = gateway
        self.channel = contract(channel)
        self.api_port = api_port
        cli = gateway.chain.cli
        info = json.loads(cli("query", "wasm", "contract", channel))["contract_info"]
        code = json.loads(cli("query", "wasm", "code-info", info["code_id"]))
        require(
            not info.get("admin")
            and info["creator"] == gateway.payee
            and code["checksum"].lower() == checksum,
            "unexpected contract or admin",
        )
        self.initial = json.loads(
            cli("query", "wasm", "contract-state", "smart", channel, "{}")
        )["data"]
        state = self.state()
        terms = state["channel"]["terms"]
        require(
            state["channel"]["payee"] == gateway.payee
            and terms["payer"] == gateway.chain.payer
            and terms["price"] == gateway.price
            and terms["sha256"] == digest(gateway.report)
            and terms["key"]
            == base64.b64encode(gateway.key.public_bytes_raw()).decode(),
            "unexpected channel terms",
        )
        self.terms = {
            k: terms[k] for k in ["payer", "price", "capacity", "expires", "sha256"]
        }
        self.terms.update(contract=channel, payee=gateway.payee)
        self.binding = digest(voucher(self.terms, 1) + gateway.key.public_bytes_raw())
        with closing(gateway.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS meters (
                channel TEXT PRIMARY KEY, binding TEXT NOT NULL, sequence INTEGER NOT NULL DEFAULT 0,
                signature TEXT, sealed INTEGER NOT NULL DEFAULT 0)""")
            db.execute(
                "INSERT OR IGNORE INTO meters(channel,binding) VALUES (?,?)",
                (channel, self.binding),
            )
            self.row(db)

    def row(self, db):
        row = db.execute(
            "SELECT * FROM meters WHERE channel=?", (self.channel,)
        ).fetchone()
        require(row and row["binding"] == self.binding, "ledger binding mismatch")
        return row

    def state(self):
        if self.api_port is None:
            raw = self.gateway.chain.cli(
                "query", "wasm", "contract-state", "smart", self.channel, "{}"
            )
            state = json.loads(raw)["data"]
        else:
            # e30= is base64({}), the contract's empty status query.
            url = (
                origin(self.api_port)
                + f"/cosmwasm/wasm/v1/contract/{self.channel}/smart/e30="
            )
            state = httpx.get(url, trust_env=False).raise_for_status().json()["data"]
        require(
            state["chain"] == self.initial["chain"] == CHAIN
            and state["channel"]["terms"] == self.initial["channel"]["terms"]
            and state["channel"]["payee"] == self.initial["channel"]["payee"],
            "wrong network or changed channel",
        )
        return state

    def handle(self, request):
        header = request.headers.get("Channel-Voucher")
        if header is None:
            state = self.state()
            with closing(self.gateway.connect()) as db:
                row = self.row(db)
            return JSONResponse(
                {
                    "terms": self.terms,
                    "sequence": row["sequence"],
                    "automaticLimit": self.gateway.auto_limit,
                    "sealed": bool(row["sealed"]),
                    "height": state["height"],
                    "balance": state["balance"],
                    "closedAtUnits": state["channel"]["closed_at_units"],
                }
            )
        data = decode(header)
        sequence = data.get("sequence")
        message = voucher(self.terms, sequence)
        try:
            signature = data.get("signature")
            self.gateway.key.verify(base64.b64decode(signature, validate=True), message)
        except (TypeError, ValueError, InvalidSignature) as exc:
            raise Denied("invalid channel signature") from exc

        with closing(self.gateway.connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = self.row(db)
            # Replaying a signed, already served unit is free even after sealing.
            if sequence > row["sequence"]:
                require(
                    not row["sealed"] and sequence == row["sequence"] + 1,
                    "sealed or skipped sequence",
                )
                t = self.terms
                require(
                    sequence * t["price"] <= self.gateway.auto_limit,
                    "automatic channel limit exceeded",
                )
                state = self.state()
                require(
                    state["channel"]["closed_at_units"] is None
                    and state["height"] + 10 < t["expires"]
                    and int(state["balance"]) >= t["capacity"] * t["price"],
                    "channel closed, near expiry or underfunded",
                )
                db.execute(
                    "UPDATE meters SET sequence=?, signature=? WHERE channel=?",
                    (sequence, signature, self.channel),
                )
        return Response(
            self.gateway.report,
            media_type="application/json",
            headers={
                "Channel-Sequence": str(sequence),
                "Channel-Contract": self.channel,
            },
        )
