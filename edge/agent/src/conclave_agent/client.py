"""Small synchronous SDK. Client configuration belongs to the operator."""

import argparse
import json
import os
import re
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from x402.schemas import PaymentRequired, SettleResponse

from .protocol import (
    FEE,
    NETWORK,
    RESOURCE,
    authorize,
    canonical,
    decode,
    digest,
    identifier,
    offer,
    origin,
    require,
    units,
)


class Agent:
    def __init__(
        self, port: int, payer: str, payee: str, max_total: int, key: Ed25519PrivateKey
    ):
        self.port, self.payer, self.payee = port, payer, payee
        self.max_total, self.key = units(max_total), key
        self.url = origin(port)

    @classmethod
    def from_env(cls):
        env = os.environ
        key = load_pem_private_key(Path(env["CONCLAVE_KEY"]).read_bytes(), None)
        require(isinstance(key, Ed25519PrivateKey), "expected Ed25519 key")
        return cls(
            int(env["CONCLAVE_PORT"]),
            env["CONCLAVE_PAYER"],
            env["CONCLAVE_PAYEE"],
            int(env["CONCLAVE_MAX_TOTAL"]),
            key,
        )

    def _get(self, path, headers=None):
        return httpx.get(
            self.url + path,
            headers=headers,
            follow_redirects=False,
            trust_env=False,
            timeout=35,
        )

    def budget(self):
        budget = self._get("/v1/budget").raise_for_status().json()
        require(budget["payer"] == self.payer, "unexpected delegated payer")
        return {**budget, "clientLimit": self.max_total}

    def receipt(self, request_id: str):
        return (
            self._get("/v1/receipts/" + identifier(request_id))
            .raise_for_status()
            .json()
        )

    def quote(self):
        response = self._get(RESOURCE)
        require(response.status_code == 402, "expected a payment challenge")
        quote = decode(response.headers.get("payment-required"))
        challenge = PaymentRequired.model_validate(quote)
        require(len(challenge.accepts) == 1, "expected one payment option")
        terms = challenge.accepts[0]
        expected = offer(
            self.port,
            self.payer,
            self.payee,
            int(terms.amount),
            terms.extra.get("sha256"),
        )
        require(canonical(quote) == canonical(expected), "unexpected quote")
        return quote

    def buy(self, request_id: str, max_total: int):
        quote = self.quote()
        terms = quote["accepts"][0]
        total = int(terms["amount"]) + FEE
        require(
            total <= min(self.max_total, units(max_total)),
            "price plus fee exceeds limit",
        )
        header = authorize(self.key, quote, request_id)
        response = self._get(RESOURCE, {"PAYMENT-SIGNATURE": header})
        if response.status_code == 202:
            # Same signed ID reconciles the existing hash. Never reprice on timeout.
            response = self._get(RESOURCE, {"PAYMENT-SIGNATURE": header})
        if response.status_code != 200:
            raise ValueError(
                f"payment status {response.status_code}, check receipt for {request_id} before retrying with the same ID"
            )
        receipt = decode(response.headers.get("payment-response"))
        result = SettleResponse.model_validate(receipt, strict=True)
        require(
            result.success
            and result.network == NETWORK
            and result.payer == self.payer
            and result.amount == terms["amount"]
            and re.fullmatch("[A-F0-9]{64}", result.transaction)
            and result.extra
            and result.extra.get("requestId") == request_id
            and result.extra.get("fee") == str(FEE)
            and result.extra.get("payTo") == self.payee
            and result.extra.get("sha256") == terms["extra"]["sha256"]
            and digest(response.content) == terms["extra"]["sha256"],
            "invalid receipt or report",
        )
        return {"receipt": receipt, "report": response.json()}


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("keygen").add_argument("path", type=Path)
    sub.add_parser("quote")
    sub.add_parser("budget")
    sub.add_parser("receipt").add_argument("request_id")
    buy = sub.add_parser("buy")
    buy.add_argument("request_id")
    buy.add_argument("max_total", type=int)
    args = parser.parse_args()
    if args.action == "keygen":
        from cryptography.hazmat.primitives.serialization import (
            Encoding,
            NoEncryption,
            PrivateFormat,
        )

        key = Ed25519PrivateKey.generate()
        with os.fdopen(
            os.open(args.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as f:
            f.write(
                key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
            )
        print(key.public_key().public_bytes_raw().hex())
        return
    agent = Agent.from_env()
    action = vars(args).pop("action")
    print(json.dumps(getattr(agent, action)(**vars(args)), indent=2))
