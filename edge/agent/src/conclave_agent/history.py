"""Local outcomes for one payer. Native Sigil reputation stays read-only."""

import json
from contextlib import closing

import httpx
from starlette.responses import JSONResponse

from .delivery import check_ack, verify_purchase
from .protocol import decode, identifier, require


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS deliveries (
        sequence INTEGER PRIMARY KEY, id TEXT UNIQUE NOT NULL REFERENCES purchases(id), payer TEXT NOT NULL,
        sigil TEXT NOT NULL, service TEXT NOT NULL, offer TEXT NOT NULL,
        statement TEXT NOT NULL, report BLOB, ack TEXT)""")
    db.execute(
        "CREATE INDEX IF NOT EXISTS by_provider ON deliveries(payer,sigil,service)"
    )


def stage(db, bid, statement, report):
    db.execute(
        """INSERT INTO deliveries(id,payer,sigil,service,offer,statement,report)
        VALUES(?,?,?,?,?,?,?)""",
        (
            bid["requestId"],
            bid["payer"],
            bid["sigil"],
            bid["service"],
            json.dumps(bid),
            json.dumps(statement),
            report,
        ),
    )


def history(db, payer, provider):
    # Compare staging order, so a late acknowledgement for an older purchase
    # cannot remove the approval gate after a newer contradiction.
    row = db.execute(
        """SELECT
        count(*) FILTER (WHERE status='settled' AND ack IS NOT NULL) AS verified,
        count(*) FILTER (WHERE status='settled' AND ack IS NULL) AS unconfirmed,
        count(*) FILTER (WHERE status='mismatch') AS mismatched,
        coalesce(max(d.sequence) FILTER (WHERE status='mismatch'),0) >
        coalesce(max(d.sequence) FILTER (WHERE status='settled' AND ack IS NOT NULL),0) AS gate
        FROM deliveries d JOIN purchases USING(id)
        WHERE payer=? AND sigil=? AND service=?""",
        (payer, provider["sigil"], provider["service"]),
    ).fetchone()
    counts = dict(row)
    counts["requiresApproval"] = bool(counts.pop("gate"))
    return counts


def reputation(request):
    directory = request.app.state.directory
    provider, _ = directory.resolve(request.path_params["sigil"])
    sigil = provider["sigil"]
    with httpx.Client(base_url=directory.api, trust_env=False, timeout=3) as api:
        chain = (
            api.get(f"/conclave/sigil/v1/sigils/{sigil}/reputation")
            .raise_for_status()
            .json()["reputation"]
        )
    require(chain["sigil_id"] == sigil, "unexpected reputation")
    return JSONResponse(
        {
            "sigil": sigil,
            "service": provider["service"],
            "chain": chain,
            "local": request.app.state.gateway.history(provider),
        }
    )


def delivery(request):
    gateway = request.app.state.gateway
    order = identifier(request.path_params["id"])
    with closing(gateway.connect()) as db, db:
        if request.method == "POST":
            db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT receipt, report, ack FROM purchases JOIN deliveries USING(id)
            WHERE id=? AND status='settled' AND payer=?""",
            (order, gateway.chain.payer),
        ).fetchone()
        require(row, "no settled delivery")
        receipt = json.loads(row["receipt"])
        if request.method == "POST":
            ack = decode(request.headers.get("Delivery-Ack"))
            check_ack(receipt, ack)
            db.execute(
                "UPDATE deliveries SET ack=? WHERE id=? AND ack IS NULL",
                (json.dumps(ack), order),
            )
            return JSONResponse({"acknowledged": True})
        require(row["ack"], "delivery unconfirmed")
        purchase = {
            "receipt": receipt,
            "report": json.loads(row["report"]),
            "acknowledgement": json.loads(row["ack"]),
        }
    return JSONResponse(verify_purchase(purchase, request.app.state.directory.api_port))
