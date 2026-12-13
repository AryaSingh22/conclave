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

test("bind the cumulative claim to the exact channel and enforce both caps", async t => {
  const { createHash, createPublicKey, verify } = await import("node:crypto");
  const content = '{"units":2}';
  const sha256 = createHash("sha256").update(content).digest("hex");
  const contract = "conc1" + "d".repeat(58);
  const terms = { contract, payer: config.payer, payee: config.payee,
    price: 10, capacity: 200, expires: 100, sha256 };
  const state = { terms, sequence: 1, automaticLimit: 2000, sealed: false,
    closedAtUnits: null, balance: "2000", height: 20 };
  let claims = 0;
  t.mock.method(globalThis, "fetch", async (url, options) => {
    assert.equal(url, "http://127.0.0.1:8402/v1/channel");
    if (!options.headers) return Response.json(state);
    const header = options.headers["Channel-Voucher"];
    const claim = JSON.parse(Buffer.from(header, "base64").toString("utf8"));
    const message = ["conclave-meter-v1", "conclave-dev-1", contract, config.payer,
      config.payee, "uusdc", 10, 200, 100, sha256, 2].join("|");
    assert.equal(claim.sequence, 2);
    assert.ok(verify(null, Buffer.from(message), createPublicKey(config.key),
      Buffer.from(claim.signature, "base64")));
    claims++;
    return new Response(content, { headers: { "Channel-Sequence": "2", "Channel-Contract": contract } });
  });
  await assert.rejects(agent.use(contract, 3, 100), /invalid sequence/);
  await assert.rejects(agent.use(contract, 2, 19), /exceeds limit/);
  await assert.rejects(agent.use(config.payer, 2, 20), /changed/);
  const result = await agent.use(contract, 2, 20);
  assert.equal(result.cumulative, 20);
  state.sequence = 100;
  await assert.rejects(agent.use(contract, 101, 2000), /exceeds limit/);
  assert.equal(claims, 1);
});

test("open only a fresh signed reply and keep the buyer cap local", async t => {
  const { default: sodium } = await import("libsodium-wrappers");
  await sodium.ready;
  const signer = sodium.crypto_sign_keypair();
  const box = sodium.crypto_box_keypair();
  const provider = {
    kind: "conclave-provider-v1", network: "cosmos:conclave-dev-1",
    service: "weather.daily", sigil: "e".repeat(64), payTo: config.payee,
    box: Buffer.from(box.publicKey).toString("hex"),
    signing: Buffer.from(signer.publicKey).toString("hex"),
  };
  let replay;
  let calls = 0;
  t.mock.method(globalThis, "fetch", async (url, options) => {
    if (url.endsWith("/v1/providers")) return Response.json({ providers: [provider], unavailable: [] });
    assert.ok(url.endsWith("/" + provider.sigil + "/quote"));
    const packet = Buffer.from(options.headers["Quote-Request"], "base64");
    const raw = sodium.crypto_box_seal_open(packet, box.publicKey, box.privateKey);
    const { signature, ...inquiry } = JSON.parse(Buffer.from(raw).toString());
    assert.equal(raw.length, 1024);
    assert.equal(inquiry.maxTotal, undefined);
    assert.equal(inquiry.requestId, "market-request-001");
    const bid = { ...inquiry, kind: "conclave-quote-v1", amount: 400, fee: 1, sha256: "2".repeat(64) };
    const sig = sodium.crypto_sign_detached(
      Buffer.from(JSON.stringify(bid, Object.keys(bid).sort())), signer.privateKey);
    const response = JSON.stringify({ ...bid, signature: Buffer.from(sig).toString("base64") });
    const sealed = sodium.crypto_box_seal(Buffer.from(response.padEnd(1024)),
      Buffer.from(inquiry.replyKey, "hex"));
    calls++;
    if (calls < 3) replay = Buffer.from(sealed).toString("base64");
    return new Response(null, { headers: { "Quote-Response": replay } });
  });
  const first = await agent.quotes("weather.daily", "market-request-001", 400);
  assert.equal(first.overLimit, 1);
  assert.equal(first.offers.length, 0);
  const second = await agent.quotes("weather.daily", "market-request-001", 401);
  assert.equal(second.offers[0].amount, 400);
  const third = await agent.quotes("weather.daily", "market-request-001", 401);
  assert.deepEqual(third.unavailable, [provider.sigil]);
  assert.equal(third.offers.length, 0);
});
