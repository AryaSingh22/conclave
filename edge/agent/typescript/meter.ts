import assert from "node:assert/strict";
import { Agent } from "./index.ts";

const agent = Agent.fromEnv();
const channel = process.env.CONCLAVE_CHANNEL!;
const sequence = Number(process.env.CONCLAVE_UNITS);
await assert.rejects(agent.use(channel, sequence, 79), /exceeds limit/);
const result = await agent.use(channel, sequence, 80);
assert.equal(result.cumulative, 80);
assert.equal(result.report.observations, 24);
assert.equal((await agent.channel()).sequence, sequence);
console.log("PASS TypeScript channel cap and signed replay");
