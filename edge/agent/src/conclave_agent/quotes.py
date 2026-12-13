"""Signed private quote wire format. Only the selected offer enters checkout."""

import base64
import json
import re
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from nacl.exceptions import CryptoError
from nacl.public import PublicKey, SealedBox

from .protocol import (
    ASSET,
    FEE,
    NETWORK,
    Denied,
    address,
    canonical,
    identifier,
    offer,
    origin,
    require,
    units,
)

LIFETIME = 180
PACKET = 1024
PREFIX = "data:application/json;base64,"
CHECKOUT = "/v1/checkout"
PROVIDERS = "/v1/providers"


def hex32(value):
    require(
        isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value),
        "invalid identifier or key",
    )
    return value


def service(value):
    require(
        isinstance(value, str) and re.fullmatch("[a-z][a-z0-9.-]{0,47}", value),
        "invalid service",
    )
    return value


def listing(payee, name, port, signing, box):
    origin(port)
    return {
        "kind": "conclave-provider-v1",
        "network": NETWORK,
        "payTo": address(payee),
        "service": service(name),
        "port": port,
        "signing": hex32(signing),
        "box": hex32(box),
    }


def signed(key, fields):
    return {
        **fields,
        "signature": base64.b64encode(key.sign(canonical(fields))).decode(),
    }


def check_signature(key, obj):
    try:
        fields = obj.copy()
        signature = base64.b64decode(fields.pop("signature"), validate=True)
        key.verify(signature, canonical(fields))
    except (KeyError, ValueError, TypeError, InvalidSignature, RecursionError) as exc:
        raise Denied("invalid signature") from exc
    return fields


def seal(box, obj):
    raw = canonical(obj)
    require(len(raw) <= PACKET, "oversized quote")
    ciphertext = SealedBox(PublicKey(bytes.fromhex(hex32(box)))).encrypt(
        raw.ljust(PACKET)
    )
    return base64.b64encode(ciphertext).decode()


def ciphertext(header):
    require(isinstance(header, str) and len(header) == 1432, "invalid sealed packet")
    raw = base64.b64decode(header, validate=True)
    require(len(raw) == PACKET + 48, "invalid sealed packet")
    return raw


def unseal(key, header):
    try:
        obj = json.loads(SealedBox(key).decrypt(ciphertext(header)))
        require(isinstance(obj, dict), "invalid envelope")
        return obj
    except (ValueError, TypeError, CryptoError, RecursionError) as exc:
        raise Denied("cannot open sealed packet") from exc


def inquiry(provider, payer, agent, request_id, reply_key, expires):
    return {
        "kind": "conclave-inquiry-v1",
        "network": NETWORK,
        "asset": ASSET,
        "sigil": hex32(provider["sigil"]),
        "service": service(provider["service"]),
        "payTo": address(provider["payTo"]),
        "payer": address(payer),
        "agent": hex32(agent),
        "requestId": identifier(request_id),
        "replyKey": hex32(reply_key),
        "expiresAt": units(expires),
    }


def fresh(expires):
    now = int(time.time())
    require(now < units(expires) <= now + LIFETIME, "expired or future quote")


def quoted(request, price, sha):
    units(units(price) + FEE)
    return {
        **request,
        "kind": "conclave-quote-v1",
        "amount": price,
        "fee": FEE,
        "sha256": hex32(sha),
    }


def validate(provider, quote, payer, agent):
    """Rebuild all fields from trusted context before authorizing any debit."""
    require(isinstance(quote, dict), "invalid quote")
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(hex32(provider["signing"])))
    fields = check_signature(key, quote)
    request = inquiry(
        provider,
        payer,
        agent,
        fields["requestId"],
        fields["replyKey"],
        fields["expiresAt"],
    )
    require(
        canonical(fields)
        == canonical(quoted(request, fields["amount"], fields["sha256"])),
        "quote binding mismatch",
    )
    return fields


def payment(port, quote):
    challenge = offer(
        port, quote["payer"], quote["payTo"], quote["amount"], quote["sha256"]
    )
    challenge["resource"]["url"] = origin(port) + CHECKOUT
    challenge["accepts"][0]["extra"]["providerQuote"] = quote
    return challenge
