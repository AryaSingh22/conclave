"""Evidence for a selected offer. Verification uses a separately trusted node."""

import argparse
import json
import re
import sys

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from .directory import resolve_sigil
from .protocol import (
    ASSET,
    CHAIN,
    FEE,
    NETWORK,
    canonical,
    digest,
    origin,
    require,
    units,
)
from .quotes import check_signature, hex32, validate

DELIVERIES = "/v1/deliveries/"


def dispatch(bid, report):
    return {
        "kind": "conclave-dispatch-v1",
        "offerHash": digest(canonical(bid)),
        "sha256": digest(report),
        "size": len(report),
    }


def check_dispatch(provider, bid, statement):
    """Only a signed contradiction for this exact order counts against the seller."""
    require(isinstance(statement, dict), "missing dispatch")
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(hex32(provider["signing"])))
    fields = check_signature(key, statement)
    require(
        fields
        == {
            "kind": "conclave-dispatch-v1",
            "offerHash": digest(canonical(bid)),
            "sha256": hex32(fields.get("sha256")),
            "size": units(fields.get("size")),
        },
        "wrong dispatch",
    )
    return fields["sha256"] == bid["sha256"]


def check_report(provider, bid, statement, report):
    require(
        check_dispatch(provider, bid, statement)
        and statement["size"] == len(report)
        and statement["sha256"] == digest(report),
        "invalid delivery",
    )


def memo(statement):
    return "conclave:delivery:" + digest(canonical(statement))


def received(receipt):
    return {
        "kind": "conclave-received-v1",
        "dispatchHash": digest(canonical(receipt["extra"]["dispatch"])),
        "transaction": receipt["transaction"],
        "height": receipt["extra"]["height"],
    }


def check_ack(receipt, ack):
    require(isinstance(ack, dict), "missing acknowledgement")
    key = Ed25519PublicKey.from_public_bytes(
        bytes.fromhex(hex32(receipt["extra"]["providerQuote"]["agent"]))
    )
    require(
        canonical(check_signature(key, ack)) == canonical(received(receipt)),
        "wrong acknowledgement",
    )


def verify_purchase(purchase, api_port):
    receipt = purchase["receipt"]
    extra = receipt["extra"]
    bid = extra["providerQuote"]
    statement = extra["dispatch"]
    txhash = receipt["transaction"]
    require(
        isinstance(txhash, str) and re.fullmatch("[A-F0-9]{64}", txhash),
        "invalid transaction",
    )
    with httpx.Client(base_url=origin(api_port), trust_env=False, timeout=5) as api:
        node = (
            api.get("/cosmos/base/tendermint/v1beta1/node_info")
            .raise_for_status()
            .json()
        )
        require(node["default_node_info"]["network"] == CHAIN, "unexpected network")
        provider = resolve_sigil(api, bid["sigil"])
        validate(provider, bid, receipt["payer"], bid["agent"])
        check_report(provider, bid, statement, canonical(purchase["report"]))
        check_ack(receipt, purchase["acknowledgement"])
        result = api.get("/cosmos/tx/v1beta1/txs/" + txhash).raise_for_status().json()
    tx = result["tx"]
    outcome = result["tx_response"]
    amount = str(bid["amount"])
    fee = tx["auth_info"]["fee"]
    require(
        outcome["txhash"] == txhash
        and outcome["code"] == 0
        and int(outcome["height"]) > 0
        and tx["body"]["memo"] == memo(statement)
        and tx["body"]["messages"]
        == [
            {
                "@type": "/cosmos.bank.v1beta1.MsgSend",
                "from_address": bid["payer"],
                "to_address": bid["payTo"],
                "amount": [{"denom": ASSET, "amount": amount}],
            }
        ]
        and not fee.get("granter")
        and fee.get("payer", "") in ("", bid["payer"])
        and fee["amount"] == [{"denom": ASSET, "amount": str(FEE)}],
        "payment mismatch",
    )
    expected = {
        "success": True,
        "network": NETWORK,
        "transaction": txhash,
        "payer": bid["payer"],
        "amount": amount,
        "extra": {
            "payer": bid["payer"],
            "fee": str(FEE),
            "sha256": bid["sha256"],
            "providerQuote": bid,
            "dispatch": statement,
            "height": str(outcome["height"]),
            "payTo": bid["payTo"],
            "requestId": bid["requestId"],
        },
    }
    require(canonical(receipt) == canonical(expected), "receipt mismatch")
    return {
        "verified": True,
        "sigil": bid["sigil"],
        "requestId": bid["requestId"],
        "transaction": txhash,
        "sha256": bid["sha256"],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-port", type=int, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify_purchase(json.load(sys.stdin), args.api_port)))
    except (
        httpx.HTTPError,
        KeyError,
        TypeError,
        ValueError,
        RecursionError,
        AttributeError,
        OverflowError,
    ) as exc:
        parser.exit(1, f"delivery verification failed ({type(exc).__name__})\n")
