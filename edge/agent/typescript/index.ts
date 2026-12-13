import sodium from "libsodium-wrappers";
import { createPublicKey, createHash, createPrivateKey, sign, type KeyObject } from "node:crypto";
import { readFileSync } from "node:fs";
import { isDeepStrictEqual } from "node:util";

const network = "cosmos:conclave-dev-1";
const address = /^conc1[ac-hj-np-z02-9]{38}$/;
const fee = 1;

function check(ok: unknown, message: string): asserts ok {
  if (!ok) throw new Error(message);
}

function units(n: number) {
  check(Number.isSafeInteger(n) && n > 0, "invalid integer amount");
  return n;
}

function identifier(value: string) {
  check(typeof value === "string" && /^[A-Za-z0-9_-]{16,80}$/.test(value), "invalid request ID");
  return value;
}

function decode(response: Response, name: string) {
  const encoded = response.headers.get(name);
  check(encoded && encoded.length <= 8192, "missing or oversized header");
  return JSON.parse(Buffer.from(encoded, "base64").toString("utf8"));
}

// All fields in the signed profile are ASCII strings or safe integers.
function canonical(obj: unknown): string {
  return JSON.stringify(obj, (_, v) => {
    if (!v || typeof v !== "object" || Array.isArray(v)) return v;
    return Object.fromEntries(Object.keys(v).sort().map(k => [k, v[k]]));
  });
}

function hex32(value: string) {
  check(typeof value === "string" && /^[0-9a-f]{64}$/.test(value), "invalid identifier or key");
  return value;
}

interface Provider {
  kind: string; network: string; service: string; sigil: string; payTo: string;
  signing: string; box: string;
  history: { verified: number; unconfirmed: number; mismatched: number; requiresApproval: boolean };
}

interface Inquiry {
  kind: string; network: string; asset: string; sigil: string; service: string; payTo: string;
  payer: string; agent: string; requestId: string; replyKey: string; expiresAt: number;
}

export interface Bid extends Inquiry {
  amount: number; fee: number; sha256: string; signature: string;
}

export interface Config {
  port: number;
  payer: string;
  payee: string;
  maxTotal: number;
  key: KeyObject;
}

export class Agent {
  readonly #url: string;
  readonly #config: Config;

  constructor(config: Config) {
    const { port, payer, payee, key, maxTotal } = config;
    check(units(port) <= 65535, "invalid port");
    units(maxTotal);
    check(address.test(payer) && address.test(payee) && payer !== payee, "invalid accounts");
    check(key.asymmetricKeyType === "ed25519" && key.type === "private", "invalid session key");
    this.#config = { ...config };
    this.#url = "http://127.0.0.1:" + port;
  }

  static fromEnv() {
    const env = process.env;
    return new Agent({
      port: Number(env.CONCLAVE_PORT), payer: env.CONCLAVE_PAYER!, payee: env.CONCLAVE_PAYEE!,
      maxTotal: Number(env.CONCLAVE_MAX_TOTAL),
      key: createPrivateKey(readFileSync(env.CONCLAVE_KEY!)),
    });
  }

  async #get(path: string, headers?: Record<string, string>) {
    return fetch(this.#url + path, { headers, redirect: "error", signal: AbortSignal.timeout(35000) });
  }

  async budget() {
    const result = await this.#get("/v1/budget");
    check(result.ok, "budget unavailable");
    const budget = await result.json();
    check(budget.payer === this.#config.payer, "unexpected delegated payer");
    return { ...budget, clientLimit: this.#config.maxTotal };
  }

  async reputation(sigil: string) {
    const result = await this.#get("/v1/providers/" + hex32(sigil) + "/reputation");
    check(result.ok, "reputation unavailable");
    return result.json();
  }

  async verifyDelivery(id: string) {
    const result = await this.#get("/v1/deliveries/" + identifier(id));
    check(result.ok, "delivery verification failed");
    return result.json();
  }

  async receipt(id: string) {
    const result = await this.#get("/v1/receipts/" + identifier(id));
    check(result.ok, "unknown request");
    return result.json();
  }

  async quote() {
    const result = await this.#get("/v1/report");
    check(result.status === 402, "expected a payment challenge");
    const challenge = decode(result, "payment-required");
    await result.body?.cancel();
    const terms = challenge.accepts[0];
    const amount = units(Number(terms.amount));
    units(amount + fee);
    const sha256 = terms.extra.sha256;
    check(typeof sha256 === "string" && /^[0-9a-f]{64}$/.test(sha256), "invalid digest");
    const expected = {
      x402Version: 2,
      resource: { url: this.#url + "/v1/report", mimeType: "application/json" },
      accepts: [{
        scheme: "conclave-exact", network, asset: "uusdc", amount: String(amount),
        payTo: this.#config.payee, maxTimeoutSeconds: 60,
        extra: { payer: this.#config.payer, fee: String(fee), sha256 },
      }],
    };
    check(isDeepStrictEqual(challenge, expected), "unexpected quote");
    return expected;
  }

  async channel() {
    const response = await this.#get("/v1/channel");
    check(response.ok, "channel unavailable");
    const state = await response.json();
    const t = state.terms;
    check(t.payer === this.#config.payer && t.payee === this.#config.payee &&
      typeof t.contract === "string" && /^conc1[ac-hj-np-z02-9]{58}$/.test(t.contract) &&
      typeof t.sha256 === "string" && /^[0-9a-f]{64}$/.test(t.sha256), "unexpected channel");
    units(t.expires);
    check(units(t.capacity) <= 0xffffffff, "invalid capacity");
    units(units(t.price) * t.capacity + 1);
    check(Number.isSafeInteger(state.sequence) && state.sequence >= 0 &&
      state.sequence <= t.capacity, "invalid sequence");
    return state;
  }

  async use(channel: string, sequence: number, maxTotal: number) {
    const state = await this.channel();
    const t = state.terms;
    check(t.contract === channel, "channel changed");
    check(units(sequence) <= Math.min(t.capacity, state.sequence + 1), "invalid sequence");
    const cumulative = sequence * t.price;
    check(cumulative <= Math.min(units(maxTotal), this.#config.maxTotal), "cumulative amount exceeds limit");
    if (sequence > state.sequence) {
      check(cumulative <= units(state.automaticLimit) && !state.sealed && state.closedAtUnits === null && units(state.height) + 10 < t.expires &&
        BigInt(state.balance) >= BigInt(t.price * t.capacity), "channel unavailable");
    }
    const message = ["conclave-meter-v1", "conclave-dev-1", channel, t.payer, t.payee,
      "uusdc", t.price, t.capacity, t.expires, t.sha256, sequence].join("|");
    const signature = sign(null, Buffer.from(message), this.#config.key).toString("base64");
    const response = await this.#get("/v1/channel", {
      "Channel-Voucher": Buffer.from(JSON.stringify({ sequence, signature })).toString("base64"),
    });
    check(response.ok, "retry with the same channel and sequence");
    const content = Buffer.from(await response.arrayBuffer());
    check(response.headers.get("Channel-Sequence") === String(sequence) &&
      response.headers.get("Channel-Contract") === channel &&
      createHash("sha256").update(content).digest("hex") === t.sha256, "invalid channel delivery");
    return { channel, sequence, cumulative, report: JSON.parse(content.toString("utf8")) };
  }

  async discover(service: string) {
    check(typeof service === "string" && /^[a-z][a-z0-9.-]{0,47}$/.test(service), "invalid service");
    const response = await this.#get("/v1/providers");
    check(response.ok, "directory unavailable");
    const directory: { providers: Provider[]; unavailable: string[] } = await response.json();
    return { ...directory, providers: directory.providers.filter(p => p.service === service) };
  }

  #inquiry(p: Provider, requestId: string, replyKey: string, expiresAt: number) {
    const { payer, key } = this.#config;
    const agent = Buffer.from(createPublicKey(key).export({ format: "jwk" }).x!, "base64url").toString("hex");
    check(address.test(p.payTo) && p.payTo !== payer && p.network === network &&
      p.kind === "conclave-provider-v1", "unexpected provider");
    return { kind: "conclave-inquiry-v1", network, asset: "uusdc", sigil: hex32(p.sigil),
      service: p.service, payTo: p.payTo, payer, agent, requestId: identifier(requestId),
      replyKey: hex32(replyKey), expiresAt: units(expiresAt) };
  }

  #verifyBid(provider: Provider, bid: Bid, request: Inquiry) {
    const { signature, ...fields } = bid;
    const expected = { ...request, kind: "conclave-quote-v1", amount: units(bid.amount),
      fee, sha256: hex32(bid.sha256) };
    units(bid.amount + fee);
    check(isDeepStrictEqual(fields, expected) && typeof signature === "string" &&
      sodium.crypto_sign_verify_detached(Buffer.from(signature, "base64"),
        Buffer.from(canonical(fields)), Buffer.from(hex32(provider.signing), "hex")), "invalid provider quote");
  }

  async quotes(service: string, requestId: string, maxTotal: number) {
    identifier(requestId);
    const cap = Math.min(units(maxTotal), this.#config.maxTotal);
    const { providers, unavailable } = await this.discover(service);
    await sodium.ready;
    const offers: Bid[] = [];
    let overLimit = 0;
    for (const provider of providers) {
      const reply = sodium.crypto_box_keypair();
      try {
        const request = this.#inquiry(provider, requestId, Buffer.from(reply.publicKey).toString("hex"),
          Math.floor(Date.now() / 1000) + 180);
        const signature = sign(null, Buffer.from(canonical(request)), this.#config.key).toString("base64");
        const plain = Buffer.from(canonical({ ...request, signature }).padEnd(1024));
        check(plain.length === 1024, "invalid request size");
        const packet = sodium.crypto_box_seal(plain, Buffer.from(hex32(provider.box), "hex"));
        const response = await this.#get("/v1/providers/" + request.sigil + "/quote", {
          "Quote-Request": Buffer.from(packet).toString("base64"),
        });
        check(response.ok, "provider unavailable");
        const data = Buffer.from(response.headers.get("Quote-Response") ?? "", "base64");
        check(data.length === 1072, "invalid reply size");
        const raw = sodium.crypto_box_seal_open(data, reply.publicKey, reply.privateKey);
        const bid: Bid = JSON.parse(Buffer.from(raw).toString("utf8"));
        this.#verifyBid(provider, bid, request);
        check(bid.expiresAt > Date.now() / 1000, "expired quote");
        if (bid.amount + fee <= cap) offers.push(bid);
        else overLimit++;
      } catch {
        unavailable.push(provider.sigil);
      } finally {
        sodium.memzero(reply.privateKey);
      }
    }
    offers.sort((a, b) => a.amount - b.amount || a.sigil.localeCompare(b.sigil));
    return { offers, unavailable, overLimit };
  }

  async accept(bid: Bid, maxTotal: number) {
    const limit = Math.min(units(maxTotal), this.#config.maxTotal);
    const { providers } = await this.discover(bid.service);
    const provider = providers.find(p => p.sigil === bid.sigil);
    check(provider, "provider unavailable");
    await sodium.ready;
    this.#verifyBid(provider, bid, this.#inquiry(provider, bid.requestId, bid.replyKey, bid.expiresAt));
    const now = Math.floor(Date.now() / 1000);
    check(bid.expiresAt <= now + 180, "future quote");
    if (bid.expiresAt <= now) check((await this.receipt(bid.requestId)).transaction, "expired quote");
    const path = "/v1/checkout";
    const challenge = {
      x402Version: 2, resource: { url: this.#url + path, mimeType: "application/json" },
      accepts: [{ scheme: "conclave-exact", network, asset: "uusdc", amount: String(bid.amount),
        payTo: bid.payTo, maxTimeoutSeconds: 60,
        extra: { payer: bid.payer, fee: String(fee), sha256: bid.sha256, providerQuote: bid } }],
    };
    return this.#pay(bid.requestId, limit, challenge, path, provider);
  }

  async buy(requestId: string, maxTotal: number) {
    identifier(requestId);
    const limit = Math.min(units(maxTotal), this.#config.maxTotal);
    return this.#pay(requestId, limit, await this.quote(), "/v1/report");
  }

  async #pay(requestId: string, limit: number, challenge: Awaited<ReturnType<Agent["quote"]>>, path: string, provider?: Provider) {
    const { x402Version, resource, accepts: [accepted] } = challenge;
    check(Number(accepted.amount) + fee <= limit, "price plus fee exceeds limit");
    const expiresAt = Math.floor(Date.now() / 1000) + accepted.maxTimeoutSeconds;
    const body = { x402Version, resource, accepted, payload: { requestId, expiresAt } };
    const signature = sign(null, Buffer.from(canonical(body)), this.#config.key).toString("base64");
    const payment = { ...body, payload: { ...body.payload, signature } };
    const submit = () => this.#get(path, {
      "PAYMENT-SIGNATURE": Buffer.from(canonical(payment)).toString("base64"),
    });
    let response = await submit();
    if (response.status === 202) {
      await response.body?.cancel();
      response = await submit();
    }
    check(response.status === 200, "check receipt before retrying with the same ID, status " + response.status);
    const receipt = decode(response, "payment-response");
    const content = Buffer.from(await response.arrayBuffer());
    check(receipt.success === true && receipt.network === network &&
      receipt.amount === accepted.amount && receipt.payer === this.#config.payer &&
      typeof receipt.transaction === "string" && /^[A-F0-9]{64}$/.test(receipt.transaction) &&
      receipt.extra.requestId === requestId && receipt.extra.payTo === accepted.payTo &&
      isDeepStrictEqual(receipt.extra.providerQuote, (accepted.extra as { providerQuote?: Bid }).providerQuote) &&
      receipt.extra.fee === String(fee) && receipt.extra.sha256 === accepted.extra.sha256 &&
      createHash("sha256").update(content).digest("hex") === accepted.extra.sha256,
      "invalid receipt or report");
    const report = JSON.parse(content.toString("utf8"));
    if (!provider) return { receipt, report };
    check(receipt.extra.payer === this.#config.payer && typeof receipt.extra.height === "string" &&
      /^[1-9][0-9]*$/.test(receipt.extra.height), "invalid delivery receipt");
    const statement = receipt.extra.dispatch;
    const { signature: providerSignature, ...fields } = statement;
    const hash = (value: unknown) => createHash("sha256").update(canonical(value)).digest("hex");
    check(isDeepStrictEqual(fields, {
      kind: "conclave-dispatch-v1", offerHash: hash(receipt.extra.providerQuote),
      sha256: accepted.extra.sha256, size: content.length,
    }) && sodium.crypto_sign_verify_detached(Buffer.from(providerSignature, "base64"),
      Buffer.from(canonical(fields)), Buffer.from(hex32(provider.signing), "hex")), "invalid dispatch");
    const proof = { kind: "conclave-received-v1", dispatchHash: hash(statement),
      transaction: receipt.transaction, height: receipt.extra.height };
    const acknowledgement = { ...proof,
      signature: sign(null, Buffer.from(canonical(proof)), this.#config.key).toString("base64") };
    const confirmation = await fetch(this.#url + "/v1/deliveries/" + requestId, {
      method: "POST", redirect: "error", signal: AbortSignal.timeout(10000),
      headers: { "Delivery-Ack": Buffer.from(canonical(acknowledgement)).toString("base64") },
    });
    check(confirmation.ok && (await confirmation.json()).acknowledged === true,
      "payment settled, retry the same offer to confirm delivery");
    return { receipt, report, acknowledgement };
  }
}
