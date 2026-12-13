import test from "node:test";
import assert from "node:assert/strict";
import { generateKeyPairSync } from "node:crypto";
import { Agent } from "./index.ts";

const config = {
  key: generateKeyPairSync("ed25519").privateKey,
  payer: "conc1" + "a".repeat(38), payee: "conc1" + "c".repeat(38),
  maxTotal: 1000, port: 8402,
};
const agent = new Agent(config);

test("reject malformed limits and paths before network access", async () => {
  for (const n of [0, 0.2, false, "100", Number.MAX_SAFE_INTEGER + 1]) {
    assert.throws(() => new Agent({ ...config, maxTotal: n }), /invalid integer/);
    await assert.rejects(agent.buy("test-request-001", n), /invalid integer/);
  }
  await assert.rejects(agent.receipt("../v1/report"), /invalid request ID/);
});

test("reject a different merchant and enforce the operator cap including fees", async t => {
  const accept = {
    scheme: "conclave-exact", network: "cosmos:conclave-dev-1", asset: "uusdc", amount: "1000",
    payTo: config.payee, maxTimeoutSeconds: 60,
    extra: { payer: config.payer, fee: "1", sha256: "a".repeat(64) },
  };
  const challenge = {
    x402Version: 2,
    resource: { url: "http://127.0.0.1:8402/v1/report", mimeType: "application/json" },
    accepts: [accept],
  };
  const get = t.mock.method(globalThis, "fetch", async () => new Response(null, {
    status: 402, headers: { "PAYMENT-REQUIRED": Buffer.from(JSON.stringify(challenge)).toString("base64") },
  }));
  await assert.rejects(agent.buy("test-request-001", 2000), /exceeds limit/);
  accept.payTo = config.payer;
  await assert.rejects(agent.buy("test-request-001", 2000), /unexpected quote/);
  assert.equal(get.mock.callCount(), 2);
});
