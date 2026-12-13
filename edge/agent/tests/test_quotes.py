import base64
import json
import time
from contextlib import nullcontext
from types import SimpleNamespace

import httpx
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from nacl.public import PrivateKey
from starlette.testclient import TestClient

from conclave_agent.client import Agent
from conclave_agent.directory import Directory
from conclave_agent.gateway import Gateway, approve
from conclave_agent.protocol import Denied, authorize, canonical, decode, digest, encode
from conclave_agent.provider import Provider
from conclave_agent.quotes import (
    CHECKOUT,
    PREFIX,
    ciphertext,
    inquiry,
    listing,
    payment,
    unseal,
)

PAYER = "conc1" + "a" * 38
PAYEE = "conc1" + "c" * 38
DIRECT = "conc1" + "d" * 38
ORDER = "private-order-0001"
SERVICE = "weather.daily"
SIGIL = "a" * 64
REPORT = b'{"sample":24}'


class LocalChain:
    payer = PAYER
    available = 1200

    def __init__(self):
        self.sent = []

    def budget(self):
        return {"availableTotal": self.available, "height": 21, "payer": self.payer}

    def prepare(self, payee, price, memo, height):
        assert ORDER not in memo and payee not in memo
        return digest(memo.encode()).upper(), (payee, price)

    def broadcast(self, txhash, raw):
        self.sent.append(raw)

    def confirm(self, txhash):
        return 22, 0


@pytest.fixture
def market(tmp_path, monkeypatch):
    key = Ed25519PrivateKey.generate()
    merchant = Ed25519PrivateKey.generate()
    box = PrivateKey.generate()
    doc = listing(
        PAYEE,
        SERVICE,
        18403,
        merchant.public_key().public_bytes_raw().hex(),
        bytes(box.public_key).hex(),
    )
    provider = Provider(doc, merchant, box, SIGIL, key.public_key(), 460, REPORT)
    record = {
        "id": SIGIL,
        "controller_addr": PAYEE,
        "metadata_uri": PREFIX + base64.b64encode(canonical(doc)).decode(),
        "did_doc_hash": base64.b64encode(
            bytes.fromhex(digest(canonical(doc)))
        ).decode(),
    }
    (tmp_path / "report.json").write_bytes(REPORT)
    path = tmp_path / "providers.json"
    path.write_text(
        json.dumps(
            [{"sigil": SIGIL, "payTo": PAYEE, "port": 18403, "report": "report.json"}]
        )
    )
    directory = Directory(path, 1517)
    chain = LocalChain()
    db = tmp_path / "gateway.sqlite"
    gateway = Gateway(chain, db, key.public_key(), 8402, DIRECT, 999, 1100, b"{}")
    client = TestClient(
        gateway.app(directory=directory), base_url="http://127.0.0.1:8402"
    )
    agent = Agent(8402, PAYER, DIRECT, 1100, key)
    agent._get = lambda path, headers=None: client.get(path, headers=headers)
    agent._post = lambda path, headers: client.post(path, headers=headers)
    ledger = {}
    wire = []

    def route(request):
        if request.url.port == 1517:
            if request.url.path.endswith("/node_info"):
                return httpx.Response(
                    200, json={"default_node_info": {"network": "conclave-dev-1"}}
                )
            if "/txs/" in request.url.path:
                return httpx.Response(200, json=ledger)
            if request.url.path.endswith("/reputation"):
                return httpx.Response(
                    200, json={"reputation": {"sigil_id": SIGIL, "score": "0"}}
                )
            assert request.url.path == "/conclave/sigil/v1/sigils/" + SIGIL
            return httpx.Response(200, json={"sigil": record})
        if request.url.path == "/dispatch":
            statement = provider.attest(decode(request.headers["Delivery-Quote"]))
            return httpx.Response(
                200, headers={"Delivery-Statement": encode(statement)}
            )
        assert str(request.url) == "http://127.0.0.1:18403/quote"
        packet = request.headers["Quote-Request"]
        answer = provider.respond(packet)
        wire.append((packet, answer))
        return httpx.Response(200, headers={"Quote-Response": answer})

    # Replace outbound node and provider traffic, keeping the actual ASGI gateway.
    transport = httpx.MockTransport(route)

    def api(**kwargs):
        return httpx.Client(transport=transport, **kwargs)

    def stream(method, url, headers, **kwargs):
        with api(**kwargs) as outbound:
            return outbound.request(method, url, headers=headers)

    monkeypatch.setattr(
        "conclave_agent.directory.httpx",
        SimpleNamespace(
            Client=api,
            stream=lambda *a, **kw: nullcontext(stream(*a, **kw)),
            HTTPError=httpx.HTTPError,
        ),
    )
    monkeypatch.setattr("conclave_agent.history.httpx", SimpleNamespace(Client=api))
    monkeypatch.setattr("conclave_agent.delivery.httpx", SimpleNamespace(Client=api))
    return SimpleNamespace(
        ledger=ledger,
        agent=agent,
        provider=provider,
        record=record,
        wire=wire,
        chain=chain,
        gateway=gateway,
        db=db,
        directory=directory,
    )


def test_private_transport_and_caps(market):
    a = market.agent
    assert not a.quotes("other", ORDER, 1000)["offers"]
    assert not market.wire
    blocked = a.quotes(SERVICE, ORDER, 460)
    assert blocked == {"offers": [], "overLimit": 1, "unavailable": []}
    bid = a.quotes(SERVICE, ORDER, 461)["offers"][0]
    assert bid["amount"] == 460 and bid["fee"] == 1
    assert not market.chain.sent
    assert market.wire[0][0] != market.wire[1][0]
    for request, response in market.wire:
        assert len(ciphertext(request)) == len(ciphertext(response)) == 1072
        assert ORDER.encode() not in ciphertext(request)
        assert b'"amount":460' not in ciphertext(response)
        plaintext = unseal(market.provider.box, request)
        assert set(plaintext) == set(
            inquiry(
                market.provider.doc,
                PAYER,
                bid["agent"],
                ORDER,
                bid["replyKey"],
                bid["expiresAt"],
            )
        ) | {"signature"}
        with pytest.raises(Denied):
            unseal(market.provider.box, response)
        with pytest.raises(Denied):
            unseal(PrivateKey.generate(), request)
    with pytest.raises(Denied):
        a.accept(bid, 460)
    paid = a.accept(bid, 461)
    assert paid["report"] == {"sample": 24} and a.accept(bid, 461) == paid
    assert market.chain.sent == [(PAYEE, 460)]


def test_reject_wrong_buyer_and_corrupted_request(market):
    a = market.agent
    a.key = Ed25519PrivateKey.generate()
    assert a.quotes(SERVICE, ORDER, 800)["unavailable"] == [SIGIL]
    with pytest.raises(Denied):
        market.provider.respond(base64.b64encode(bytes(1072)).decode())
    assert not market.chain.sent


@pytest.mark.parametrize(
    "change",
    [
        {"controller_addr": DIRECT},
        {"did_doc_hash": "AAAA"},
        {"metadata_uri": "https://example.invalid"},
        {"id": "e" * 64},
    ],
)
def test_stale_identity_blocks_checkout(market, change):
    bid = market.agent.quotes(SERVICE, ORDER, 800)["offers"][0]
    market.record.update(change)
    assert market.agent.discover(SERVICE) == {"providers": [], "unavailable": [SIGIL]}
    with pytest.raises(Denied):
        market.agent.accept(bid, 800)
    assert not market.chain.sent


def test_gateway_rechecks_even_with_a_valid_buyer_signature(market):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    for patch in [
        {"amount": 1},
        {"payTo": DIRECT},
        {"fee": 0},
        {"service": "other"},
        {"sigil": "b" * 64},
        {"agent": "d" * 64},
        {"requestId": ORDER + "x"},
    ]:
        altered = {**bid, **patch}
        header = authorize(a.key, payment(a.port, altered), ORDER)
        assert a._get(CHECKOUT, {"Payment-Signature": header}).status_code == 403
    header = authorize(a.key, payment(a.port, bid), ORDER + "x")
    assert a._get(CHECKOUT, {"Payment-Signature": header}).status_code == 403
    assert not market.chain.sent


def test_expired_and_already_settled(market, monkeypatch):
    a = market.agent
    settled = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    stale = a.quotes(SERVICE, ORDER + "x", 800)["offers"][0]
    result = a.accept(settled, 800)
    monkeypatch.setattr(time, "time", lambda: stale["expiresAt"] + 1)
    header = authorize(a.key, payment(a.port, stale), ORDER + "x")
    assert a._get(CHECKOUT, {"Payment-Signature": header}).status_code == 403
    assert a.accept(settled, 800) == result
    assert len(market.chain.sent) == 1


def test_report_and_request_binding(market):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    market.provider.sha = "b" * 64
    wrong_report = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    with pytest.raises(ValueError, match="403"):
        a.accept(wrong_report, 800)
    assert not market.chain.sent
    market.provider.sha = bid["sha256"]
    fresh = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    a.accept(bid, 800)
    with pytest.raises(ValueError, match="403"):
        a.accept(fresh, 800)
    assert len(market.chain.sent) == 1


def test_approval_and_chain_budget(market):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    market.gateway.auto_limit = 400
    with pytest.raises(ValueError, match="403"):
        a.accept(bid, 800)
    with pytest.raises(Denied):
        approve(market.db, ORDER, 461, DIRECT)
    approve(market.db, ORDER, 461, PAYEE)
    market.chain.available = 460
    with pytest.raises(ValueError, match="403"):
        a.accept(bid, 800)
    assert not market.chain.sent
    market.chain.available = 461
    assert a.accept(bid, 800)["receipt"]["extra"]["payTo"] == PAYEE


def test_replayed_quote_cannot_be_used_for_new_inquiry(market, monkeypatch):
    first = market.agent.quotes(SERVICE, ORDER, 800)
    assert len(first["offers"]) == 1
    response = market.wire[0][1]
    monkeypatch.setattr(market.provider, "respond", lambda packet: response)
    assert market.agent.quotes(SERVICE, ORDER, 800) == {
        "offers": [],
        "overLimit": 0,
        "unavailable": [SIGIL],
    }
    assert not market.chain.sent


def test_direct_and_market_orders_share_one_idempotency_domain(market):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    a.accept(bid, 461)
    with pytest.raises(ValueError, match="403"):
        a.buy(ORDER, 1000)
    assert a.quote()["accepts"][0]["payTo"] == DIRECT
    assert market.chain.sent == [(PAYEE, 460)]


def test_signed_mismatch_requires_approved_recovery(market):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    market.provider.report = b'{"sample":99}'
    for _ in range(2):
        with pytest.raises(ValueError, match="409"):
            a.accept(bid, 800)
    assert a.receipt(ORDER)["transaction"] is None
    assert a.discover(SERVICE)["providers"][0]["history"] == {
        "verified": 0,
        "unconfirmed": 0,
        "mismatched": 1,
        "requiresApproval": True,
    }
    market.provider.report = REPORT
    retry = a.quotes(SERVICE, ORDER + "-2", 800)["offers"][0]
    with pytest.raises(ValueError, match="403"):
        a.accept(retry, 800)
    assert not market.chain.sent
    approve(market.db, retry["requestId"], 461, PAYEE)
    a.accept(retry, 800)
    reputation = a.reputation(SIGIL)
    assert reputation["chain"]["score"] == "0"
    assert reputation["local"] == {
        "verified": 1,
        "unconfirmed": 0,
        "mismatched": 1,
        "requiresApproval": False,
    }
    assert market.chain.sent == [(PAYEE, 460)]


def test_outage_replay_and_bad_signature_are_neutral(market, monkeypatch):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    other = a.quotes(SERVICE, ORDER + "-other", 800)["offers"][0]
    replay = market.provider.attest(other)
    forged = {**market.provider.attest(bid), "sha256": "a" * 64}

    def outage(bid):
        raise httpx.ConnectError("offline")

    for response in (lambda _: replay, lambda _: forged, outage):
        monkeypatch.setattr(market.provider, "attest", response)
        with pytest.raises(ValueError, match="403|503"):
            a.accept(bid, 800)
    assert not market.chain.sent
    assert not any(a.reputation(SIGIL)["local"].values())


def test_pending_then_interrupted_ack_and_cached_recovery(market, monkeypatch):
    from conclave_agent.delivery import DELIVERIES, received
    from conclave_agent.quotes import signed

    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    with monkeypatch.context() as m:
        m.setattr(market.chain, "confirm", lambda _: None)
        with pytest.raises(ValueError, match="202"):
            a.accept(bid, 800)
    assert not any(a.reputation(SIGIL)["local"].values())
    with monkeypatch.context() as m:
        m.setattr(a, "_post", lambda *args: httpx.Response(503))
        with pytest.raises(Denied, match="retry the same offer"):
            a.accept(bid, 800)
    receipt = a.receipt(ORDER)["receipt"]
    fields = received(receipt)
    for ack in (
        signed(market.provider.key, fields),
        signed(a.key, {**fields, "height": "123"}),
    ):
        assert (
            a._post(DELIVERIES + ORDER, {"Delivery-Ack": encode(ack)}).status_code
            == 403
        )
    assert a._get(DELIVERIES + ORDER).status_code == 403
    assert a.reputation(SIGIL)["local"]["unconfirmed"] == 1
    entry, _ = market.directory.entries[SIGIL]
    market.directory.entries[SIGIL] = (entry, b"{}")
    monkeypatch.setattr(
        market.provider, "attest", lambda _: pytest.fail("second dispatch")
    )
    paid = a.accept(bid, 800)
    assert paid["report"] == json.loads(REPORT)
    assert paid == a.accept(bid, 800)
    assert market.chain.sent == [(PAYEE, 460)]
    assert a.reputation(SIGIL)["local"] == {
        "verified": 1,
        "unconfirmed": 0,
        "mismatched": 0,
        "requiresApproval": False,
    }


def test_no_ack_for_changed_content(market, monkeypatch):
    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    original = a._get

    def corrupt(path, headers=None):
        response = original(path, headers)
        if path == CHECKOUT:
            return httpx.Response(200, content=b"{}", headers=response.headers)
        return response

    monkeypatch.setattr(a, "_get", corrupt)
    with pytest.raises(Denied, match="invalid receipt or report"):
        a.accept(bid, 800)
    assert a.reputation(SIGIL)["local"]["unconfirmed"] == 1


def test_reverify_against_node_and_reject_unrelated_payment(market):
    from copy import deepcopy

    from conclave_agent.delivery import memo, verify_purchase

    a = market.agent
    bid = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    paid = a.accept(bid, 800)
    receipt = paid["receipt"]
    txhash = receipt["transaction"]
    commitment = memo(receipt["extra"]["dispatch"])
    assert digest(commitment.encode()).upper() == txhash
    body = {
        "memo": commitment,
        "messages": [
            {
                "@type": "/cosmos.bank.v1beta1.MsgSend",
                "from_address": PAYER,
                "to_address": PAYEE,
                "amount": [{"amount": "460", "denom": "uusdc"}],
            }
        ],
    }
    fee = {"amount": [{"denom": "uusdc", "amount": "1"}]}
    outcome = {"txhash": txhash, "code": 0, "height": "22"}
    market.ledger.update(
        tx={"body": body, "auth_info": {"fee": fee}}, tx_response=outcome
    )
    assert a.verify_delivery(ORDER)["transaction"] == txhash
    for obj, field, value in [
        (body, "memo", ""),
        (body, "messages", body["messages"] * 2),
        (body["messages"][0], "to_address", DIRECT),
        (fee, "amount", []),
        (fee, "granter", DIRECT),
        (outcome, "height", "21"),
        (outcome, "code", 1),
        (outcome, "txhash", "A" * 64),
    ]:
        original = obj.get(field)
        obj[field] = value
        with pytest.raises(Denied):
            verify_purchase(paid, 1517)
        obj[field] = original
    for path in [
        ("report", "sample"),
        ("acknowledgement", "signature"),
        ("receipt", "amount"),
        ("receipt", "extra", "dispatch", "signature"),
        ("receipt", "extra", "providerQuote", "signature"),
    ]:
        copy = deepcopy(paid)
        obj = copy
        for key in path[:-1]:
            obj = obj[key]
        obj[path[-1]] = "changed"
        with pytest.raises(Denied):
            verify_purchase(copy, 1517)


def test_late_ack_cannot_clear_newer_mismatch(market, monkeypatch):
    a = market.agent
    first = a.quotes(SERVICE, ORDER, 800)["offers"][0]
    with monkeypatch.context() as m:
        m.setattr(a, "_post", lambda *args: httpx.Response(503))
        with pytest.raises(Denied, match="retry the same offer"):
            a.accept(first, 800)
    second = a.quotes(SERVICE, ORDER + "-2", 800)["offers"][0]
    market.provider.report = b"{}"
    with pytest.raises(ValueError, match="409"):
        a.accept(second, 800)
    a.accept(first, 800)
    assert a.reputation(SIGIL)["local"] == {
        "verified": 1,
        "unconfirmed": 0,
        "mismatched": 1,
        "requiresApproval": True,
    }
    assert market.chain.sent == [(PAYEE, 460)]
