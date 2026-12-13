"""One loopback gateway, one delegated payer and one paid JSON resource."""

import argparse
import json
import os
import sqlite3
import subprocess
import threading
import time
from contextlib import closing
from pathlib import Path

import httpx
import uvicorn
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import history
from .chain import Devnet
from .delivery import DELIVERIES, check_dispatch, check_report, memo
from .directory import Directory
from .meter import PATH, Meter, seal
from .protocol import (
    FEE,
    NETWORK,
    RESOURCE,
    Denied,
    canonical,
    decode,
    digest,
    encode,
    identifier,
    offer,
    require,
    units,
    verify,
)
from .quotes import CHECKOUT, PROVIDERS, fresh, payment, validate


def approve(path, request_id, total, payee):
    """Local operator-only command. No HTTP or MCP equivalent."""
    with closing(sqlite3.connect(path)) as db, db:
        changed = db.execute(
            """UPDATE purchases SET status='approved', approved_until=?
            WHERE id=? AND total=? AND payee=? AND status IN ('approval_required','approved')""",
            (int(time.time()) + 300, identifier(request_id), units(total), payee),
        )
        require(changed.rowcount == 1, "no matching approval request")


class Gateway:
    def __init__(self, chain, db_path, key, port, payee, price, auto_limit, report):
        self.chain = chain
        self.path, self.key = db_path, key
        self.report = canonical(json.loads(report))
        self.quote = offer(port, chain.payer, payee, price, digest(self.report))
        self.host = f"127.0.0.1:{port}"
        self.price, self.payee = price, payee
        self.auto_limit = units(auto_limit)
        self.port = port
        self.lock = threading.Lock()
        with closing(self.connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS purchases (
                id TEXT PRIMARY KEY, binding TEXT NOT NULL, total INTEGER NOT NULL,
                payee TEXT NOT NULL, status TEXT NOT NULL, approved_until INTEGER,
                txhash TEXT UNIQUE, receipt TEXT)""")

            history.initialize(db)

    def history(self, provider):
        with closing(self.connect()) as db:
            return history.history(db, self.chain.payer, provider)

    def connect(self):
        db = sqlite3.connect(self.path, timeout=20)
        db.row_factory = sqlite3.Row
        return db

    def budget(self, request):
        return JSONResponse({**self.chain.budget(), "automaticLimit": self.auto_limit})

    def status(self, request):
        with closing(self.connect()) as db:
            row = db.execute(
                "SELECT * FROM purchases WHERE id=?",
                (identifier(request.path_params["id"]),),
            ).fetchone()
            if not row:
                return JSONResponse({"status": "unknown"}, 404)
            status = row["status"]
            if status == "approved" and row["approved_until"] <= time.time():
                status = "approval_required"
            return JSONResponse(
                {
                    "status": status,
                    "transaction": row["txhash"],
                    "total": row["total"],
                    "payTo": row["payee"],
                    "receipt": json.loads(row["receipt"]) if row["receipt"] else None,
                }
            )

    def resource(self, request):
        header = request.headers.get("payment-signature")
        if not header:
            return JSONResponse(
                self.quote, 402, headers={"PAYMENT-REQUIRED": encode(self.quote)}
            )
        with self.lock, closing(self.connect()) as db:
            request_id, expires = verify(self.key, self.quote, header)
            return self.purchase(db, request_id, expires, self.quote, self.report)

    def checkout(self, request):
        header = request.headers.get("payment-signature")
        try:
            selected = decode(header)["accepted"]["extra"]["providerQuote"]
            require(isinstance(selected, dict), "invalid offer")
            provider, report = request.app.state.directory.resolve(selected["sigil"])
            fields = validate(
                provider, selected, self.chain.payer, self.key.public_bytes_raw().hex()
            )
            challenge = payment(self.port, selected)
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise Denied("invalid provider offer") from exc
        with self.lock, closing(self.connect()) as db:
            request_id, expires = verify(self.key, challenge, header)
            require(fields["requestId"] == request_id, "order mismatch")
            return self.purchase(
                db,
                request_id,
                min(expires, fields["expiresAt"]),
                challenge,
                report,
                request.app.state.directory,
                provider,
            )

    def purchase(
        self, db, request_id, expires, challenge, report, directory=None, provider=None
    ):
        # The selected offer is request-local. Direct checkout and other
        # concurrent orders must never observe another provider's terms.
        binding = digest(canonical(challenge) + self.key.public_bytes_raw())
        terms = challenge["accepts"][0]
        price, payee = int(terms["amount"]), terms["payTo"]
        total = price + FEE
        with db:
            # Serialize claims across processes. No payment submission inside this transaction.
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                """INSERT OR IGNORE INTO purchases(id,binding,total,payee,status)
                           VALUES (?,?,?,?,'approval_required')""",
                (request_id, binding, total, payee),
            )
            row = db.execute(
                "SELECT * FROM purchases WHERE id=?", (request_id,)
            ).fetchone()
            require(
                row["binding"] == binding,
                "request ID already bound to other terms",
            )
            bid = terms["extra"].get("providerQuote")
            statement = None
            if row["status"] in ("failed", "mismatch"):
                return JSONResponse({"status": row["status"]}, 409)
            txhash = row["txhash"]
            if bid and txhash:
                evidence = db.execute(
                    "SELECT report,statement FROM deliveries WHERE id=?", (request_id,)
                ).fetchone()
                if evidence:
                    report = evidence["report"]
                    statement = json.loads(evidence["statement"])
                    check_report(provider, bid, statement, report)
                else:
                    # Older transactions have no dispatch commitment.
                    require(bid["sha256"] == digest(report), "report changed")
            if row["status"] == "settled":
                return self.deliver(report, json.loads(row["receipt"]))
            if not txhash:
                needs_approval = total > self.auto_limit
                if bid:
                    fresh(bid["expiresAt"])
                    require(bid["sha256"] == digest(report), "report changed")
                    needs_approval |= history.history(db, self.chain.payer, provider)[
                        "requiresApproval"
                    ]
                if needs_approval and (row["approved_until"] or 0) <= time.time():
                    return JSONResponse(
                        {"status": "approval_required", "total": total}, 403
                    )
                budget = self.chain.budget()
                require(
                    total <= budget["availableTotal"], "insufficient delegated budget"
                )
                if bid:
                    statement = directory.dispatch(provider, bid)
                    if not check_dispatch(provider, bid, statement):
                        history.stage(db, bid, statement, None)
                        db.execute(
                            "UPDATE purchases SET status='mismatch' WHERE id=?",
                            (request_id,),
                        )
                        return JSONResponse({"status": "mismatch"}, 409)
                    require(statement["size"] == len(report), "wrong report size")
                    history.stage(db, bid, statement, report)
                txhash, raw = self.chain.prepare(
                    payee,
                    price,
                    memo(statement)
                    if statement
                    else "conclave:" + digest((binding + request_id).encode()),
                    budget["height"],
                )
                deadline = (
                    min(expires, row["approved_until"]) if needs_approval else expires
                )
                require(time.time() < deadline, "authorization timed out")
                db.execute(
                    "UPDATE purchases SET status='pending',txhash=? WHERE id=?",
                    (txhash, request_id),
                )
        # Persist the exact hash BEFORE submission. An unknown outcome can only
        # be reconciled by lookup. Never create a replacement transfer.
        if not row["txhash"]:
            self.chain.broadcast(txhash, raw)
        result = self.chain.confirm(txhash)
        if result is None:
            return JSONResponse({"status": "pending", "transaction": txhash}, 202)
        height, code = result
        with db:
            if code:
                db.execute(
                    "UPDATE purchases SET status='failed' WHERE id=?", (request_id,)
                )
                return JSONResponse({"status": "failed"}, 409)
            receipt = {
                "success": True,
                "network": NETWORK,
                "transaction": txhash,
                "payer": self.chain.payer,
                "amount": str(price),
                "extra": {
                    **terms["extra"],
                    **({"dispatch": statement} if statement else {}),
                    "height": str(height),
                    "payTo": payee,
                    "requestId": request_id,
                },
            }
            db.execute(
                "UPDATE purchases SET status='settled',receipt=? WHERE id=?",
                (json.dumps(receipt), request_id),
            )
        return self.deliver(report, receipt)

    @staticmethod
    def deliver(report, receipt):
        return Response(
            report,
            media_type="application/json",
            headers={"PAYMENT-RESPONSE": encode(receipt)},
        )

    def app(self, meter=None, directory=None):
        app = Starlette(
            routes=[
                Route(RESOURCE, self.resource, methods=["GET"]),
                Route("/v1/budget", self.budget, methods=["GET"]),
                Route("/v1/receipts/{id}", self.status, methods=["GET"]),
            ]
        )

        if directory is not None:
            app.state.directory = directory
            app.state.gateway = self
            app.router.routes.extend(
                [
                    Route(
                        DELIVERIES + "{id}", history.delivery, methods=["GET", "POST"]
                    ),
                    Route(
                        PROVIDERS + "/{sigil}/reputation",
                        history.reputation,
                        methods=["GET"],
                    ),
                    Route(PROVIDERS, directory.discover, methods=["GET"]),
                    Route(
                        PROVIDERS + "/{sigil}/quote", directory.relay, methods=["GET"]
                    ),
                    Route(CHECKOUT, self.checkout, methods=["GET"]),
                ]
            )
        if meter is not None:
            app.router.routes.append(Route(PATH, meter.handle, methods=["GET"]))

        async def protect(request, call_next):
            if request.headers.get("host") != self.host or "origin" in request.headers:
                return Response(status_code=403)
            if (
                request.method != "GET"
                and not (
                    request.method == "POST" and request.url.path.startswith(DELIVERIES)
                )
            ) or request.url.query:
                return Response(status_code=405)
            try:
                response = await call_next(request)
            except Denied as exc:
                response = JSONResponse({"error": str(exc)}, 403)
            except (
                httpx.HTTPError,
                subprocess.SubprocessError,
                OSError,
                RuntimeError,
                sqlite3.Error,
                KeyError,
                ValueError,
            ):
                response = JSONResponse(
                    {
                        "error": "unavailable, check receipt and retry with the same request ID"
                    },
                    503,
                )
            response.headers["Cache-Control"] = "no-store"
            return response

        app.add_middleware(BaseHTTPMiddleware, dispatch=protect)
        return app


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("seal").add_argument("channel")
    auth = sub.add_parser("approve")
    auth.add_argument("request_id")
    auth.add_argument("total", type=int)
    auth.add_argument("payee")
    serve = sub.add_parser("serve")
    serve.add_argument("--home", type=Path, required=True)
    serve.add_argument("--rpc-port", type=int, default=26657)
    serve.add_argument("--port", type=int, default=8402)
    serve.add_argument("--payer", required=True)
    serve.add_argument("--payee", required=True)
    serve.add_argument("--agent-public-key", required=True)
    serve.add_argument("--price", type=int, required=True)
    serve.add_argument("--auto-limit", type=int, required=True)
    serve.add_argument("--report", type=Path, required=True)
    serve.add_argument("--api-port", type=int)
    serve.add_argument("--providers", type=Path)
    serve.add_argument("--channel")
    serve.add_argument("--channel-code", type=Path)
    args = parser.parse_args()
    if args.action == "seal":
        print(json.dumps(seal(args.db, args.channel)))
        return
    if args.action == "approve":
        return approve(args.db, args.request_id, args.total, args.payee)
    chain = Devnet(args.home, args.rpc_port, args.payer)
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(args.agent_public_key))
    gateway = Gateway(
        chain,
        args.db,
        key,
        args.port,
        args.payee,
        args.price,
        args.auto_limit,
        args.report.read_bytes(),
    )
    meter = None
    if args.channel or args.channel_code:
        require(
            args.channel and args.channel_code,
            "channel address and code are both required",
        )
        meter = Meter(
            gateway, args.channel, digest(args.channel_code.read_bytes()), args.api_port
        )
    directory = Directory(args.providers, args.api_port) if args.providers else None
    uvicorn.run(
        gateway.app(meter, directory),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
    )
