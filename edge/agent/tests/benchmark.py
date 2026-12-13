"""Compare eight ordinary payments with eight cumulative report units."""

import json
import os
import sys
from pathlib import Path
from time import perf_counter

from conclave_agent.chain import Devnet
from conclave_agent.client import Agent

agent = Agent.from_env()
channel = os.environ["CONCLAVE_CHANNEL"]
n = int(os.environ["CONCLAVE_UNITS"])
chain = Devnet(Path(os.environ["CONCLAVED_HOME"]), int(sys.argv[1]), agent.payer)
start = perf_counter()
hashes = [
    agent.buy(f"direct-comparison-{i}", 11)["receipt"]["transaction"] for i in range(n)
]
elapsed = perf_counter() - start
assert len(set(hashes)) == n
gas = sum(int(json.loads(chain.cli("query", "tx", h))["gas_used"]) for h in hashes)
print(f"Direct calls {n}, gas {gas}, elapsed {elapsed:.3f}s", flush=True)
start = perf_counter()
for i in range(1, n + 1):
    result = agent.use(channel, i, n * 10)
    assert result["cumulative"] == 10 * i and result["report"]["observations"] == 24
elapsed = perf_counter() - start
assert agent.channel()["sequence"] == n
print(f"Metered calls {n}, elapsed {elapsed:.3f}s before settlement", flush=True)
