import assert from "node:assert/strict";
import { Agent } from "./index.ts";

const agent = Agent.fromEnv();
const { offers, overLimit, unavailable } = await agent.quotes("weather.daily", "typescript-market-01", 461);
assert.deepEqual(unavailable, []);
assert.equal(overLimit, 1);
assert.equal(offers.length, 1);
await assert.rejects(agent.accept(offers[0], 460), /exceeds limit/);
await assert.rejects(agent.accept({ ...offers[0], amount: 1 }, 461), /invalid provider quote/);
const paid = await agent.accept(offers[0], 461);
assert.equal(paid.report.provider, "operator");
assert.deepEqual(await agent.accept(offers[0], 461), paid);
console.log("PASS TypeScript encrypted quotes, price cap and replay");
