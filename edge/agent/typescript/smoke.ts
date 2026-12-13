import assert from "node:assert/strict";
import { Agent } from "./index.ts";

const agent = Agent.fromEnv();
const id = "typescript-purchase-001";
await assert.rejects(agent.buy(id, 1000), /exceeds limit/);
const result = await agent.buy(id, 1001);
assert.equal(result.report.observations, 24);
assert.deepEqual(await agent.buy(id, 1001), result);
assert.equal((await agent.receipt(id)).status, "settled");
assert.equal((await agent.budget()).windowRemaining, 1001);
console.log("PASS TypeScript purchase, fee ceiling and replay");
