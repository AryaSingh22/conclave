import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.testclient import TestClient
from x402.schemas import PaymentPayload

from conclave_agent.chain import limits
from conclave_agent.client import Agent
from conclave_agent.gateway import Gateway, approve
from conclave_agent.protocol import RESOURCE, Denied, authorize, decode, encode

PAYER = "conc1" + "a" * 38
PAYEE = "conc1" + "c" * 38
ID = "user-request-0001"
TX = "D" * 64


class Chain:
    payer = PAYER
    available = 1001
    submissions = 0
    result = (21, 0)
    lost_response = False

    def budget(self):
        return {"height": 19, "availableTotal": self.available, "payer": PAYER}

    def prepare(self, payee, price, memo, height):
        assert payee == PAYEE and price == 1000 and memo.startswith("conclave:")
        return TX, "signed"

    def broadcast(self, txhash, encoded):
        self.submissions += 1
        assert txhash == TX and encoded == "signed"
        if self.lost_response:
            raise TimeoutError

    def confirm(self, txhash):
        assert txhash == TX
        return self.result


@pytest.fixture
def setup(tmp_path):
    chain = Chain()
    key = Ed25519PrivateKey.generate()
    db = tmp_path / "ledger.sqlite"

    def make(auto=1100, content=b'{"value":42}'):
        gateway = Gateway(chain, db, key.public_key(), 8402, PAYEE, 1000, auto, content)
        client = TestClient(gateway.app(), base_url="http://127.0.0.1:8402")
        agent = Agent(8402, PAYER, PAYEE, 1100, key)
        agent._get = lambda path, headers=None: client.get(path, headers=headers)
        return agent

    return chain, make, db


def test_wire_and_restart(setup):
    chain, make, _ = setup
    agent = make()
    assert agent.budget()["automaticLimit"] == 1100
    header = authorize(agent.key, agent.quote(), ID)
    assert PaymentPayload.model_validate(decode(header)).accepted.pay_to == PAYEE
    result = agent.buy(ID, 1001)
    assert result["report"] == {"value": 42}
    assert result["receipt"]["transaction"] == TX
    assert agent.receipt(ID)["receipt"] == result["receipt"]
    chain.available = 0
    assert make().buy(ID, 1001) == result
    with pytest.raises(ValueError, match="403"):
        make(content=b"{}").buy(ID, 1001)
    assert chain.submissions == 1


def test_concurrent_claims(setup):
    chain, make, _ = setup
    agents = [make(), make()]
    with ThreadPoolExecutor(2) as executor:
        results = list(executor.map(lambda a: a.buy(ID, 1001), agents))
    assert results[0] == results[1]
    assert chain.submissions == 1


@pytest.mark.parametrize("limit", [0, -1, 1000, 1.1, True, "1001", 2**53])
def test_inclusive_ceiling(setup, limit):
    chain, make, _ = setup
    with pytest.raises(Denied):
        make().buy(ID, limit)
    assert chain.submissions == 0


def test_operator_and_chain_caps(setup):
    chain, make, _ = setup
    agent = make()
    agent.max_total = 1000
    with pytest.raises(Denied):
        agent.buy(ID, 1001)
    chain.available = 1000
    with pytest.raises(ValueError, match="403"):
        make().buy(ID, 1001)
    assert chain.submissions == 0


def test_approval_bound_to_one_order(setup):
    chain, make, db = setup
    agent = make(auto=999)
    with pytest.raises(ValueError, match="403"):
        agent.buy(ID, 1001)
    assert agent.receipt(ID)["status"] == "approval_required"
    for args in [(ID, 1000, PAYEE), (ID, 1001, PAYER), (ID + "x", 1001, PAYEE)]:
        with pytest.raises(Denied):
            approve(db, *args)
    assert chain.submissions == 0
    approve(db, ID, 1001, PAYEE)
    assert agent.buy(ID, 1001)["receipt"]["transaction"] == TX
    with pytest.raises(ValueError, match="403"):
        agent.buy(ID + "x", 1001)
    assert chain.submissions == 1


@pytest.mark.parametrize("error", [False, True])
def test_uncertain_transfer_reconciles_without_resubmitting(setup, error):
    chain, make, _ = setup
    chain.result = None
    chain.lost_response = error
    with pytest.raises(ValueError, match="503" if error else "202"):
        make().buy(ID, 1001)
    assert make().receipt(ID)["status"] == "pending"
    chain.result = (22, 0)
    assert make().buy(ID, 1001)["receipt"]["extra"]["height"] == "22"
    assert chain.submissions == 1


def test_failed_commit_never_delivers(setup):
    chain, make, _ = setup
    chain.result = (22, 5)
    for _ in range(2):
        with pytest.raises(ValueError, match="409"):
            make().buy(ID, 1001)
    assert make().receipt(ID)["status"] == "failed"
    assert chain.submissions == 1


def test_bad_signatures_and_wrong_terms(setup, monkeypatch):
    chain, make, _ = setup
    agent = make()
    quote = agent.quote()
    valid = authorize(agent.key, quote, ID)
    tampered = decode(valid)
    tampered["payload"]["requestId"] += "x"
    invalid = [
        "bad",
        encode({}),
        encode(tampered),
        authorize(Ed25519PrivateKey.generate(), quote, ID),
    ]
    for key, value in [
        ("payTo", PAYER),
        ("network", "cosmos:other"),
        ("amount", "1"),
        ("asset", "uclv"),
    ]:
        changed = agent.quote()
        changed["accepts"][0][key] = value
        invalid.append(authorize(agent.key, changed, ID))
    for header in invalid:
        assert agent._get(RESOURCE, {"PAYMENT-SIGNATURE": header}).status_code == 403
    now = int(time.time())
    for offset in [61, -5]:
        monkeypatch.setattr(time, "time", lambda delta=offset: now + delta)
        assert agent._get(RESOURCE, {"PAYMENT-SIGNATURE": valid}).status_code == 403
    assert chain.submissions == 0


def test_wrong_merchant_and_changed_delivery(setup):
    chain, make, _ = setup
    agent = make()
    agent.payee = "conc1" + "d" * 38
    with pytest.raises(Denied):
        agent.buy(ID, 1001)
    assert chain.submissions == 0
    agent = make()
    original = agent._get

    def changed(path, headers=None):
        result = original(path, headers)
        if headers:
            result._content = b'{"changed":true}'
        return result

    agent._get = changed
    with pytest.raises(Denied):
        agent.buy(ID, 1001)
    assert make().buy(ID, 1001)["report"] == {"value": 42}
    assert chain.submissions == 1


def test_mandate_and_window():
    def coins(amount):
        return [{"amount": str(amount), "denom": "uusdc"}]

    m = {
        "grantee_addr": PAYER,
        "expiry_height": "99",
        "fee_denoms": ["uusdc"],
        "allowed_msg_types": ["/cosmos.bank.v1beta1.MsgSend"],
        "window_blocks": "10",
        "window_start_height": "10",
        "window_spent": coins(400),
        "outstanding_commitment": coins(200),
        "spend_ceiling_window": coins(1200),
        "spend_ceiling_per_tx": coins(900),
    }
    assert limits(m, PAYER, 19, 1500)["availableTotal"] == 600
    assert limits(m, PAYER, 20, 1500)["windowRemaining"] == 1000
    assert limits(m, PAYER, 20, 1500)["availableTotal"] == 900
    assert limits(m, PAYER, 20, 500)["availableTotal"] == 500
    for change in [
        {"revoked": True},
        {"grantee_addr": PAYEE},
        {"expiry_height": "21"},
        {"allowed_msg_types": []},
        {"fee_denoms": []},
        {"fee_sponsor": PAYEE},
    ]:
        with pytest.raises(Denied):
            limits({**m, **change}, PAYER, 20, 1500)


def test_slow_confirmation_uses_same_transaction(setup):
    chain, make, _ = setup
    confirmations = iter([None, (30, 0)])
    chain.confirm = lambda txhash: next(confirmations)
    assert make().buy(ID, 1001)["receipt"]["extra"]["height"] == "30"
    assert chain.submissions == 1
