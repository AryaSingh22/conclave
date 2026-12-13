"""Conclave's local x402 v2 profile. Quantities are integer micro-USDC."""

import base64
import hashlib
import json
import re
import time

from cryptography.exceptions import InvalidSignature

CHAIN = "conclave-dev-1"
NETWORK = "cosmos:" + CHAIN
ASSET = "uusdc"
FEE = 1
TTL = 60
RESOURCE = "/v1/report"
MAX_UNITS = 2**53 - 1


class Denied(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Denied(reason)


def units(value):
    require(type(value) is int and 0 < value <= MAX_UNITS, "invalid integer amount")
    return value


def identifier(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_-]{16,80}", value),
        "invalid request ID",
    )
    return value


def address(value):
    require(
        isinstance(value, str) and re.fullmatch(r"conc1[ac-hj-np-z02-9]{38}", value),
        "invalid account",
    )
    return value


def origin(port):
    require(type(port) is int and 0 < port < 65536, "invalid port")
    return f"http://127.0.0.1:{port}"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def encode(obj):
    return base64.b64encode(canonical(obj)).decode()


def decode(header):
    require(header and len(header) <= 8192, "invalid payment header")
    try:
        obj = json.loads(base64.b64decode(header, validate=True))
        require(isinstance(obj, dict), "invalid envelope")
        return obj
    except (ValueError, RecursionError) as exc:
        raise Denied("invalid payment encoding") from exc


def offer(port, payer, payee, amount, sha):
    require(payer != payee, "payer equals payee")
    require(
        isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha), "invalid digest"
    )
    units(units(amount) + FEE)
    return {
        "x402Version": 2,
        "resource": {"url": origin(port) + RESOURCE, "mimeType": "application/json"},
        "accepts": [
            {
                "scheme": "conclave-exact",
                "network": NETWORK,
                "asset": ASSET,
                "amount": str(amount),
                "payTo": address(payee),
                "maxTimeoutSeconds": TTL,
                "extra": {"payer": address(payer), "fee": str(FEE), "sha256": sha},
            }
        ],
    }


def authorize(key, quote, request_id):
    body = {
        "x402Version": 2,
        "resource": quote["resource"],
        "accepted": quote["accepts"][0],
        "payload": {
            "requestId": identifier(request_id),
            "expiresAt": int(time.time()) + TTL,
        },
    }
    body["payload"]["signature"] = base64.b64encode(key.sign(canonical(body))).decode()
    return encode(body)


def verify(key, quote, header):
    try:
        body = decode(header)
        payload = body["payload"]
        signature = base64.b64decode(payload.pop("signature"), validate=True)
        key.verify(signature, canonical(body))
        expires = payload["expiresAt"]
        now = int(time.time())
        require(
            type(expires) is int and now < expires <= now + TTL,
            "expired or future authorization",
        )
        request_id = identifier(payload["requestId"])
        expected = {
            "x402Version": 2,
            "resource": quote["resource"],
            "accepted": quote["accepts"][0],
            "payload": {"expiresAt": expires, "requestId": request_id},
        }
        require(canonical(body) == canonical(expected), "quote changed")
        return request_id, expires
    except (
        InvalidSignature,
        KeyError,
        TypeError,
        AttributeError,
        ValueError,
        RecursionError,
    ) as exc:
        raise Denied("invalid payment authorization") from exc
