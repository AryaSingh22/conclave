"""Standalone pricing service. Needs no wallet, node home or payment keys."""

import argparse
import base64
import json
import os
from pathlib import Path

import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)
from nacl.exceptions import CryptoError
from nacl.public import PrivateKey
from starlette.applications import Starlette
from starlette.responses import Response
from starlette.routing import Route

from .delivery import dispatch
from .protocol import canonical, decode, digest, encode, require, units
from .quotes import (
    PREFIX,
    check_signature,
    fresh,
    hex32,
    inquiry,
    listing,
    quoted,
    seal,
    signed,
    unseal,
    validate,
)


class Provider:
    def __init__(self, doc, key, box, sigil, buyer, price, report):
        self.doc = {**doc, "sigil": hex32(sigil)}
        self.key, self.box, self.buyer = key, box, buyer
        self.report = report
        self.price, self.sha = units(price), digest(self.read_report())

    def read_report(self):
        raw = self.report.read_bytes() if isinstance(self.report, Path) else self.report
        return canonical(json.loads(raw))

    def attest(self, bid):
        fields = validate(
            self.doc, bid, bid["payer"], self.buyer.public_bytes_raw().hex()
        )
        fresh(fields["expiresAt"])
        return signed(self.key, dispatch(bid, self.read_report()))

    def respond(self, packet):
        fields = check_signature(self.buyer, unseal(self.box, packet))
        expected = inquiry(
            self.doc,
            fields["payer"],
            self.buyer.public_bytes_raw().hex(),
            fields["requestId"],
            fields["replyKey"],
            fields["expiresAt"],
        )
        require(canonical(fields) == canonical(expected), "wrong request")
        fresh(expected["expiresAt"])
        return seal(
            expected["replyKey"],
            signed(self.key, quoted(expected, self.price, self.sha)),
        )

    def handle(self, request):
        try:
            require(
                request.method == "GET"
                and request.headers.get("host") == f"127.0.0.1:{self.doc['port']}"
                and "origin" not in request.headers
                and not request.url.query,
                "local requests only",
            )
            if request.url.path == "/dispatch":
                statement = self.attest(decode(request.headers.get("Delivery-Quote")))
                return Response(
                    headers={
                        "Delivery-Statement": encode(statement),
                        "Cache-Control": "no-store",
                    }
                )
            packet = self.respond(request.headers.get("Quote-Request"))
            return Response(
                headers={"Quote-Response": packet, "Cache-Control": "no-store"}
            )
        except (ValueError, TypeError, KeyError, OSError, RecursionError, CryptoError):
            return Response(status_code=403)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--identity", required=True, type=Path)
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init")
    init.add_argument("--payee", required=True)
    init.add_argument("--service", required=True)
    init.add_argument("--port", required=True, type=int)
    serve = commands.add_parser("serve")
    serve.add_argument("--sigil", required=True)
    serve.add_argument("--agent-public-key", required=True)
    serve.add_argument("--price-file", required=True, type=Path)
    serve.add_argument("--report", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "init":
        key, box = Ed25519PrivateKey.generate(), PrivateKey.generate()
        doc = listing(
            args.payee,
            args.service,
            args.port,
            key.public_key().public_bytes_raw().hex(),
            bytes(box.public_key).hex(),
        )
        record = {
            "document": doc,
            "signing": key.private_bytes_raw().hex(),
            "box": bytes(box).hex(),
        }
        with os.fdopen(
            os.open(args.identity, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as f:
            f.write(canonical(record))
        raw = canonical(doc)
        print(
            json.dumps(
                {"hash": digest(raw), "uri": PREFIX + base64.b64encode(raw).decode()}
            )
        )
        return
    record = json.loads(args.identity.read_bytes())
    key = Ed25519PrivateKey.from_private_bytes(bytes.fromhex(record["signing"]))
    box = PrivateKey(bytes.fromhex(record["box"]))
    doc = record["document"]
    require(
        doc
        == listing(
            doc["payTo"],
            doc["service"],
            doc["port"],
            key.public_key().public_bytes_raw().hex(),
            bytes(box.public_key).hex(),
        ),
        "identity mismatch",
    )
    buyer = Ed25519PublicKey.from_public_bytes(
        bytes.fromhex(hex32(args.agent_public_key))
    )
    provider = Provider(
        doc,
        key,
        box,
        args.sigil,
        buyer,
        int(args.price_file.read_text()),
        args.report,
    )
    app = Starlette(
        routes=[
            Route(path, provider.handle, methods=["GET"])
            for path in ("/quote", "/dispatch")
        ]
    )
    uvicorn.run(
        app, host="127.0.0.1", port=doc["port"], proxy_headers=False, access_log=False
    )
