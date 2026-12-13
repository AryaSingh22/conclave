"""Resolve operator-approved Sigils and forward only opaque quote packets."""

import base64
import json
from pathlib import Path

import httpx
from starlette.responses import JSONResponse, Response

from .protocol import address, canonical, digest, origin, require
from .quotes import PREFIX, ciphertext, hex32, listing


class Directory:
    def __init__(self, path: Path, api_port: int):
        self.api = origin(api_port)
        self.entries = {}
        entries = json.loads(path.read_bytes())
        require(
            isinstance(entries, list) and 1 <= len(entries) <= 16,
            "expected 1–16 approved providers",
        )
        for entry in entries:
            sigil = hex32(entry["sigil"])
            require(sigil not in self.entries, "duplicate provider")
            address(entry["payTo"])
            origin(entry["port"])
            report = canonical(json.loads((path.parent / entry["report"]).read_bytes()))
            self.entries[sigil] = (entry, report)

    def resolve(self, sigil):
        require(hex32(sigil) in self.entries, "unapproved provider")
        entry, report = self.entries[sigil]
        with httpx.Client(base_url=self.api, trust_env=False, timeout=3) as api:
            record = (
                api.get(f"/conclave/sigil/v1/sigils/{sigil}")
                .raise_for_status()
                .json()["sigil"]
            )
        uri = record["metadata_uri"]
        require(
            record["id"] == sigil
            and record["controller_addr"] == entry["payTo"]
            and isinstance(uri, str)
            and uri.startswith(PREFIX)
            and len(uri) <= 2048,
            "unexpected provider identity",
        )
        raw = base64.b64decode(uri[len(PREFIX) :], validate=True)
        doc = json.loads(raw)
        expected = listing(
            entry["payTo"], doc["service"], entry["port"], doc["signing"], doc["box"]
        )
        require(
            raw == canonical(expected)
            and digest(raw)
            == base64.b64decode(record["did_doc_hash"], validate=True).hex(),
            "provider document mismatch",
        )
        return {**expected, "sigil": sigil}, report

    def discover(self, request):
        providers, unavailable = [], []
        for sigil in sorted(self.entries):
            try:
                providers.append(self.resolve(sigil)[0])
            except (httpx.HTTPError, KeyError, TypeError, ValueError, RecursionError):
                unavailable.append(sigil)
        return JSONResponse({"providers": providers, "unavailable": unavailable})

    def relay(self, request):
        packet = request.headers.get("Quote-Request")
        ciphertext(packet)
        provider, _ = self.resolve(request.path_params["sigil"])
        with httpx.stream(
            "GET",
            origin(provider["port"]) + "/quote",
            headers={"Quote-Request": packet},
            timeout=3,
            trust_env=False,
            follow_redirects=False,
        ) as reply:
            reply.raise_for_status()
            response = reply.headers.get("Quote-Response")
            ciphertext(response)
            return Response(headers={"Quote-Response": response})
