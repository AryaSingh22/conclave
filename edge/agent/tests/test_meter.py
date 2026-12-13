import base64
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from starlette.testclient import TestClient

from conclave_agent.client import Agent
from conclave_agent.gateway import Gateway
from conclave_agent.meter import PATH, Meter, seal, voucher
from conclave_agent.protocol import CHAIN, Denied, digest, encode

PAYER = "conc1" + "a" * 38
PAYEE = "conc1" + "c" * 38
CHANNEL = "conc1" + "d" * 58
REPORT = b'{"units":3}'
CHECKSUM = "e" * 64


class MeterChain:
    payer = PAYER
    admin = ""

    def __init__(self, key):
        self.state = {
            "chain": CHAIN,
            "height": 20,
            "balance": "30",
            "channel": {
                "closed_at_units": None,
                "payee": PAYEE,
                "terms": {
                    "payer": PAYER,
                    "key": base64.b64encode(key.public_bytes_raw()).decode(),
                    "price": 10,
                    "capacity": 3,
                    "expires": 100,
                    "sha256": digest(REPORT),
                },
            },
        }

    def cli(self, *args):
        if args[2] == "contract":
            return json.dumps(
                {
                    "contract_info": {
                        "creator": PAYEE,
                        "code_id": "1",
                        "admin": self.admin,
                    }
                }
            )
        if args[2] == "code-info":
            return json.dumps({"checksum": CHECKSUM})
        assert args[2:] == ("contract-state", "smart", CHANNEL, "{}")
        return json.dumps({"data": self.state})


@pytest.fixture
def setup(tmp_path):
    key = Ed25519PrivateKey.generate()
    chain = MeterChain(key.public_key())
    path = tmp_path / "channel.sqlite"

    def make(limit=30, checksum=CHECKSUM):
        gateway = Gateway(chain, path, key.public_key(), 8402, PAYEE, 10, limit, REPORT)
        meter = Meter(gateway, CHANNEL, checksum)
        client = TestClient(gateway.app(meter), base_url="http://127.0.0.1:8402")
        agent = Agent(8402, PAYER, PAYEE, 30, key)
        agent._get = lambda path, headers=None: client.get(path, headers=headers)
        return agent

    return make, chain, path


def test_idempotent_concurrent_delivery_and_settlement(setup):
    make, _, path = setup
    clients = [make(), make()]
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda c: c.use(CHANNEL, 1, 10), clients))
    assert results[0] == results[1]
    agent = make()
    assert agent.channel()["sequence"] == 1
    assert agent.use(CHANNEL, 2, 20)["cumulative"] == 20
    assert agent.use(CHANNEL, 1, 10) == results[0]
    claim = seal(path, CHANNEL)
    assert claim == seal(path, CHANNEL)
    assert claim["settle"]["units"] == 2
    agent.key.public_key().verify(
        base64.b64decode(claim["settle"]["signature"]),
        voucher(agent.channel()["terms"], 2),
    )
    assert make().use(CHANNEL, 2, 20)["cumulative"] == 20
    with pytest.raises(Denied):
        make().use(CHANNEL, 3, 30)


def test_caps_and_sequence(setup):
    make, _, path = setup
    agent = make(limit=19)
    with pytest.raises(Denied):
        seal(path, CHANNEL)
    for seq in [0, -1, True, "1", 1.5, 2, 4]:
        with pytest.raises(Denied):
            agent.use(CHANNEL, seq, 100)
    with pytest.raises(Denied):
        agent.use(CHANNEL, 1, 9)
    agent.use(CHANNEL, 1, 10)
    with pytest.raises(Denied):
        agent.use(CHANNEL, 2, 20)
    assert agent.channel()["sequence"] == 1


def test_bad_signature_and_server_side_checks(setup):
    make, chain, _ = setup
    agent = make()
    terms = agent.channel()["terms"]

    def send(seq, t=terms):
        signature = base64.b64encode(agent.key.sign(voucher(t, seq))).decode()
        return agent._get(
            PATH, {"Channel-Voucher": encode({"sequence": seq, "signature": signature})}
        ).status_code

    assert send(2) == 403
    assert send(1, {**terms, "price": 11}) == 403
    assert send(1, {**terms, "contract": "conc1" + "e" * 58}) == 403
    chain.state["balance"] = "29"
    assert send(1) == 403
    chain.state.update(balance="30", height=90)
    assert send(1) == 403
    chain.state["height"] = 21
    chain.state["channel"]["closed_at_units"] = 0
    assert send(1) == 403
    assert agent.channel()["sequence"] == 0


def test_instance_binding(setup):
    make, chain, _ = setup
    with pytest.raises(Denied):
        make(checksum="f" * 64)
    chain.admin = PAYEE
    with pytest.raises(Denied):
        make()
    chain.admin = ""
    chain.state["channel"]["terms"]["payer"] = PAYEE
    with pytest.raises(Denied):
        make()
