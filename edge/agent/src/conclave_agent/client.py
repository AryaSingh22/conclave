"""Small synchronous SDK. Client configuration belongs to the operator."""

import argparse
import base64
import json
import os
import re
import sys
import time
from pathlib import Path

import httpx
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import load_pem_private_key
from nacl.exceptions import CryptoError
from nacl.public import PrivateKey
from x402.schemas import PaymentRequired, SettleResponse

from .delivery import DELIVERIES, check_report, received
from .meter import PATH, contract, voucher
from .protocol import (
    FEE,
    NETWORK,
    RESOURCE,
    authorize,
    canonical,
    decode,
    digest,
    encode,
    identifier,
    offer,
    origin,
    require,
    units,
)
from .quotes import (
    CHECKOUT,
    LIFETIME,
    PROVIDERS,
    fresh,
    hex32,
    inquiry,
    payment,
    quoted,
    seal,
    service,
    signed,
    unseal,
    validate,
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

    def _post(self, path, headers):
        return httpx.post(
            self.url + path,
            headers=headers,
            trust_env=False,
            follow_redirects=False,
            timeout=10,
        )

    def reputation(self, sigil: str):
        return (
            self._get(PROVIDERS + "/" + hex32(sigil) + "/reputation")
            .raise_for_status()
            .json()
        )

    def verify_delivery(self, request_id: str):
        return self._get(DELIVERIES + identifier(request_id)).raise_for_status().json()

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

    def channel(self):
        state = self._get(PATH).raise_for_status().json()
        t = state["terms"]
        require(
            t["payer"] == self.payer and t["payee"] == self.payee,
            "unexpected channel accounts",
        )
        voucher(t, 1)
        return state

    def use(self, channel: str, sequence: int, max_total: int):
        state = self.channel()
        terms = state["terms"]
        require(terms["contract"] == contract(channel), "channel changed")
        message = voucher(terms, sequence)
        amount = sequence * terms["price"]
        require(
            amount <= min(units(max_total), self.max_total),
            "cumulative amount exceeds limit",
        )
        require(sequence <= state["sequence"] + 1, "skipped sequence")
        if sequence > state["sequence"]:
            require(
                amount <= units(state["automaticLimit"])
                and not state["sealed"]
                and state["closedAtUnits"] is None
                and state["height"] + 10 < terms["expires"]
                and int(state["balance"]) >= terms["price"] * terms["capacity"],
                "channel unavailable",
            )
        signature = base64.b64encode(self.key.sign(message)).decode()
        result = self._get(
            PATH,
            {"Channel-Voucher": encode({"sequence": sequence, "signature": signature})},
        )
        result.raise_for_status()
        require(
            result.headers.get("Channel-Sequence") == str(sequence)
            and result.headers.get("Channel-Contract") == channel
            and digest(result.content) == terms["sha256"],
            "invalid channel delivery",
        )
        return {
            "channel": channel,
            "sequence": sequence,
            "cumulative": amount,
            "report": result.json(),
        }

    def discover(self, name: str):
        service(name)
        directory = self._get(PROVIDERS).raise_for_status().json()
        return {
            "providers": [p for p in directory["providers"] if p["service"] == name],
            "unavailable": directory["unavailable"],
        }

    def quotes(self, name: str, request_id: str, max_total: int):
        identifier(request_id)
        cap = min(self.max_total, units(max_total))
        directory = self.discover(name)
        agent = self.key.public_key().public_bytes_raw().hex()
        offers = []
        over_limit = 0
        for provider in directory["providers"]:
            sigil = hex32(provider["sigil"])
            try:
                reply = PrivateKey.generate()
                request = inquiry(
                    provider,
                    self.payer,
                    agent,
                    request_id,
                    bytes(reply.public_key).hex(),
                    int(time.time()) + LIFETIME,
                )
                packet = seal(provider["box"], signed(self.key, request))
                response = self._get(
                    f"{PROVIDERS}/{sigil}/quote", {"Quote-Request": packet}
                )
                bid = unseal(
                    reply, response.raise_for_status().headers.get("Quote-Response")
                )
                fields = validate(provider, bid, self.payer, agent)
                require(
                    fields == quoted(request, fields["amount"], fields["sha256"]),
                    "unexpected reply",
                )
                fresh(fields["expiresAt"])
                if fields["amount"] + FEE <= cap:
                    offers.append(bid)
                else:
                    over_limit += 1
            except (httpx.HTTPError, KeyError, TypeError, ValueError, CryptoError):
                directory["unavailable"].append(sigil)
        offers.sort(key=lambda bid: (bid["amount"], bid["sigil"]))
        return {
            "offers": offers,
            "unavailable": directory["unavailable"],
            "overLimit": over_limit,
        }

    def accept(self, bid: dict, max_total: int):
        directory = self.discover(bid["service"])
        provider = next(
            (p for p in directory["providers"] if p["sigil"] == bid["sigil"]), None
        )
        require(provider, "provider unavailable")
        fields = validate(
            provider, bid, self.payer, self.key.public_key().public_bytes_raw().hex()
        )
        if fields["expiresAt"] <= time.time():
            # Only reconciliation can outlive the seller's quote.
            require(self.receipt(fields["requestId"])["transaction"], "expired quote")
        else:
            fresh(fields["expiresAt"])
        return self._pay(
            fields["requestId"], max_total, payment(self.port, bid), CHECKOUT, provider
        )

    def buy(self, request_id: str, max_total: int):
        return self._pay(request_id, max_total, self.quote(), RESOURCE)

    def _pay(self, request_id, max_total, quote, path, provider=None):
        terms = quote["accepts"][0]
        total = int(terms["amount"]) + FEE
        require(
            total <= min(self.max_total, units(max_total)),
            "price plus fee exceeds limit",
        )
        header = authorize(self.key, quote, request_id)
        response = self._get(path, {"PAYMENT-SIGNATURE": header})
        if response.status_code == 202:
            # Same signed ID reconciles the existing hash. Never reprice on timeout.
            response = self._get(path, {"PAYMENT-SIGNATURE": header})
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
            and result.extra.get("payTo") == terms["payTo"]
            and result.extra.get("providerQuote") == terms["extra"].get("providerQuote")
            and result.extra.get("sha256") == terms["extra"]["sha256"]
            and digest(response.content) == terms["extra"]["sha256"],
            "invalid receipt or report",
        )
        purchase = {"receipt": receipt, "report": response.json()}
        if provider:
            require(
                re.fullmatch("[1-9][0-9]*", str(result.extra.get("height")))
                and result.extra.get("payer") == self.payer,
                "invalid delivery receipt",
            )
            check_report(
                provider,
                terms["extra"]["providerQuote"],
                result.extra.get("dispatch"),
                response.content,
            )
            ack = signed(self.key, received(receipt))
            confirmation = self._post(
                DELIVERIES + request_id, {"Delivery-Ack": encode(ack)}
            )
            require(
                confirmation.status_code == 200
                and confirmation.json().get("acknowledged") is True,
                "payment settled, retry the same offer to confirm delivery",
            )
            purchase["acknowledgement"] = ack
        return purchase


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("keygen").add_argument("path", type=Path)
    sub.add_parser("quote")
    sub.add_parser("discover").add_argument("name")
    quotes = sub.add_parser("quotes")
    quotes.add_argument("name")
    quotes.add_argument("request_id")
    quotes.add_argument("max_total", type=int)
    accept = sub.add_parser("accept", help="read one signed offer as JSON on stdin")
    accept.add_argument("max_total", type=int)
    sub.add_parser("budget")
    sub.add_parser("channel")
    use = sub.add_parser("use")
    use.add_argument("channel")
    use.add_argument("sequence", type=int)
    use.add_argument("max_total", type=int)
    sub.add_parser("reputation").add_argument("sigil")
    sub.add_parser("verify_delivery").add_argument("request_id")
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
    if action == "accept":
        args.bid = json.load(sys.stdin)
    print(json.dumps(getattr(agent, action)(**vars(args)), indent=2))
