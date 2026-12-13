# CLAUDE.md — Conclave repo conventions

**Single source of truth: [docs/SPEC.md](docs/SPEC.md)** (Conclave Architecture &
Build Specification v1.0). If code and spec conflict, fix the code or propose a
spec PR — never silently diverge. If the spec seems wrong or ambiguous, stop
and ask, citing the section.

**Decisions log: [docs/DECISIONS.md](docs/DECISIONS.md).** Every field-level or
behavioral decision the SPEC doesn't pin down gets an ADR-style entry there —
appended in the same task that makes it.

## Naming canon (SPEC §0 — use everywhere: code, docs, protos, CLI)

| Concept | Canonical name | Code identifier | NEVER use |
|---|---|---|---|
| The chain | Conclave | `conclave` | BlockXNet, x402 chain |
| Native token | CLV | `uclv` (10^6 uclv = 1 CLV) | x402 token |
| Agent identity | Sigil | `x/sigil` | xDID |
| Agent policy accounts | Mandate | `x/mandate` | — |
| Encrypted intent mempool | The Veil | `x/veil` | Dark Intent Pool, darkpool |
| Pre-trade order object | Sealed Intent | `SealedIntent` | Intent Packet |
| Batch clearing engine | Session | `x/session` | x/clearing, batch auction module |
| N-party atomic settlement | CONCLUDE | `MsgConclude` | SWAP_ATOMIC, SETTLE_GRAPH |
| Delivery escrow | Escrow | `x/escrow` | — |
| Settlement receipts | Receipt | `x/receipt` (query side) | — |
| Contract runtime | CVM | `cvm` | xVM |
| Industry shards (P3) | Chambers | `chamber` | Zone Shards |
| Chain ID (dev) | `conclave-dev-1` | — | blockx_19077-1 |
| Bech32 prefix | `conc` | `conc1...`, `concvaloper1...` | — |

Threshold decryption at session open is called **the Reveal**.

## Conventions (SPEC §13)

- **Error codespaces** in `x/{module}/types/errors.go`, stable per module:
  `sigil`=11xx · `mandate`=12xx · `veil`=13xx · `session`=14xx · `escrow`=15xx
- **Every exported keeper method** gets a doc comment citing the SPEC section
  it implements, e.g. `// implements SPEC §6.2 step 5`.
- **All TODOs** as `// CONCLAVE-TODO(phase-N): ...` — greppable. Stub exactly
  where SPEC says STUB, never beyond.
- One SPEC §10 task per working session.

## Determinism rules (SPEC §11.6 — hard requirements, release blockers)

- No map iteration into state writes (sort keys first).
- No wall-clock time in consensus code — use `ctx.BlockTime()` / `ctx.BlockHeight()`.
- No floats — `sdk.Dec` (`math.LegacyDec`) and `math.Int` only.
- The chain must never panic on user input: every Reveal/unmarshal path wraps
  recover → INVALID.
- `.golangci.yml` enforces `time.Now` / `math/rand` bans outside tests and cmd.

## Working method

1. One SPEC §10 task per session, in order. Do not start the next task.
   One task per session — each task starts in a fresh session that
   bootstraps from CLAUDE.md, docs/SPEC.md, and docs/DECISIONS.md.
2. Before declaring any task complete: `make lint test` must be green; show
   the output. `scripts/demo_e2e.sh` before closing any Phase-0 milestone.
3. Stop for review after each task.
4. Repo is canonical at `~/conclave` in WSL. After each completed task run
   `scripts/dev-mirror-sync.sh` to refresh the read-only Windows mirror at
   `C:\Pro\Conclave Protocol\conclave`.

## Key invariants to protect (SPEC §1.1, §6)

- Mandate enforcement happens in the **ante handler before execution**, with
  optimistic window charging (SPEC §6.2, all 6 steps incl. nested-msg unwrap).
- The **order-then-reveal** invariant in x/veil is real even in stub mode (§6.3).
- CONCLUDE is **all-or-nothing** via a single cache-wrapped context (§6.4).
- The fallback matcher is deterministic consensus logic — every node computes
  it identically.

## Phase-0 task ledger (SPEC §10)

One task per session, in order. Mark complete only after `make lint test` is
green and the task is reviewed + committed.

- [x] 0.1 `3e6c38c` Scaffold chain + `scripts/localnet.sh`
- [x] 0.2 `1fe426d` Protos for all six modules; buf generate
- [x] 0.3 `6b16358` `x/sigil` full + reputation
- [x] 0.4 `bbc815d` `x/mandate` full incl. MandateDecorator + FeeAbstractionDecorator
- [x] 0.5 `a61d2f2` Unordered txs + dedup cache + conformance suite
- [x] 0.6 `0d42747` Block SDK lanes wired
- [x] 0.7 `65bf344` `x/veil` stub mode
- [x] 0.8 `de44d99` `x/session`: lifecycle, solver registry, validation, scoring, Conclude, fallback, sweeps
- [x] 0.9 `cf246a5` `x/receipt` query/proof surface + reputation hook (verified ICS-23 proof)
- [x] 0.10 `fc4e18d` Reference solver binary (naive + cycles)
- [x] 0.11 SDK simulation integration (all modules) — 500-block run, no invariant
      break, same-seed determinism; surfaced + fixed the D-059 window-accounting
      conflation bug (lifetime `outstanding_commitment` vs per-period
      `window_spent`)

**Phase 0 build COMPLETE.** Next is the independent Phase-0 audit (not a build
task): a fresh-context auditor re-runs every acceptance script, re-derives the
conservation/accounting invariants from scratch (incl. the D-059 lifetime/
per-period split), sweeps the naming canon, and reads adversarially.

**Phase-0 audit COMPLETE** (2026-06-15, SOUND WITH FINDINGS; F-1 → Task 1.0).

## Phase-1 task ledger (docs/PHASE1_DESIGN.md §5)

One task per session, in order. Mark complete only after `make lint test` is
green and the task is reviewed + committed.

- [x] 1.0 Determinism harness hardening (F-1) — `a496e7e`, D-063; the hardened
      gate immediately surfaced a real mandate-commitment bug at seed 7
- [x] 1.0b Mandate-commitment-conservation fix — `e0f74ee`, D-064; the seed-7
      break was a root-key-submit → FRESH-mandate adoption (NOT D-063's
      revoke/reissue guess); FRESH issuance adopts live root-era exposure so the
      §1.1-goal-3 bound attaches from issuance. The gate (1.0 hardening + 1.0b
      first-catch) is now trustworthy end-to-end.
- [x] 1.1 `dc7d219` `spend_commitment` (§4), stub mode — D-065. Envelope field; ante binds
      `spend_commitment+bond` → `outstanding_commitment` (D-059) UNIFORMLY (never
      reads give legs, stub or encrypted — the property that lets stub testing
      prove the shipping path); bond magnitude now commitment-derived; Reveal
      slashes a commitment violation (actual give > commitment in any denom) →
      INVALID (50%); empty=zero, Reveal-slash is the sole enforcement (no
      ErrMissingSpendCommitment); `Encrypt` still identity. Gate byte-identical.
- [x] 1.2 `add02d0` D8 ratification (docs-only; D-060) — SPEC §14 D8 → RESOLVED
      (stay-on-v0.50 through Phase 1); fork-site CONCLAVE-TODO re-pointed
      phase-1 → phase-2 (retirement deferred to the wasmd-2.2 boundary). D-060
      already complete from planning; no source/proto/logic touched.
- [x] 1.3 `bf50ff4` BLS library wrap behind `ThresholdScheme` + DKG interface revision
      (offline) — D-066. `crypto/threshold`: the published drand **tlock**
      construction (IBE-over-threshold-BLS, hybrid KEM/DEM) on `drand/kyber`
      v1.3.1 + `kyber-bls12381` v0.3.1 (pinned pre-v0.3.4 — NO go-1.24 toolchain
      bump, `golang.org/x/*` unchanged; tlock root + age/drand-v2 avoided by
      importing `encrypt/ibe` directly; DEM = stdlib AES-256-GCM). Authored
      surface = KEM/DEM wrapper + `id = H(DST‖C_dem)` derivation + the
      `ThresholdScheme` adapter + share-gating; everything else is library. Per-
      share proof = the INTRINSIC pairing check (`tbls.VerifyPartial`), no NIZK.
      Two barriers: gate = liveness/robustness, IBE FO check = integrity (corrupt
      share RED-without-gate, proven). `EpochSetup` REMOVED from the consuming
      interface (D-062) → multi-round `DKGParticipant`, shares node-local.
      Round-trip t-of-n, t-1-cannot/t-can (info-theoretic), deterministic Combine.
      StubScheme stays the live scheme; no consensus wiring. `make lint test` +
      determinism vector green. 1.8 audit obligations recorded in D-066.
- [x] 1.4 `834eb80` Adversarial test harness (offline) — D-067. `crypto/threshold/adversarial_test.go`
      (test-only; `threshold.go` byte-identical to HEAD): 7 property tests + a kyber
      selection-rule probe. PROVES (vs 1.3's happy-path asserts) under an adversary —
      t-1 real-secret-share COALITION cannot recover (`ErrInsufficientShares` "not yet",
      info-theoretic at the raw primitive), t can; the gate's LIVENESS/ROBUSTNESS (not
      silent-corruption — D-066): f∈{1,n-t} forged shares that DESERIALIZE-but-fail-the-
      pairing-check cannot force `ErrInsufficientShares` when ≥t honest exist (load-bearing,
      RED-without-gate proven), and a forged share cannot fake progress to t (retry
      semantic); WITHHELD recovers from any honest t-subset (scattered-middle). CHURN:
      drain-before-rotate keeps an epoch-e in-flight ct decryptable under e's retained
      shares across a FULL (independent) rotation while e+1's shares cannot (cross-epoch
      isolation); n-t leavers tolerated / n-t+1 not; CANCEL-as-drain-terminus crypto
      precondition (terminal, deterministic, PURE signal) proven. `TestKyberRecoverCommit
      SelectsLowestIndex` pins the lowest-t-by-index premise so a silent kyber bump fails
      by name, not vacuously. Three seams carried to 1.5 (D-067): (a) CANCEL-releases-
      rotation session-state, (b) grace-window mechanism, (c) partial-overlap resharing.
      `make lint test` + determinism vector green; StubScheme stays live; no consensus wiring.
- [x] 1.5 `a655a12` DKG epoch lifecycle — D-068. New `x/epoch` module (codespace 16xx).
      STOP #1 approved transport = **on-chain txs** (Candidate A: chain is a
      deterministic relay of OPAQUE deal/response bundle bytes; only validators
      run the DKG off-chain; finalize = count ≥t byte-identical key confirmations
      — VE rejected as pulling 1.6 forward, side-channel as 1.7 infra). Boundary =
      height-based (`height % epoch_length`) + staking-snapshot committee (epoch
      EndBlocker AFTER staking — load-bearing); EpochPubKey+commits published to
      queryable state, secret shares node-local. Status FORMING→ACTIVE→DRAINING→
      RETIRED | FAILED. Drain-before-rotate REAL: successor ACTIVE immediately,
      prior epoch DRAINS (retained) until no in-flight `epoch_id`-tagged ct, then
      RETIRES — seam (a) CANCEL/OPEN releases it; seam (c) partial-overlap isolates
      by epoch id not validor identity (both tested). New `IntentEnvelope.epoch_id`
      + submit-time BOTH-edge gate (reject RETIRED past + not-yet-published future;
      0=stub). Failed-DKG degrades (no rotation, prior key stays, chain never
      halts). Justification round + epoch-0 bootstrap = recorded forward seams to
      1.6 (single faulty dealer can deny rotation = bounded liveness-grief). Bundle
      serde = `crypto/threshold/transport.go` (off-chain). `make lint test` +
      determinism vector green; `StubScheme` stays live; no Reveal/VE wiring.
- [x] 1.6 `18b084d` Vote-extension share transport + Reveal wiring — D-069. The F-4
      convergence: the LIVE Reveal now uses real threshold decryption and
      order-then-reveal rests on **vote-extension share availability**, not
      state-gating (AUDIT F-4 CLOSED). `ExtendVote(h)` enumerates the committed
      `SEALED_IN_SESSION` set (epoch-tagged, deterministic 0x02 index), emits
      `PartialReveal` shares; the proposer INJECTS the prior block's
      `ExtendedCommitInfo` at `Txs[0]`, `ProcessProposal` re-validates
      (`ValidateVoteExtensions`) + strips, `PreBlocker` collects, `BeginBlock`
      Combines ≥t → OPEN. TWO STOPS (plan; transport-in-isolation before cutover).
      Injected-`Txs[0]` unforgeability proven on 4 legs (position+height-gated,
      never content-sniffed). **ABCI++ off-by-one found+acted on:** `ExtendVote(h)`
      runs before `FinalizeBlock(h)` and reads committed `h-1`, so reveal is **B+2**,
      not B+1 (strengthens F-4); the retry counter floors at B+2. Cutover keyed
      per-intent on `epoch_id` (0=StubScheme bootstrap window; ≠0=real
      `threshold.NewSchemeFromCommitBytes` + VE shares); revealed plaintext persisted
      into `Ciphertext` at OPEN. Retry→CANCEL per-session (bonds refunded, releases
      rotation, chain never halts). `max_intents_per_session` cap-at-seal (0x02 order)
      + `max_reveal_retries`. **Epoch-0 bootstrap = first-DKG-then-live + an HONEST
      plaintext-stub window** (the Veil guarantee does NOT hold genesis→first-ACTIVE-
      epoch; operators must not route sensitive flow before epoch 1). Justification-
      grief RE-DEFERRED to 1.7 (needs the DKG daemon + faulty-node localnet; bounded/
      survivable today). Determinism vector GREEN with the cutover live (sim is
      epoch-inert → real path not exercised; real-path determinism proven by a
      cross-keeper test). Node-local `ShareProvider` shipped (interface + in-memory +
      harness); the live DKG daemon is 1.7. `make lint test` green.
- [x] 1.7 Multi-node adversarial localnet (4 validators) — D-070. The off-chain
      **DKG daemon** (`app/dkgdaemon`, in-process via `start --dkg-daemon` PostSetup,
      D1) is the missing client 1.5/1.6 stubbed: it watches FORMING epochs, runs the
      kyber rounds, submits the register/deal/response/justify/confirm txs, and
      PERSISTS the node-local secret share to a file store (`app/dkgshare`,
      `<home>/data/dkg_shares`, 0600 — never consensus state / gossip, D-062). **A2
      (STOP approved):** an on-chain DKG-key **registration round** (`MsgRegisterDKGKey`,
      a 5th window before deal) binds each long-term G2 key to its validator via the
      same account↔valoper check the bundle rounds use (protocol-enforced, not
      genesis-trust); the COMMITTEE is the REGISTERED set (a non-registrant is excluded,
      no single-point veto), finalized at the register-window close with `t=floor(2m/3)+1`,
      FAILED if m<min_committee_size. **B2 (STOP approved): justification round CLOSED** —
      the pre-1.7 Finalize collapsed on ANY complaint, so one faulty dealer in the FIRST
      committee vetoed the whole confidentiality guarantee (epoch 1 never activates →
      Veil stays plaintext). A `justify` window + `MsgSubmitJustification` excludes a
      faulty dealer; n/threshold unchanged (all holders keep valid shares of the QUAL-set
      secret), kyber aborts if qualified dealers<t (the floor), the existing ≥t-confirm
      tally publishes the QUAL-set key unchanged. **Epoch proto unchanged (no new fields)**;
      Params += register/justify windows. **3 build conditions proven** (faulty-excluded-
      completes, register-binding-rejects-non-committee, FAILED-below-floor) at crypto AND
      chain level. **LIVE 4-validator localnet (`scripts/localnet4.sh`, scripted):** real
      DKG → epoch 1 ACTIVE; **app-hash agreement across all 4 nodes** (closes the 1.5
      sim-boundary gap); encrypted intent → B+2 reveal via real VE shares → CLEARED;
      **F-4** (a modified validator with its own share still can't decrypt:
      ErrInsufficientShares); **faulty-dealer no-halt** (justification excludes it, chain
      lives). **Reveal-cost benchmark:** ≈12ms/intent (n=4), recommended
      `max_intents_per_session`≈25 — the default 0 is safe only on the epoch-0 stub path.
      `make lint test` + determinism vector green. **Phase-1 BUILD complete.**
- [x] 1.8 External audit engagement — SCOPE PACKAGE delivered (`docs/AUDIT_SCOPE_1.8.md`,
      D-071). Not a code task: the deliverable is the auditor-facing scope document
      (authored-vs-adopted boundary, the open obligations O1–O4 collected from
      D-066–070, the security arguments to verify/refute, the evidence map, the
      limitations + trust assumptions). "1.8 complete" means the SCOPE is delivered —
      the external cryptographic audit itself is the mainnet gate and has NOT been
      run/passed. `make lint test` green (no source touched); all 44 cited test refs +
      code-location citations verified to resolve in-tree at `5f5feb8`.

**Phase-1 BUILD + SCOPE COMPLETE.** The external cryptographic audit is the
**mainnet** gate (owned externally) and does **not** block Phase-2 build work.

## Phase-2 task ledger (docs/PHASE2_DESIGN.md §2)

One task per session, in order. Mark complete only after `make lint test` is
green and the task is reviewed + committed. **`docs/PHASE2_DESIGN.md` is the
approved phase authority** (D-072; **Rev 4** — the Phase-2 boundary record
reconciliation, task 2.16 / D-095: 20 post-2.7 stale statements corrected, the
exit criterion re-verified live at HEAD, marker + citation sweeps re-run from the
tree, hash traceability restored, and **Phase 2 declared EXITED** with the
six-task tail under one uniform rule. Rev 3 was D-090's reconciliation audit) —
each task below bootstraps from it.

**Execution order deviated from ledger order once, recorded here (Rule 8):**
2.5 (`dccd607`) landed before 2.3 (`8756575`) and 2.4 (`c830e55`). PHASE2_DESIGN
§1 has always made 2.3/2.4/2.5 parallel siblings, so nothing was built on an
unbuilt dependency. The other resequencing — 2.11 before 2.6 — was recorded at
the time (D-088).

- [x] 2.0 Phase-2 design ledger authored — `ee70722`, `docs/PHASE2_DESIGN.md` (D-072). Docs-only
      (no source/proto/logic touched; `make lint test` green at `39cb207`). Per-task
      sections 2.1–2.5 + numbered task 2.6 (matcher-richness hardening pass owning the
      five latent matcher TODOs); all ten `CONCLAVE-TODO(phase-2)` markers
      dispositioned; v0.53 held as decide-when-reached (2.2-owned), edges scoped
      separate-repo. The completeness-gate review passed before prose.
- [x] 2.1 `x/escrow` delivery conditions — three condition classes as §11.2 transition
      tables (HASHLOCK / OPTIMISTIC / ZK_DELIVERY); `conclude.go:152` record-ownership
      handoff; `PenalizeLostDispute` reputation-hook wiring; D5 ratification. Split into
      **2.1a (HASHLOCK+OPTIMISTIC, D-073/074/075)** and **2.1b (ZK_DELIVERY/gnark, D-076)**;
      both complete.
  - [x] 2.1a HASHLOCK + OPTIMISTIC — `22bdc98`, D-073/D-074/D-075. `x/escrow` stood up (keeper,
        AppModule, msg server, query, genesis, EndBlock sweep; codespace 15xx). Single
        authoritative transition gate (`nextState`) → §11-rule-2 exhaustive transition-table
        test; every illegal transition a load-bearing REJECT. Funding = payment-into-escrow
        (buyer pays in, seller paid on release / buyer refunded on timeout/lost-dispute);
        OPTIMISTIC seller bond (10%, returned on honest delivery, slashed-to-buyer +
        `PenalizeLostDispute` on lost dispute). OPTIMISTIC dispute = seller-reveal of the
        BUYER-AGREED `DataGrant.ContentHash` (rule-3-enforced, not seller-supplied); narrowed
        scope recorded (D-073). **CONSENT (D-075):** a condition is solver-attached
        (`IntentLeg` has no condition field **as of 2.1a — BOTH clauses moved at 2.7;
        see the 2.7 row and `x/session/keeper/condition_binding.go`**), so it is bound
        to the seller's SIGNED
        `IntentPayload.condition` at both solution-validation and the settlement boundary
        (`ErrConditionNotConsented`, fail-closed) — an untrusted solver cannot impose a
        delivery obligation/bond the seller never signed. `conclude.go:152` handoff closed
        (writer-going-forward; x/receipt unaffected — never read escrows). Bilateral-pairing
        constraint recorded (D-074). Deterministic height-keyed sweep, ordered after
        x/session. NO ZK/gnark. `make lint test` + determinism vector green.
  - [x] 2.1b ZK_DELIVERY/gnark — `4122fda`, D-076. **Spike outcome (a):** gnark works on the CURRENT
        toolchain (no Go bump, kyber pin intact) by PINNING `gnark v0.13.0` + `gnark-crypto
        v0.18.0` (floor go 1.23.0 = the directive); latest v0.15.0 needs go 1.25.7 and
        v0.14.0 needs go 1.24.0 (the bump D-066 avoided), so v0.13.0 is the highest line ≤
        1.23. Determinism vector re-run AFTER the dep add = byte-identical to baseline (the
        threshold/Veil path unperturbed). New `crypto/zkdelivery`: a BN254 groth16
        `DeliveryCircuit` (MiMC) proving `MiMC(payload)==schema_commitment` bound to the
        escrow id; **vk_id registry = COMPILED-IN** (`//go:embed` VK, 396 B; matches escrow's
        compile-time-constant posture, D-073; PK 116 KB test-only in `zktest`, never in the
        consensus binary). **Replay/instance binding (D-072):** the verifier reconstructs the
        public witness (escrow id + signed schema_commitment) from the RECORD, never from the
        submitter — a proof for escrow A is REJECTED against escrow B (watched test fails red
        if the id binding is removed); same-instance replay → `ErrTerminalState`. Transition
        table: `evtZkRelease` (ACTIVE→RELEASED on a verifying proof) / `evtZkTimeout`
        (ACTIVE→REFUNDED); funds like HASHLOCK (payment-in, no bond); release-without-proof /
        invalid-proof → `ErrInvalidProof`, `ReleaseEscrow`-on-ZK → `ErrWrongClass`, dispute-on-
        ZK → `ErrNoDisputePath`; exhaustive table now covers `classZk`. Auto-refund timeout =
        a compile-time constant `ZkDeliveryTimeoutBlocks` (no proto change — FW-1/FW-2 NOT
        folded in, scope discipline). Determinism: on-chain only `groth16.Verify` (fixed VK,
        randomness-free, recover→INVALID, never panics); setup toxic-waste off-chain (the `gen`
        tool, analog of DKG `crypto/rand`). ZK routes through the SAME bilateral (D-074) +
        signed-consent (D-075) gate; the conservation-gate ZK rejection is lifted. **Buyer-side
        consent gate (review-driven):** the 2.1a consent gate was seller-only, but ZK release is
        seller-driven on a `schema_commitment` not tied to the buyer's want, so a NONE-buyer
        could be matched into a ZK escrow — the buyer-side mirror of the D-075 seller hole. Fix:
        for ZK the BUYER must ALSO sign the exact condition (both chokepoints, fail-closed →
        fallback); exact-param, so it also ties release to the buyer-agreed schema. ZK-only
        (HASHLOCK post-delivery token / OPTIMISTIC ContentHash-tied buyer consent stays FW-1);
        reuses the existing signed field, no FW-2 proto work. End-to-end conditioned ZK CONCLUDE
        (both signing) opens a funded escrow + a bound proof releases it; NONE-buyer match
        rejected (watched). Trusted-setup
        MPC ceremony + circuit-soundness audit = mainnet gates (carried to 1.8-style audit).
        `make lint test` + determinism vector green; 2.1a HASHLOCK/OPTIMISTIC suites green.
- [x] 2.2 wasmd + CVM custom bindings — `9722912`, **DONE (D-077 + D-079).** STOP #1: stay
      v0.50 (D-077 — block-sdk frozen = decisive; ~~v0.53-wasmd line needs go 1.24 =
      kyber collision~~ — **both halves corrected 2026-08-03 by the task-3.0 spike,
      D-096: `wasmd v0.60.8` is the SDK-v0.53 line at floor `go 1.23.8` (D-077's
      table skipped it), and there is no "kyber collision" because a `go` directive
      is a MINIMUM — `kyber-bls12381 v0.3.1` declares `go 1.18`. The 2.2 DECISION
      still stands on block-sdk alone; only this supporting reason was wrong**).
      STOP #2 approved: wasmd v0.54.9 (SDK v0.50.15 / ibc-go
      v8.8.0 exact match; go 1.23.2 — two-pin ceiling intact), READ-ONLY CONCLUDE,
      permissioned gov-only upload (Nobody/Nobody default genesis). CVM bindings =
      `app/cvm`: escrow-msg allowlist {release/prove/dispute} with contract-address
      signer stamping, Any/Stargate passthrough disabled, bounded session/receipt/
      escrow query plugins; three-layer no-forge model watched by encoder units +
      a real-contract (reflect via wasmvm) e2e incl. the positive contract-releases-
      hashlock path + gas assertion. wasm msgs ride the GENERAL lane; x/wasm
      excluded from the sim manager (vector wasm-inert, byte-identical on the
      iavl-1.2.4 tree). FIRST CGO DEP (libwasmvm; musl builds need
      libwasmvm_muslc). DEVIATION surfaced (D-079): the localnet contract-release
      smoke is deferred to the §6 exit demo — needs a CVM-schema contract binary
      (Rust toolchain); reflect's typed Custom cannot spell it.
- [x] 2.3 x402 gateway — `8756575`, surface contract **(D-083/D-084/D-085).** Node-surface
      verdict: **ALREADY COMPLETE** (no new gRPC — tx service + unordered ext,
      veil/session/receipt/mandate/sigil/epoch queries incl. Twap +
      ReceiptProof, §6.2 fee abstraction). In-repo deliverable =
      `docs/edge/X402_SURFACE.md` (auth model: "hold a key + hold a mandate",
      no server-side signing; deployment models A/B; one-key-one-sigil;
      fee-not-ceilinged + Simulate-first gateway obligations; x402 v1.0-RC
      posture per the R4 advisory — node surface x402-version-independent) +
      `app/x402_surface_conformance_test.go` (gateway-shaped auth proof incl.
      live uusdc fee abstraction; every negative asserted by code) +
      `scripts/x402_surface_check.sh` / `conclave-demo x402-check` (every
      named endpoint against a live localnet). **G1 FIXED (D-084):**
      IssueMandate REPLACE is now SAME-SIGIL only (`ErrGranteeConflict`;
      red-first proven) — any sigil controller could previously rebind a
      bound grantee key, deleting the victim mandate + carrying its
      outstanding_commitment cross-principal. **G2 FOUND + MITIGATED (D-085):**
      a msg-server-failed submit stranded its ante charge and broke the
      conservation invariant on demand (postHandler refund structurally
      impossible in v0.50); severity-graded (not a permissionless halt — crisis
      `MsgVerifyInvariant` panic is recovered — but attacker-reachable invariant
      corruption + operator-conditional `--inv-check-period` halt + gateway
      self-DoS). CLOSED in-task by ante pre-validation:
      `ValidateSubmitIntentPreconditions` (one source of truth) called by both
      the veil msg server AND a `SubmitIntentPrevalidationDecorator` before
      `MandateDecorator`, so no ante-passing submit can fail the msg server;
      watched-red proven. Task 2.8 keeps only the STRUCTURAL fork. **G3 fixed (dev tooling, two stacked breaks):** demo
      `buildIntent` now declares `spend_commitment` (stale since D-065) and
      the driver's gRPC conn forces the gogo-aware codec (the default codec
      panics on LegacyDec customtype — hit live by Twap/Reputation reads);
      demo_e2e.sh was silently broken on both counts. Gateway itself = separate repo
      `conclave-x402-gateway`, NOT in `make test`. Vector: run #1
      (docs/tests/tooling) byte-identical; run #2 (D-084 in isolation)
      byte-identical — no re-baseline.
- [x] 2.4 7683 resolver — `c830e55`, surface contract **(D-086/D-087).** Node-surface
      verdict: COMPLETE after ONE genuine gap the new conformance test found
      by walking the FALLBACK path (the no-solver default): fallback
      clearings applied their matches without persisting them, so the
      receipt's terms_hash PRE-IMAGE was unfetchable (`winning_solution_id`
      "" — only concludeWinner set it). Fixed as a stop-approved mid-build
      deviation: `runFallback` now stores a synthetic Solution (id =
      deriveID(0x12‖chamber‖u64be(session_id)), solver "", score 0) + sets
      `winning_solution_id` — the pre-image chain Session →
      winning_solution_id → Solutions → Match is UNIFORM across both
      clearing paths (uniformity proven: the conformance test recomputes
      terms_hash from the QUERIED fallback Solution). In-repo deliverable =
      `docs/edge/7683_SURFACE.md` (translation authority: the resolver's
      OWN mandate, NO on-chain order binding — an origin_order_id field
      rejected as Rule-4 decoration; spend_commitment under-declaration =
      CAN-declare/CANNOT-settle; §6 fill-back evidence contract: what the
      ICS-23 proof proves, ProofHeight = the last header-anchored version,
      and the four MANDATED bridge checks — root/terms/LEG/dedup — each
      demonstrated load-bearing by in-tree skip-variant acceptance) +
      `app/erc7683_surface_conformance_test.go` (watched RED against
      pre-fix HEAD) + `scripts/7683_surface_check.sh` / `conclave-demo
      7683-check` (live sweep PASS incl. ICS-23 against the real
      header-anchored AppHash). **G1(2.4) FOUND (D-087):**
      `Receipt.condition_outcome` is decorative — always NONE, never
      updated on escrow resolution; receipt ≠ delivery completion for
      conditioned legs. Disposition (b): three-place disclosure + the
      mandated unconditioned-leg check ~~makes the v1 coin-fill rail safe by
      construction~~; the fix is task 2.9. X402_SURFACE.md got the same
      disclosure (its ZK exit-demo buy hits it).
      **CLOSED by task 2.9 (D-100) — and the disposition's premise was WRONG.**
      The "safe by construction" claim above is finding F-16: the mandated
      leg-condition check was INERT (a conditioned match's coin legs always
      carry a nil condition, so it could never reject the escrowed payment it
      existed to reject). The disclosure was also not three-place but NINE
      statements across six files, two of them executable tripwires. Both are
      retired; check 3 is rewritten. Resolver itself = separate
      repo `conclave-7683-resolver`, NOT in `make test`. Vector: run in
      ISOLATION on the fallback-Solution change — **byte-identical**, no
      re-baseline (the sim generates no fillable pair; the conformance test
      is the covering gate).
- [x] 2.5 Real USDC via IBC + session-TWAP fee — `dccd607`, **D-081 (STOP #1) + D-082 (build).**
      TWO-STOP run: STOP #1 = the IBC-line decision in isolation (stay ibc-go
      v8.8.0 — the pin already wired; v10-on-v0.50 is a DEADER sub-line;
      the family bump is 3.3's, still blocked by block-sdk-frozen + the
      wasmd-v0.53/go-1.24 kyber collision; EOL-v8 usage recorded as POSTURE
      under P3-B, not drift; the D-077 v0.53 checkpoint re-ran and re-failed
      on (a)). STOP #2 = the integration+TWAP plan. Shipped: x/session
      per-pair price index (0x0B, observations folded inside the Conclude
      cache with the receipts; per-height-mean-then-across-heights TWAP
      recomputed at write; window/min-obs params 1200/10; genesis + gRPC
      `Twap` query) + the nil-safe `TwapSource` seam into
      `ExecuteFeeAbstraction` (warm → fee/price single-rounding truncate-to-
      pool; cold/stale → `fee_conversion_rate`, now the deterministic
      fallback — the `window.go:138` TODO closed; conversion provenance
      events). F-2/F-3 remained open at 2.5. D-105 later added
      `TestIBCWindowAndFees` and `TestDelegatedOfferBudget` for 3.4.
      IBC-USDC proven by a REAL two-chain
      ICS-20 e2e (ibctesting; `app/ibctesting.go` getters): voucher lands,
      values at face, ibc/<hash> ceilings BIND, fee converts cold→warm
      through the app-wired seam; the live relayer demo = §6 exit demo.
      Vector sequenced for attribution (NO dep changes all task): run #1
      post-regen read-only = byte-identical; run #2 post-wiring = NEW
      baseline (recorded in D-082), two-pass identical. Watched-red proofs:
      seam / cold-gate / pruning each red-without-guard. Fee-TWAP
      manipulation surface → 3.1 audit input (PHASE3_PLAN §3.1 updated).
- [x] 2.6 Matcher-richness hardening pass — `aa21274`, **D-089.** Three enrichments, each landed
      alone with the determinism vector run in ISOLATION between them. **(8) §5.1
      limit-RATE honoring — CLOSES D-049:** `IntentLeg.limit` was signed and read by
      nobody (Rule 4 in its purest form); `checkLimitRate` is a SEPARATE final clause in
      `checkLimits` (the quantity guards above it unchanged) bounding each party's OWN
      achieved rate — give leg `given/recv ≤ limit`, want leg `recv/given ≥ limit` —
      computed **FROM FLOWS ALONE**, no D-044 price source (that stays 3.4) and not from
      solver-stated prices either: `CheckPriceBinding`'s exact-zero residual makes a
      two-asset party's flow ratio and price ratio the SAME number, so flows-only IS
      §6.4's "at the stated clearing prices". Exact by cross-multiplication (no
      LegacyDec division, nothing rounds); `MulInt` overflow fails CLOSED via recover
      (NEW risk — nothing bounds an agent-signed limit, and `checkLimits` runs in
      EndBlock). RECORDED LIMITATION: a leg whose counter-side has >1 distinct asset has
      no flows-only rate → **REJECTED** (`ErrLimitRateUnsupported` 1428), never settled
      against an unhonored limit; liftable via 2.7/FW-2's per-leg field. **(7) cycles
      partial-fill + ALTERNATE NUMERAIRE ANCHORING:** `cycles.Find` returns one GROUP per
      cycle — the same cycle priced under each coin give-asset, default anchor FIRST —
      and `Solve` admits the first the CHAIN gate accepts, so D-055's arbiter is unchanged
      and the package keeps its no-keeper purity; a provider may fill partially only if it
      signed `allow_partial` (DataGrant exact-fill only, D-048). **(6a) 2-party
      partial-fill fallback:** `tryFallbackPair` tries FULL-GIVE first (so nothing that
      cleared pre-2.6 changes) then FLOOR-FILL, which clears pairs whose full-give price is
      non-representable (D-047) or whose full-give rate breaches a signed limit. D-086
      pre-image uniformity extended to the new partial shape (2.4's conformance proves full
      fills only). **All three are strictly ADDITIVE by wiring** → the vector came back
      **byte-identical to D-082 three times**, with the honest caveat recorded (nothing
      in-tree sets `limit` or `allow_partial`, so the vector does not reach these paths —
      the unit/e2e tests are the covering gate). Watched reds seen for every guard,
      including a two-stage fill-or-kill result that CORRECTED a plausible assumption: the
      solver-side candidate gates are NOT the guarantee (green 25/25 without them); §6.4
      rule 3 is, and it is reached on the new path (red 25/25 without it). Split out at the
      approved plan-stop: **2.10** (in-consensus cycle-aware fallback), **2.12**
      (multi-asset in-kind skim); TODO 9 (multi-intent-per-sigil) folded into 2.7/FW-2.
      The Rev-2 "flake-hardening" item shipped separately as **2.11/D-088** — it was a real
      1-in-256 iterator bug, not a flaky fixture.
- [x] **2.7 Escrow consent completeness — CLOSED — `7283b11`, D-094.** A signed delivery
      condition is now a **REQUIREMENT, not a permission ceiling**: `signed ⇒
      attached` is enforced at BOTH chokepoints and the in-consensus fallback is
      the tree's **first real attacher**. **The argument that carried it was not
      severity but internal inconsistency in one signed message** — every other
      field of `IntentPayload` (quantities, `limit` since 2.6,
      `counterparty_class`) is a requirement and `condition` alone was a
      permission, with D-049/F-7 being the identical shape one task earlier for
      the neighbouring field. **R3, the substantive design work:** buyer consent
      could not be equality (no buyer can pre-commit a HASHLOCK `payload_hash`),
      so each class's bound is the monotone-SAFE direction for the party at risk
      — HASHLOCK `timeout ≤ signed` (a MAXIMUM: the timer is when the buyer's
      locked payment refunds) vs OPTIMISTIC `window ≥ signed` (a MINIMUM: the
      window IS the buyer's inspect-and-dispute protection). **Opposite
      directions, and the two sabotage flips red DISJOINT test sets**, which is
      the evidence they are independently load-bearing. Both consent directions
      are ONE predicate under two quantifiers, so the rule cannot be
      half-implemented — but **the actual fix is the LOOP BOUND** (both
      chokepoints walked only already-conditioned legs, so the dropped condition
      was the one case they could never see), proven by reverting each bound
      alone with the predicate intact and watching the mirror-image reds. New
      error **`ErrConditionNotHonored` 1429** fires for exactly one case
      (attached NONE, signed not), keeping 1427 distinguishable. FW-1(a)+(b)
      land in that one mechanism; **FW-2's `IntentLeg.condition = 5`** ships with
      a real reader (`effectiveCondition`, watched red) and needs no migration.
      **D-074 KEPT — the feared collision dissolves as orthogonal** (D-074 is
      match SHAPE, per-leg tagging is WHICH condition governs). **Both D-089
      re-points answered explicitly: TODO 9 re-deferred to NEW task 2.15 on
      SCOPE (not on D-074), and the `ErrLimitRateUnsupported` 1428 lift is NOT
      enabled by FW-2** (a `DeliveryCondition` names no counter-asset) — the
      rejection stands, also → 2.15. The 2.13 boundary pin REPLACED, not relaxed,
      by `TestSignedConditionIsRequirement_Enforced`; the
      `TestConcludeConditioned_Hashlock`/`_Optimistic` fixtures migrated with
      every assertion preserved and the changed behaviour pinned by two NEW
      mirror negatives. `make lint test` green; determinism vector run in
      ISOLATION **twice** (proto+regen alone, then the semantic) — **byte-identical
      to the D-082 baseline both times**, fingerprints identical before/after,
      no re-baseline; **`scripts/exit_demo.sh` green on a live node with ZERO
      edits, which was recorded as a PREDICTION beforehand**. Covering gate named
      separately: **the vector covers NOTHING here** (Category-1 shadow — the sim
      generates no conditions at all), so
      `x/session/keeper/condition_binding_test.go` IS the gate. One prediction was
      WRONG and is kept visible: the HASHLOCK flip red four tests, not two.
- [x] ~~2.7 Escrow consent completeness~~ **← CLOSED; this row is the PRE-2.7 problem
      statement, retained for the record. The checkbox reads [x] so a mechanical
      "count the open rows" scan cannot miscount it — at the Phase-2 boundary it
      still read [ ], and PHASE2_DESIGN's §0 callout duly listed 2.7 as open
      (D-095).** (NEW in Rev 2, D-078; scope corrected at Rev 3,
      D-090; **scope corrected AGAIN at 2.13, D-093 — see the DOWNGRADE row**) —
      owns the D-075/D-076 FW seams **plus the two items D-089 re-pointed
      here**: FW-1 (HASHLOCK/OPTIMISTIC class/window-level buyer-side consent; ZK's
      exact-param ATTACH gate shipped in 2.1b — but see below, the ZK DOWNGRADE was
      left unowned by that narrowing), FW-2 (per-leg `IntentLeg.condition` proto
      refinement, incl. the does-it-relax-D-074 plan-stop question), **TODO 9
      multi-intent-per-sigil** (`solution.go:143` — needs a `SettleLeg` intent-tag
      proto field so §6.4 rule 3 can attribute a leg to one of a sigil's several
      intents; collides with D-074's two-distinct-sigil constraint, which IS the FW-2
      plan-stop question), and **lifting `ErrLimitRateUnsupported`'s multi-counter-asset
      shape** (session `1428`, D-089 — a per-leg counter-asset makes the §5.1 rate
      computable without reaching for the D-044 price source, which stays 3.4).
      ~~timeouts→params~~ **MOVED to 2.8** (it was owned twice; 2.8 is the single
      owner). Acceptance additionally requires the FW-2 plan-stop to return an EXPLICIT
      verdict on both re-points — implemented, or re-deferred to a named task with
      reasoning; neither may be left silently open. Off the exit path; sequenced after
      2.6; proto change ⇒ determinism vector re-baseline.
      **THE DOWNGRADE ROW — written INTO 2.7 by task 2.13 (D-093), not pointed at
      it.** Consent is enforced in ONE direction: `attached ⇒ signed` is guarded at
      both chokepoints, `signed ⇒ attached` is guarded NOWHERE (both loops `continue`
      on a NONE leg, before `conditionEqual`). So **a signed condition is a permission
      ceiling, never a requirement** — a solver may silently drop it, and the
      IN-CONSENSUS FALLBACK always does, since `buildFallbackMatch` emits no
      `Condition` at all and is the default path for every session no solver wins.
      **SEVERITY — read this before treating it as one seam among several.** The
      downgrade does not merely remove a protection. Every DataGrant leg opens an
      escrow, so for NONE it is a record-only ZERO-AMOUNT shell **while the payment
      goes straight to the seller**: a signed escrowed-delivery trade becomes
      **buyer-pays-first with no recourse**, leaving an empty escrow record that can
      be mistaken for the protection that was removed — nothing to release, refund,
      or dispute. With the fallback as the default path, **two parties who BOTH
      signed a ZK condition are cleared into buyer-pays-first-with-no-recourse BY
      CONSENSUS.** 2.7 owns
      **D-075-FW-1(b) + FW-3 including the ZK case** — D-075-FW-3's "already rejects
      … a different one" disposition is TRUE for a different condition and FALSE for a
      dropped one, so it has been reading closed while its principal case is open
      (D-093) — and must return an explicit verdict on **what the FALLBACK does with a
      condition-signing intent**: reject the pair, attach the signed condition, or an
      explicitly documented permission-not-requirement posture. Pinned in executable
      form by `TestSignedConditionIsPermissionNotRequirement_BoundaryPin`; **when 2.7
      lands, that test SHOULD go red — replace it with the enforcement assertions, do
      not relax it.** ← **ALL OF THE ABOVE IS THE PRE-2.7 STATEMENT OF THE PROBLEM,
      kept for the record; it is CLOSED by D-094 (see the checked row above). The pin
      was replaced, not relaxed.**
- [ ] 2.8 Submit-charge STRUCTURAL fork (NEW in 2.3, G2/D-085) — the G2 SECURITY
      hole (a msg-server-failing submit stranding its ante charge → conservation
      break) is already CLOSED in 2.3 by ante pre-validation
      (`SubmitIntentPrevalidationDecorator` + shared `ValidateSubmitIntent
      Preconditions`, watched-red proven). 2.8 owns only the DESIGN QUESTION:
      keep ante-prevalidation as the permanent design, or adopt a v0.50 mode-split
      charging (CheckTx-only ante charge; DeliverTx charge inside the veil msg
      server, revisiting D-059's "zero mode branching") — plus the escrow/veil
      **timeouts→params promotion, of which 2.8 is now the SINGLE owner** (Rev 3,
      D-090: it had been assigned to both 2.7 and 2.8; 2.8 wins because it is already
      the params/charging-shape task and 2.7 is already carrying a proto change).
      That covers `ZkDeliveryTimeoutBlocks` and the other compile-time timeout/bond
      constants (D-073/D-076 posture). Opens with that plan-stop; off the exit path;
      any charging-path change ⇒ determinism vector re-run in isolation.
      **ACCEPTED FROM 2.17 (D-098) — written in, not pointed at. 2.8 opens by
      RATIFYING OR SUPERSEDING a recorded answer, never by re-deriving one.**
      2.17 and 2.8 were deliberately SEQUENCED rather than folded, on a test worth
      reusing: **fold when neither problem constrains the other first; sequence
      when one does.** 2.17 had to establish what survives a failing tx before
      2.8's ante-vs-msg-server question could be answered on anything but
      intuition — a one-directional dependency. What 2.8 inherits, and must treat
      as findings rather than re-open:
      **(a) The v0.50 fact, established at the artifact** (`cosmos-sdk v0.50.15`
      `baseapp/baseapp.go`): the ante branch is written at **line 933** the moment
      the ante returns nil, BEFORE any message runs; the message branch at **line
      989** only when `runMsgs` returns no error; a postHandler runs on a context
      derived from the MESSAGE branch (**line 972**), which is why D-085 found a
      postHandler refund structurally impossible — and equally rules out a
      postHandler charge. **Only an ante write survives a failing message.** That
      is the entire option space; 2.8's "mode-split charging" option must be
      designed inside it.
      **(b) The shape 2.17 chose**, as a worked precedent: ONE evaluator
      (`EvaluateProposal`) read by two callers, the ante applying the price and the
      msg server producing the rejection — so the wire identity (D-093) is
      untouched while the state effect moves. If 2.8 keeps ante-prevalidation for
      submits, this is the same pattern twice and the project has one charging
      idiom; if 2.8 prefers a mode split, it must say why the submit path differs
      from the proposal path, because 2.17 answered the identical question the
      other way.
      **(c) The exec-mode ruling: NO branch.** 2.17 runs identically in CheckTx,
      DeliverTx and simulation, preserving D-059's zero-mode-branching posture. A
      CheckTx-side write lands in the mempool's own branch and is reset at the next
      Commit. **If 2.8 introduces a mode split it breaks this posture chain-wide,
      not just for submits** — that is the cost to weigh, and it is 2.8's call to
      make explicitly rather than inherit.
      **(d) A tx-shape precedent exists.** `MsgProposeSolution` is now restricted
      to a SOLE top-level message (`ErrProposalNotSole`, 1430) so the ante's
      pre-tx-state verdict and the msg server's post-sibling-state verdict are
      provably the same verdict. Any 2.8 charging design that reads state in the
      ante and re-reads it in the msg server inherits the SAME hazard and must
      say how it closes it — the sole-message rule is one answer, not the only one.
      **(e) The vector re-baselined at 2.17** (D-098). 2.8 must run in isolation
      against the NEW baseline, not D-082's.
- [x] 2.9 Receipt condition-outcome integrity — `02ac1ea`, **(D-100).** The §6.6
      field is TRUE: `CONDITION_OUTCOME_PENDING = 5` appended, the CONCLUDE stamp
      made conditional (NONE only when NONE is true), and escrow resolution
      written back onto BOTH parties' receipts through a new `0x0C |
      escrow_id | receipt_id` index — necessary, not convenient, because
      `Escrow.intent_id` is never populated and one escrow governs two receipts.
      `DISPUTED` gets its first writer and its comment CORRECTED (it is **not**
      terminal). The receipt stops being write-once in exactly one field;
      mutability is bounded by ENFORCED monotonicity (terminal absorbing), and
      no already-issued proof is invalidated because ICS-23 proves the value at
      its ProofHeight — so **no migration**. Seam typed in escrow's vocabulary
      to dodge a real import cycle; a missing index is a NO-OP because the
      write-back runs in EndBlock where an error halts the chain.
      **FINDING F-16 — the headline.** The mitigation D-087 traded the fix away
      for was **INERT**: §6.3 check 3 tested `leg.Condition == nil` on a coin
      leg, but `validateConditionedMatch` guarantees conditioned matches only
      ever have nil-condition coin legs — so the clause could never reject
      anything a chain-valid Match contains, and the escrow-timeout-refunds-the-
      resolver path passed it in full, no collusion needed. Check 3 REWRITTEN
      (C1): pays-the-recipient AND `condition_outcome ∈ {NONE, RELEASED}`,
      which also OPENS conditioned fill-back. **FINDING F-17:** the same rule
      had THREE in-tree implementations that had already drifted (conformance
      test: coin leg; exit demo: DataGrant leg; the live `7683-check` sweep: a
      third copy whose negative named no conjunct) — all now call package
      `fillback`. **Filed as two and corrected to three while fixing it:** the
      third was found only by asking where else the rule is STATED, which is the
      question a drifted rule makes hard to answer.
      Gates: `app/receipt_condition_outcome_test.go` (app level, through the
      ICS-23 proof surface, incl. the pre-resolution proof re-verified after the
      bytes changed), `x/escrow/keeper/receipt_outcome_hook_test.go` (all EIGHT
      transition events × three classes), `scripts/exit_demo.sh` stage 6 re-run
      LIVE and green. Four sabotages watched RED ×5; one prediction was wrong
      and the correction is recorded. **Vector: byte-identical, NO re-baseline**
      — D-098's five hashes stand — with the reach MEASURED first: 508
      settlements and 1,524 receipts across the five seeds, **zero** conditioned
      escrows, so the field is exercised only in its NONE branch. D-090's
      external-facing condition **DISCHARGED**; what remains is verifier-side
      (light client, dedup ledger) plus the dev VK until 3.2. New task 2.19.
      ~~*(as filed)* the receipt's `condition_outcome` is stamped NONE
      unconditionally and never updated when the escrow resolves … 2.4's edge
      contracts disclose + neutralize (the bridge-side unconditioned-leg rule)~~
      — the neutralization is what F-16 disproved.
- [ ] 2.10 In-consensus cycle-aware fallback (NEW in 2.6, D-089) — the second half of the
      old `fallback.go:35` TODO. 2.6/6a shipped 2-party partial fills; an N-party CYCLE in
      the in-consensus matcher is a materially larger determinism surface (cycle
      enumeration must be bounded and byte-identical on every node, and it runs in
      EndBlock where a panic halts the chain), so it was split out at 2.6's plan-stop
      rather than stacked under it. Every candidate stays behind the same
      `validateSolution` bar. **DESIGN INPUT, state it in 2.10's plan up front (don't
      rediscover it): the determinism vector CANNOT be 2.10's primary gate.** The sim
      generates thin, one-sided, single-asset flow, so the matcher's rich paths are
      unreachable by it — now a STRUCTURAL property of the gate, not an observation,
      evidenced four times (D-069 epoch-inert reveal, D-086 no fillable pair, D-088 no
      `0xFF` id, D-089 no `limit`/`allow_partial`/multi-coin cycle). A cycle-finder whose
      determinism the vector cannot exercise must be gated by HAND-BUILT ADVERSARIAL
      FIXTURES (cycle shapes, tie orderings, enumeration-bound boundaries, node-identical
      traversal) as the primary evidence, with the vector as a regression backstop only.
      Acceptance: a 3-party cycle no solver proposed clears via the fallback; enumeration
      bounded by an explicit param; the adversarial fixture suite above, each guard
      watched red; determinism vector in isolation with any drift ADR'd to a single named
      cause; the D-074 bilateral constraint on conditioned legs preserved (a conditioned
      leg must not become reachable through a cycle). Off the exit path.
- [x] 2.11 Store-iterator range-end correctness (x/mandate, x/sigil) — `d34ede0`, **D-088.**
      **Numbered 2.11 but executed before 2.6** (and therefore before 2.7–2.10 and 2.12):
      it was SPLIT OUT of 2.6 at a STOP, so it took the next free number while landing
      first — the resequencing is the recorded one, not an accident of ordering.
      SPLIT OUT of 2.6 at a STOP and landed BEFORE the matcher enrichments
      (Rule 1's 1.0/1.0b precedent). 2.6's "flake-hardening" item was NOT a
      flaky fixture: `TestIssueMandateReplace` was reproduced at **8/2000
      (0.40% ≈ 1/256)** BEFORE being fixed, and the rate identified a one-byte
      range boundary — `store.Iterator(prefix, append(prefix, 0xFF))` excludes
      every key whose first post-prefix byte is `0xFF`. **The prescribed
      "deterministic fixtures" fix would have MASKED it** (the flakiness was a
      correctness oracle at low duty cycle), so ordering is load-bearing: fix
      the 8 sites → forced-`0xFF` watched-red → THEN `randAddr()` determinism.
      Range end is now the SDK's `storetypes.PrefixEndBytes` (Rule 5: adopted,
      not authored; `x/session` already had a correct local `PrefixEnd`).
      **2 of 8 sites were LIVE-broken** — `MandatesBySigil` (query surface) and
      `IterateCredentials` (**consensus**: backs `HasActiveCredentialSchema` →
      the §6.4 rule-5 `has_credential()` predicate, so a credentialed party was
      wrongly rejected 1/256; deterministic across nodes ⇒ no fork/halt). The
      other **6 were LATENT**, correct only because `chamber_id` is
      `0x00000000` — **Phase-3 Chambers re-arms them**; all fixed uniformly and
      the latent case pinned by test. D-088 also records a VISIBLE CORRECTION
      of this task's own first severity report (the claimed unrevocable
      mandate / genesis-export loss / invariant-set corruption were WRONG —
      those paths are bare-prefix walks; retracted with the reasoning error
      named). Grinding is self-harm only (no victim-targeting path). 4
      watched-red tests (RED seen, then green); `TestIssueMandateReplace
      -count=2000` → 0 failures; `make lint test` green; determinism vector run
      in ISOLATION → **byte-identical, no re-baseline** (honest caveat in
      D-088: the 5 seeds never populate a `0xFF` id, so the vector does not
      reach this path — the watched-red tests are the covering gate).
- [ ] 2.12 Multi-asset in-kind skim + in-kind solver payout (NEW in 2.6, D-089) — the
      `skim.go:37` TODO. Split out of 2.6 because it is a FEE-MODEL question
      (D-050/D-051), not a matcher enrichment: D-051 skims numeraire coin receive-excess
      ONLY, because `svc/{schema}` is an authorized mint and `data/{hash}` has no ledger
      quantity (D-048) — so "skim them too" first has to answer whether those classes are
      skimmable at all. Opens with that plan-stop. Acceptance: whatever it lands stays
      principal-safe under `checkSkimBinding` (D-050) and re-proves the D-048 invariant
      per class; the solver payout stays solvent-by-construction; vector in isolation.
      Off the exit path.

- [x] 2.13 Solver-side condition attachment + the F-1 error-code loss (NEW in §6a,
      D-091) — **DONE — `0d7f167`, D-093.** Both halves, one commit, strictly sequenced.
      **(b) FIXED — the registered code reaches the wire.** `ProposeSolution`
      returned `errors.Join(ErrInvalidSolution, ruleErr)`; `cosmossdk.io/errors`
      extracts the ABCI code by walking `coder`→`causer` ONLY, and a multi-error
      satisfies neither, so every invalid solution arrived as internal code **1** /
      codespace `""`. Now `types.InvalidSolution(rule)` (shape **S1**), a typed
      composite carrying `ABCICode()`/`Codespace()` explicitly plus stdlib
      `Unwrap() []error`, so **1412 + `session` reach the wire AND `errors.Is` still
      finds both the sentinel and the specific §6.4 rule** — the property the join
      existed for and that 18 in-tree assertions depend on. S2 (flatten) rejected
      for degrading those ten assertions to string matching; **S3 (surface the rule's
      own code) rejected on an asymmetry**: sub-codes can be added later without
      breaking a 1412 client, not vice versa. Gates: `errorsmod.ABCIInfo` is the
      literal wire extractor (`ResponseExecTxResultWithEvents`), asserted at BOTH the
      types level (5 rule shapes) and the keeper call site (+ equivocation still
      1410, so the fix isn't blanket-stamping). Two sabotages, each PREDICTED then
      watched: call-site revert → exactly one test red (`0x584` vs `0x1`); constructor
      revert → both gates red, all else green. **§6a's stage-7 pin watched RED on a
      live node** (its own self-announcing message, `EXIT_RC=1`), then replaced by
      (codespace, code) PAIR assertions and re-run green:
      `codespace "session" code 1412`. **The finding inside the finding:** all 18
      pre-existing `ErrorIs` assertions pass under BOTH shapes — which is why a green
      suite never caught it (Rule 4 in miniature).
      **(a) VERDICT = GAP** (recorded in D-093 with reasoning, and in both edge docs).
      Not merely "no reference implementation": (1) consent is enforced in ONE
      direction — `attached ⇒ signed` guarded everywhere, `signed ⇒ attached` guarded
      NOWHERE; (2) the **in-consensus fallback** emits no `Condition` at all and is
      the default clearing path, so the downgrade is performed **by the state machine
      itself**, not by an untrusted solver; (3) non-test `solver/` never reads
      `IntentPayload.Condition`, and a solver has no incentive to attach one.
      **A signed condition is a permission ceiling, never a requirement, and no
      document said so.** Pinned by
      `TestSignedConditionIsPermissionNotRequirement_BoundaryPin` (both paths).
      **← THAT VERDICT IS THE PRE-2.7 STATE. Superseded by D-094: a signed
      condition is now a REQUIREMENT, `signed ⇒ attached` is enforced at both
      chokepoints, and the fallback ATTACHES — see the 2.7 row and
      `x/session/keeper/condition_binding.go`. The pin was REPLACED (not relaxed)
      by `TestSignedConditionIsRequirement_Enforced`. Only 2.13(a)'s REFERENCE
      half survives, as task 2.14** (forward pointer added at 2.16, D-095).
      Closure split, both owners written into the RECEIVING task: enforcement → the
      new DOWNGRADE row in **2.7**; reference implementation → new task **2.14**.
      Two record corrections recorded loudly: D-075-FW-3's "subsumed" disposition is
      false for the dropped-condition case, and 2.7's narrowed FW-1 had left the ZK
      downgrade owned by nobody — the Rule-6 one-way-pointer failure **recurring** in
      the same ledger weeks after D-090 wrote it into METHODOLOGY, which is itself
      recorded as a candidate methodology amendment (a narrowing edit to a receiving
      task silently orphans what was pointed at it). `make lint test` green;
      determinism vector run in ISOLATION on the source change — **byte-identical to
      the D-082 baseline**, fingerprints identical before/after — with the honest
      caveat that **the vector is structurally blind to result-code changes** (it
      hashes the sim's store-commit app hash; `SimDeliver` builds no CometBFT block),
      a FIFTH coverage-shadow instance differing in kind from D-069/086/088/089.
      Covering gates named separately: the two ABCIInfo tests, the boundary pin, and
      `scripts/exit_demo.sh` stage 7 on a live node.

- [x] **2.14 Reference solver-side condition attachment — CLOSED — D-097.** The
      Phase-2 tail's only LIVE FUNCTIONAL DEFECT is closed: `solver.Solve` now
      attaches a signed delivery condition and can no longer propose a
      downgrade. **STOP decisions:** (1) it lives in **`solver/`** — option (iii)
      was *established* impossible (the sim imports root `solver`, which imports
      `cycles`/`gate`/`naive`, so any boundary `Solve` can cross is already in
      the graph) and cmd/-side was rejected because the defect IS `Solve`;
      D-091's D4 excluded the demo's LIVE-NETWORK WRITER, not attachment logic.
      (2) The consent predicate is **CALLED, not mirrored** — `solver/gate`'s
      charter is verbatim "the rules that would otherwise cost it a 5% slash", so
      it is a call site; D-085's one-implementation-two-callers at a new
      boundary. Shipped: keeper exports `CheckConditionBinding` /
      `EffectiveSellerCondition` / `CheckConditionedMatchShape` (pure
      extraction, chain delegates to them); new `solver/condition` (Attach,
      CycleEligible); `gate.AcceptConsent` + `gate.AcceptConditionShape`.
      **Mid-build finding, surfaced at the moment (Rule 8):** the approved plan's
      self-check missed **D-074's shape rule (1426)**, leaving `CycleEligible` as
      the sole thing preventing a slashable conditioned-cycle proposal — which
      contradicts the endorsed principle that the guarantee must not depend on
      the attacher; closed structurally, at the cost of one keeper export beyond
      "solver/ only". **`CycleEligible` is recorded as an EFFICIENCY guard, NOT
      the guarantee** (D-089 applied to this session's own code: removing it
      changes nothing observable). **Three of six sabotage predictions were
      WRONG and are kept visible** — most importantly S3, where the harness
      reported a **non-compiling** sabotage as "(no failures)" and would have
      recorded the resolver call as not load-bearing, the exact opposite of the
      truth about the decision STOP #2 turned on. **NEW FINDING F-1 → task
      2.17:** the SPEC §6.4 bond slashes (5% invalid, 20% equivocation) were
      REVERTED with the failing tx, so a rejected proposal cost gas only —
      verified on both paths, green everywhere because every in-tree assertion
      calls the keeper on a raw context (Rule 4 step 5). **CLOSED by 2.17
      (D-098): the slashes are applied in the ante and land; and the finding as
      filed was OVER-BROAD — the conclude-time slash was never affected.**
      **NEW task 2.18:** F-14
      is NOT discharged. Deliverable `docs/edge/SOLVER_SURFACE.md`, whose
      load-bearing limit is §6.1 — **no in-tree LIVE path reaches HASHLOCK or
      OPTIMISTIC** (the exit demo is ZK-only). `make lint test` green; vector run
      in ISOLATION **twice** (keeper extraction alone, then solver) —
      **byte-identical to the D-082 baseline both times**, fingerprints identical
      before/after, no re-baseline. Covering gate named separately: **the vector
      covers NOTHING here** (Category-1 shadow proven at the generator), so
      `solver/condition_attachment_test.go` + `app/solver_conformance_test.go`
      ARE the gate. A DEVIATION is recorded: Cause B's gate was started before the
      negation-grep and had to be re-run after it found a stale statement in
      *source* (the exit demo's live banner).
- [x] ~~2.14 Reference solver-side condition attachment~~ **← CLOSED; the block
      below is the PRE-2.14 problem statement, retained for the record. The
      checkbox reads [x] so a mechanical "count the open rows" scan cannot
      miscount it.** (NEW in 2.13, D-093) — the
      REFERENCE half of 2.13(a)'s GAP verdict. Nothing in the tree shows a
      third-party solver how to attach a delivery condition correctly: non-test
      `solver/` never reads `IntentPayload.Condition`, and the only live-network
      writer of `SettleLeg.Condition` is `cmd/conclave-demo` (dev tooling). Ship a
      reference attachment path plus the solver-facing contract: read the seller's
      (and, for ZK, the buyer's) signed `IntentPayload.condition`, attach the EXACT
      condition to the DataGrant leg, and respect the D-074 bilateral shape —
      together with the documented consequences of getting it wrong
      (`ErrConditionNotConsented` 1427, `ErrConditionUnsupportedMatch` 1426, both now
      dispatchable by codespace thanks to 2.13(b)). **Separate from 2.7 because the
      blast radius differs:** `solver/` is imported by `x/session/simulation`, so any
      change there is a determinism-vector-in-isolation task, and this is
      reference/tooling work rather than consensus work. Opens with a plan-stop on
      whether the reference lives in `solver/` at all given that import (the D-091
      D4 decision put the §6a writer in `cmd/` precisely to avoid it). Acceptance: a
      solver that attaches a signed condition clears a conditioned settlement without
      hand-built keeper Matches; the solver-facing contract documented; vector run in
      isolation if `solver/` changes. **Sequencing note: 2.14 is the reference half
      only — whether a signed condition MUST be attached is 2.7's DOWNGRADE row, and
      2.7 should be answered first, since its verdict determines what 2.14's
      reference is demonstrating.** Off the exit path.
      **2.7 HAS ANSWERED (D-094), and two things follow — written in, not pointed
      at.** (a) The verdict 2.14 demonstrates is now fixed: a signed condition is
      a **REQUIREMENT**, `signed ⇒ attached` is enforced at both chokepoints, and
      the buyer's relation is class-dependent (seller + ZK buyer EXACT; HASHLOCK
      buyer `timeout ≤ signed`; OPTIMISTIC buyer `window ≥ signed`) — so the
      solver-facing contract 2.14 documents must state that per-class relation,
      not just "attach the exact condition", and must cover the new
      **`ErrConditionNotHonored` 1429** alongside 1426/1427. The in-consensus
      fallback is already a working reference attacher
      (`attachFallbackCondition`); 2.14 is the SOLVER-side one. (b) **A LIVE
      CONSEQUENCE 2.14 OWNS CLOSING:** the in-tree reference solver in `solver/`
      never reads `IntentPayload.Condition`, so **it will propose a slashable
      (5%) solution the first time it meets a condition-signing intent.** 2.7
      deliberately left `solver/` untouched — it is import-linked into
      `x/session/simulation`, so any change there is a
      determinism-vector-in-isolation task, and a "minimal skip-guard" is a
      fragment of 2.14's own contract shipped early and half-formed. Acceptance
      additionally requires this to be closed: the reference solver must either
      attach correctly or skip condition-signing intents, never propose a
      downgrade. **← ALL OF THE ABOVE IS THE PRE-2.14 STATEMENT OF THE PROBLEM,
      kept for the record; it is CLOSED by D-097 (see the checked row above).
      NOTE one clause that was wrong on its own terms rather than merely stale:
      "it will propose a slashable (5%) solution" — the proposal was real, the
      PRICE was not. D-097 found the 5% was reverted with the failing tx, which
      became task 2.17 — **and 2.17 (D-098) has since made the price real, so
      the clause is true today for a reason it was not true then.**

- [x] **2.17 Solver bond slashes do not persist on the tx path — CLOSED —
      D-098.** The SPEC §6.4 proposal-time slashes now LAND. They are applied in
      the **ante handler** (`ProposeSolutionSlashDecorator`), which is not a
      preference but the option space: in cosmos-sdk v0.50 the ante's store
      branch is written before any message runs (`baseapp.go:933`) and the
      message branch only on success (`:989`), and a postHandler runs on a
      context derived from the message branch (`:972`) — so an ante write is the
      ONLY one that outlives the message it penalises. **The model was chosen,
      not defaulted into:** gas-only deterrence is coherent, and it was rejected
      because adopting it would pick an *unvalidated* deterrent (PHASE3_PLAN's
      G-2 records that nothing prices the authored surface's consensus cost) over
      a *specified* one, and would need a SPEC §6.4 amendment rather than a code
      fix. **ONE evaluator, two callers** (`EvaluateProposal`): the ante turns the
      verdict into the price, the msg server into the rejection — D-085's rule at
      a new boundary, so the deterrent and the rejection cannot drift apart again
      (they had drifted *completely*). Rejection stays in the msg server, so
      D-093's wire identities are untouched. **NEW: `MsgProposeSolution` must be
      the SOLE top-level message of its tx and must not be nested**
      (`ErrProposalNotSole`, session **1430**) — the ante prices against pre-tx
      state and the msg server against post-sibling state, so without this the
      two verdicts can disagree in BOTH directions (slashing a solver whose
      solution then succeeds; or a free way to propose garbage). Both pins
      watched **RED** (expected 0x0, actual 0x1, at their own self-announcing
      messages) then **replaced** with `SlashedCount 1` + bond 95_000_000 /
      80_000_000. **THE INHERITED FINDING WAS OVER-BROAD, and correcting it is
      this task's most load-bearing record change:** x/session slashes in THREE
      places and only the two proposal-time ones were broken — `conclude.go`'s
      `conclude_failed` 5% runs in EndBlock on the parent ctx, where no message
      branch exists to discard it, and it always worked. Verified through a real
      block (`TestConcludeFailedSlashPersistsThroughARealBlock`, asserting the
      slash EVENT REASON rather than a count) rather than asserted — Rule 4
      step 5 applied to this session's own claim. **DETERMINISM VECTOR
      RE-BASELINED** (first movement since D-082), predicted before the build by
      a throwaway instrumented run: the vector reaches the equivocation branch
      **126 times** across the five seeds and the invalid-solution branch **zero**
      times, so the movement is that half only, for the STATE reason — a
      result-code change cannot move it (D-093). Hashes in D-098. `make lint
      test` green; `scripts/exit_demo.sh` re-run on a live node, its stage-7
      banner now READING THE BOND BACK instead of printing an unverified "solver
      slashed 5% ✓". Sweep: **21 stale statements** corrected across 4 classes,
      including a `D-024`→**D-007** mis-citation in 5 places and one stale claim
      in SOURCE that 2.14's own negation grep missed.
- [ ] ~~**2.17 Solver bond slashes do not persist on the tx path (NEW in 2.14,
      D-097 finding F-1)**~~ **← CLOSED; the block below is the PRE-2.17 problem
      statement, retained for the record. The checkbox above reads [x]; this one
      is left unchecked-and-struck deliberately so the pair reads as one row, and
      a mechanical open-row scan lands on the CLOSED one first.** — SPEC §6.4 and
      ~~D-024~~ **D-007** (the mis-citation is corrected in place: D-024 is
      "§1.3 steps 2–3 demonstrated in two phases", and the slash bps are D-007's
      invented params) price an invalid solution at 5%
      of bond and equivocation at 20%. `x/session/keeper/solution.go` calls
      `slashSolver` for both (lines 114 and 97) **and then returns an error**, so
      baseapp discards the failing message's cache context and the slash write is
      reverted with it. Through the msg server a rejected proposal costs a solver
      **gas only**, and `msg_server.go:54`'s comment ("the slash commits with the
      failing tx") is false. **Verified on BOTH tx paths**, not inferred: `1412`
      invalid-solution and `1410` equivocation each reached their branch and left
      `slashed_count = 0` with the bond untouched through real `FinalizeBlock`
      txs. **Why the suite was green:** every in-tree slash assertion calls
      `k.ProposeSolution` on a RAW keeper context with no tx cache-wrap
      (`solution_test.go:53`), where the write does persist — one path verified,
      the sibling never enumerated (METHODOLOGY Rule 4 step 5; the D-093 shape).
      Severity: this is the D-007 incentive (the row said "D-024"; that is a
      mis-citation, corrected at 2.17) that makes "solvers are untrusted"
      economically safe, and `max_solutions_per_session` does not bound invalid
      proposals since they are never stored. Bounded pre-testnet (no production
      solvers). **Sequencing: 2.8 is the natural sibling** — it already owns the
      v0.50 charging-shape question (ante-vs-msg-server, D-085), and this is the
      same "what survives a failing tx" problem; consider doing them together, or
      2.17 first since it is a live incorrectness and 2.8 is a design question.
      **Acceptance:** an invalid solution and an equivocation each leave the bond
      reduced by the SPEC bps on the msg-server path; the two boundary pins
      `TestDroppingTheConditionIsRejectedAtTheWire` and
      `TestEquivocationSlashAlsoDoesNotPersist` **MUST go red and be replaced
      with the slash assertions, not relaxed** (they say so in their own doc
      comments); `msg_server.go:54`'s comment corrected; a keeper-level test is
      NOT sufficient evidence — the gate must run through the msg server. Any
      charging-path change ⇒ determinism vector in isolation. Off the exit path.

- [ ] **2.18 METHODOLOGY amendment backlog (NEW in 2.14, D-097)** — the receiving
      task for amendments that are owed to `docs/METHODOLOGY.md` and currently
      owned by nobody. **F-14 is NOT discharged:** PHASE3_PLAN §5.1 assigns its
      two amendments to *"the session that commits D-096"* — a phrase, not a
      numbered task. That session was 3.0 (`42ac490`); neither amendment is in
      METHODOLOGY (grep: zero hits for both). **It went unowned the moment that
      session ended — the F-3 floating-owner failure recurring inside the very
      document that catalogues it**, which is itself the strongest evidence for
      the rule that forward items get task numbers and never session references.
      Carries: **(a)** Rule 8 step 3 gains D-095's enumerate-the-consumers-first
      sub-rule in its mechanical form verbatim, written to BOTH trigger classes
      (*strengthened a guarantee* and *renamed or split a referent*); **(b)**
      Rule 9 gains the companion **"a FLAG is a CLAIM"** rule; **(c)** NEW from
      2.14 — **a watched-red harness must fail loudly when the sabotage does not
      COMPILE.** Rule 3 says "see the red", and a harness that greps only for
      test failures reports a non-building sabotage as "no failures", making
      silence and success indistinguishable. In 2.14 that nearly recorded a
      load-bearing guard as not load-bearing — about the very decision that
      task's STOP turned on. **CONFIRMED LIVE at task 2.9 (D-100), which is why
      (c) should land verbatim rather than as advice:** 2.9's harness was built
      WITH the compile check, and two of its four sabotages failed to build
      (an unused variable after deleting the code that read it). It printed
      "SABOTAGE DID NOT COMPILE — result is meaningless" and refused to score
      them. Without that check both would have been recorded as "no failures",
      i.e. as two load-bearing guards proven inert — the exact inversion. The
      failure mode is not rare; it is what deleting a guard NORMALLY does to a
      compiled language. Acceptance: all three land in METHODOLOGY with their
      instances; F-14's row updated to point here; no amendment left owned by a
      session reference. Docs-only. Off the exit path.
      **ACCEPTED FROM 2.17 (D-098), written in rather than pointed at — three
      more, each earned by a rule failing or falling short in that session.**
      **(d) Rule 9 step 4's fingerprint is BLIND TO UNTRACKED FILES.**
      `git diff | sha256sum` covers tracked files only, so a NEW file — exactly
      what a task adding a decorator or a test file produces — sits outside the
      proof. 2.17 shipped two such files and had to fall back on comparing their
      mtimes against the gate log to show they had not moved after the gate. The
      fix is one flag: `git add -N` (intent-to-add) before fingerprinting, so
      untracked files appear in `git diff`. Amend the rule's COMMAND, not only
      its prose — the command is what people copy.
      **(e) (c) needs its converse: a MEASUREMENT harness reports silence as
      success too.** 2.17 instrumented the sim to predict the vector's movement,
      saw zero hits, and nearly recorded a coverage shadow that does not exist —
      because `go test` DISCARDS a passing binary's output without `-v`. The
      control run that proved the probe worked had used `-v`; the measurement
      runs had not. (c) is written about sabotage harnesses; the failure mode is
      *any* harness where absence of output is read as absence of the thing.
      **(f) The negation sweep's surface is EVERY statement, not the
      user-visible ones.** 2.14's sweep corrected a stale claim in a printed
      banner (`exit_demo_ibc.go`) and missed the identical claim in a comment
      four files away (`exit_demo.go`), which 2.17's sweep found. Sharpen
      D-095's mechanical form to say the grep runs over comments, doc comments
      and test names — not only strings a user could read.
      **(g) F-14 GAINS A THIRD TRIGGER CLASS — REFERENT AMBIGUITY.** F-14(a)
      names two triggers for the enumerate-the-consumers sweep: *strengthened a
      guarantee* and *renamed or split a referent*. 2.17 hit a third that
      neither covers. The claim "the SPEC §6.4 slash" was **unchanged and never
      renamed**; what was never pinned is **WHICH of three slash sites it
      points at** — and x/session has three, of which only two were broken. A
      sweep keyed on a changed guarantee or a changed name finds nothing here,
      because nothing changed: the ambiguity was latent from the day the second
      site was written. The trigger is *"a claim names a mechanism that exists
      in more than one place"*, and the sweep is to enumerate the instances and
      make every statement say which one it means. This is what turned D-097's
      finding from correct-as-written into over-broad-as-read, so it belongs
      beside the other two rather than as a footnote to them.

- [ ] 2.15 §6.4 rule-3 per-leg attribution (NEW in 2.7, D-094) — the receiving task for
      the two D-089 re-points 2.7 assessed and explicitly re-deferred. **One task
      because both are the same refactor of the same function:** rule 3's flow
      attribution is per-SIGIL, and both items need it per-LEG.
      **(a) TODO 9 — multi-intent-per-sigil** (`x/session/keeper/solution.go`
      validateSolution rule 1). Needs a `SettleLeg` intent-tag proto field so rule 3
      can attribute a leg to one of a sigil's several intents, plus a rewrite of
      `CheckConservation`/`checkLimits` attribution from per-sigil to per-intent.
      **The D-074 collision the 2.7 row feared DOES NOT EXIST and must not be
      re-litigated:** D-074 constrains the SHAPE of a conditioned match (escrow
      funding needs one unambiguous coin payment against one deliverable);
      intent-tagging governs WHICH signed condition applies to WHICH leg. They are
      orthogonal, D-074 stays as-is, and multi-intent-per-sigil applies to
      unconditioned matches. 2.7 re-deferred it on **SCOPE ALONE** — it is
      2.10-scale consensus surface and Rule 7 step 2 forbade stacking it on a task
      already carrying a semantic change plus a proto change.
      **(b) Lift `ErrLimitRateUnsupported` (session `1428`)** — 2.7's verdict is that
      **FW-2 does NOT enable it**: FW-2's field is a `DeliveryCondition`, and nothing
      about a delivery condition tells `checkLimitRate` which asset a give leg's rate
      is denominated against. The lift needs a **counter-asset designator** (a
      per-leg denom or a paired-leg index) — a different field answering a different
      question (§5.1 rate semantics, not consent). The D-044 price source stays 3.4
      and must NOT be reached for here.
      Acceptance: both (a) and (b) implemented or re-deferred AGAIN with reasoning to
      a named task; D-074 explicitly re-confirmed unaffected; **hand-built adversarial
      fixtures are the primary gate** (the sim's generator reaches none of this —
      D-089/D-094's Category-1 shadow), with the vector as regression backstop;
      proto change ⇒ vector run in isolation. Off the exit path.

- [x] **2.19 Receipt and escrow genesis continuity (D-101).** Session
      genesis preserves the §6.6 receipt bytes and rebuilds both query
      indexes and the escrow link. Escrow genesis preserves the OPTIMISTIC
      commitment. TestReceiptGenesisDisputeRoundTrip exercises a fresh
      database and verifies both parties' proofs after resolution.
      Legacy archives cannot reconstruct lost records. An archive missing
      the commitment for a live OPTIMISTIC escrow must be re-exported.

- [x] **§6a EXIT DEMO part A — x402 ingress + ZK escrow + CVM release, LIVE** —
      `65376ab`, D-091. Split from the exit demo at the approved plan-stop (D1); the exit
      *criterion* is asserted at §6b, only the build is split. **D-079 DISCHARGED:**
      a purpose-built CVM-schema CosmWasm contract (`demo/cvm-contract`, committed
      artifact, Rust pinned 1.81.0), uploaded through a passing GOV proposal after a
      direct `MsgStoreCode` is rejected `ErrUnauthorized`, released a real ZK escrow
      with a real groth16 proof — seller paid, escrow `RELEASED` — with three
      contract-driven negatives first (wrong-instance proof → `ErrInvalidProof`,
      preimage-on-ZK → `ErrWrongClass`, contract-emitted `conclude` → allowlist
      reject). **The finding that opened the task and SURVIVES it:** conditioned
      escrows had no live-network writer at all, so the whole escrow condition
      system had only ever been exercised by keeper-level hand-built Matches — and
      after §6a the only live writer is DEMO tooling (→ 2.13). Stage 7 proves that
      writer cannot IMPOSE a condition (buyer signs nothing → solution rejected
      "did not sign this ZK condition", solver slashed 5%) — D-076 reached from the
      live path for the first time. **INTERNAL acceptance run** (D6/D-090), printed
      in the demo's own banner; stage 6 DEMONSTRATES the D-087 boundary rather than
      avoiding it (receipt reads `condition_outcome=NONE`, §6.3 check 3 correctly
      REJECTS the conditioned leg as delivery evidence, delivery proven instead by
      the escrow's terminal state). **UPDATED at 2.9 (D-100): stage 6 no longer
      demonstrates that boundary — it asserts what replaced it.** The receipt
      reads `RELEASED`, check 3 ADMITS it, and the same evidence reading
      PENDING/DISPUTED/REFUNDED is refused by name. §6a was re-run live and
      green. The old assertion was a deliberate TRIPWIRE and it fired on 2.9's
      first run, which is the mechanism working. Record: `docs/EXIT_DEMO.md`. `make lint test`
      green; determinism vector byte-identical to the D-082 baseline (covering gate
      named separately: the vector covers nothing here — `scripts/exit_demo.sh` is
      the gate). Findings F-2 (Rust ≥1.82 `reference-types` vs wasmvm 2.2.8) and F-3
      (a check of mine that passed for the wrong reason) recorded in D-091.

- [x] **§6b EXIT DEMO part B — the IBC leg; THE §6 EXIT CRITERION IS ASSERTED** —
      `1aecfbf`, D-092. A REAL ICS-20 USDC transfer over a **LIVE RELAYER** (`cosmos/relayer`
      v2.6.0, `go install`ed — a TOOL, not a module dep; `go.mod`/`go.sum` hashed
      unchanged) between `conclave-dev-1` and `conclave-dev-2`: the buyer holds
      `ibc/8E27BA2D…`, its trace resolving to chain B's `uusdc`, with chain B's
      ICS-20 escrow asserted to have grown by what chain A minted. **D-082
      DISCHARGED.** §6a's whole flow then re-ran on that voucher as the settlement
      denom (mandate `fee_denoms`/ceilings, the buy leg, the escrow's held amount,
      the seller's payout) — ONE code path via `exitState.settleDenom`, which makes
      `scripts/exit_demo.sh` a live regression test of the parametrization (re-run
      green). Stage 5 verifies the receipt against the root held by **chain B's
      on-chain light client of chain A**, using the approved
      **light-client-height-first** inversion: `ReceiptProof` only proves at the tip,
      so the stage reads the height B's client holds and asks A for a proof at
      version H−1 over the generic ABCI route 7683_SURFACE §6.2 documents; the tip
      proof is cross-checked to be byte-identical. §6.3 checks 1–4 all run, check 3
      correctly REJECTING the conditioned leg. **Four negatives, each asserting its
      SPECIFIC failure message**, including the off-by-one (proof at H vs the root
      for H) and the nearest-other-root — the two fail with DIFFERENT messages,
      which is what proves they test different things. Provenance made checkable:
      B's stored root must equal A's own `header(H).AppHash`. **The honest boundary,
      stated everywhere:** B→A is verified IN CONSENSUS by chain A's
      `MsgRecvPacket`; A→B is verified IN THE DRIVER against chain B's root (the
      settler is separate-repo scope) — it is NOT claimed that chain B's state
      machine verified the receipt. ~~Run stays **INTERNAL** (2.9 still a prerequisite
      for external use)~~ — **2.9 CLOSED it (D-100): the receipt now reads
      RELEASED and D-090's condition is DISCHARGED.** What still gates external
      use is verifier-side (a Conclave light client per origin chain, the
      check-4 dedup ledger) plus the dev VK until 3.2. §6b itself was NOT re-run
      at 2.9 — stated as a limit, not inherited from §6a's green. Finding F-1: §6a's D-076 wrong-instance negative asserted
      only `code != 0` — tightened in-task to `ErrInvalidProof`. The predicted
      injected-`Txs[0]` relayer-compat risk did NOT fire (recorded as a negative
      result). Record: `docs/EXIT_DEMO.md`. `make lint test` green; determinism
      vector byte-identical to the D-082 baseline, fingerprinted before/after;
      covering gates named separately (`scripts/exit_demo_ibc.sh` +
      `scripts/exit_demo.sh` — the vector covers nothing here).

- [x] **2.16 Phase-2 boundary record reconciliation — D-095.** The boundary audit
      that closes the phase. **Not a build task** (one banner's strings are the only
      behavioural change), but numbered rather than run as an unnumbered
      reconciliation like D-090 — declining to number the task that fixes
      work-gone-missing would be an unforced irony, and it carries a live gate.
      **The finding:** 2.7 inverted a security semantic and propagated the
      correction into CLAUDE.md, both edge docs and PHASE2_DESIGN's §0/§2.7 — but
      **20 present-tense statements across 5 files still asserted the pre-2.7
      world**, every one of them UNDER-claiming (describing a protection as absent
      that is present). Harmless to a user; **actively harmful to an auditor**,
      since PHASE3_PLAN §3.1.1 told a reviewer `IntentLeg` has no condition field
      and steered them away from `condition_binding.go`, the newest consent code in
      the tree. Corrected under a recorded **load-bearingness rule** (D-095): a
      false statement someone could re-derive a DECISION from is kept + marked +
      corrected **with a forward pointer naming what superseded it and where** (a
      struck block without one still reads as current to a skimmer); incidental
      description is corrected in place. Also: the stale marker at
      `solution.go:143` — which named **CLOSED task 2.7**, Rule 6 sub-rule 3's
      named worst case, one task after the rule was written — retargeted to
      **2.15(a)**; a citation to the test 2.7 DELETED removed from 3 live sites;
      **5 missing §5.1 rows** written (a row-by-row pass cannot surface a MISSING
      row — F-8's mechanism in the receiving document); hash traceability restored
      for the 5 commits cited nowhere; §3.1.2's grep #2 re-keyed to
      `errorsmod.Register` (it hardcoded a 2026-07-28 name list, so
      `condition_binding.go` surfaced only because it happens to ALSO use 1427 —
      the mechanism worked BY LUCK) and the citation + marker sweeps added to the
      same block. **SCOPE ADDITION surfaced mid-build (Rule 8):** `solution.go:154`
      documented rule 6 as "NONE conditions only", false since **2.1a** — older
      than 2.7 and outside the planned fence; corrected in place rather than left
      four lines from one being fixed. `make lint test` + determinism vector green
      in ISOLATION on the source change (byte-identical to the D-082 baseline);
      **`scripts/exit_demo_ibc.sh` re-run at HEAD** — see the exit declaration
      below. **PHASE2_DESIGN Rev 4.**

**PHASE 2 IS EXITED (declared at 2.16, D-095).** All five SPEC §10 tasks are
complete against their own acceptance criteria, and the §6 criterion asserted at
§6b is **re-verified live at HEAD** — §6b had not been run since `1aecfbf`,
across a driver edit (`0d7f167`) and a consent-semantic inversion (`7283b11`), so
the assertion had come to rest on inference; 2.16 converted it to evidence.

**The exit test, recorded so it is re-applied rather than re-argued:** a task is
EXIT-BLOCKING iff SPEC §10's Phase-2 paragraph — the five named tasks plus its
one-sentence exit criterion — cannot be truthfully asserted without it.
Importance drives SEQUENCE; only the SPEC's text drives the GATE. Applied to
every open task it **CONFIRMS** each "off the exit path" row rather than
inheriting it.

**The Phase-2 tail — one uniform rule, not six exceptions.** ~~**2.8, 2.9, 2.10,
2.12, 2.14, 2.15**~~ **UPDATED at 2.14 (D-097): 2.14 is CLOSED, and it produced
two new rows — the tail is now 2.8, 2.9, 2.10, 2.12, 2.15, 2.17, 2.18. UPDATED
AGAIN at 2.17 (D-098): 2.17 is CLOSED and produced NO new rows, so the tail is
2.8, 2.9, 2.10, 2.12, 2.15, 2.18 — the first time executing a tail head has not
produced another head, which is §5.3's "a tail is finished when executing its
head stops producing new heads" reaching its own termination condition.** None is
exit-blocking. They keep their `2.x`
numbers (identifiers, not a schedule — renumbering breaks ~15 `DECISIONS.md`
cross-references and the in-tree markers), and each has a PHASE3_PLAN §5.1 row
written at 2.16, **before** 3.0's pass. A special case for any one of them is how
a ledger acquires exceptions nobody can re-derive — so **2.12 is "sequenced after
3.9 BY DECISION", never "blocked on D6"**: no document creates that gate (D6 is
SPEC §14 tokenomics; 2.12's row cites D-050/D-051, already-decided ADRs), and
recording a dependency no document creates is the floating phrase that produced
audit finding F-3.

**Two live consequences the tail carries.** ~~(a) **2.14** — non-test `solver/`
contains zero reads of `Condition`, so the reference solver would propose a
**slashable (5%)** solution the first time it meets a condition-signing intent;
the only remaining item with a live functional defect, and why it sequences
first.~~ **(a) is CLOSED by 2.14 (D-097): `solver.Solve` attaches, and drops any
candidate the chain would reject rather than proposing it.** ~~(b) **2.9** — the §6
run stays **INTERNAL**; 2.9 is a hard prerequisite for any external-facing use of
that evidence, and 2.7 widened it.~~ **(b) is CLOSED by 2.9 (D-100): the field is
truthful, the §6a run re-verified it live, and D-090's condition is DISCHARGED —
and the task found F-16, that the mitigation accepted in its place was inert.**

~~**A THIRD live consequence, discovered while closing (a) — task 2.17
(D-097).**~~ **CLOSED by task 2.17 (D-098) — the text below is the finding as
filed, retained because the correction it received is the interesting part.**
The 5%/20% figure in (a) was itself wrong about the mechanism: those SPEC §6.4
slashes **never land on the tx path**, because `slashSolver` is called and then
an error is returned, so the write is reverted with the failing message. A
rejected proposal costs a solver gas only. Verified on both the invalid-solution
(`1412`) and equivocation (`1410`) paths; green everywhere until now because
every in-tree assertion calls the keeper directly on an un-cache-wrapped context.
It is the economic assumption the whole solver-untrusted model rests on, so it
outranks the rest of the tail on severity even though it is not exit-blocking.

**THE CORRECTION (D-098), and it is a correction of a correction.** "Those SPEC
§6.4 slashes never land on the tx path" is TRUE as written but was read as the
broader "the §6.4 slash does not land", and that is **over-broad**. x/session
slashes in three places; the third — `conclude.go`'s `conclude_failed` 5%, when
a WINNING solution fails at settlement — runs in EndBlock on the parent context,
where no per-message branch exists to discard it. **It was never broken**, and
2.17 verified that through a real block rather than inheriting either claim.
A task that corrects an over-claim is the likeliest place to produce the mirror
over-claim, and the guard against it is the same rule that found the original
defect: Rule 4 step 5, applied to your own finding.

**PHASE3_PLAN task 3.0 is TRIGGERED** and now plans from a settled boundary. Four
obligations are written INTO 3.0's criteria rather than pointed at it (D-095):
run §3.1.2's re-derivation from the tree; read §3.1.1 as a **correction target**,
not only a diff base (a grep-diff surfaces additions and cannot surface that
existing prose went false — exactly how §3.1.1 came to misdescribe the consent
model); re-verify the §5.1 row **SET**, enumerating from this ledger; and treat a
task's NARROWING edits as the trigger to re-check every item pointed at it
(D-093's input — the Rule-6 one-way-pointer failure has now recurred four times).

## Phase-3 plan (**THE PHASE AUTHORITY** — docs/PHASE3_PLAN.md Rev 1, D-096)

- [x] **3.0 Phase-3 plan Rev at the Phase-2 boundary — D-096.** The entry gate.
      **Docs-only** (no pin, no source byte). Ran a **toolchain spike FIRST**, on a
      throwaway branch destroyed afterwards, and the spike **refuted the
      load-bearing half of FLAG P3-B at the artifact**: a `go` directive is a
      MINIMUM, `kyber-bls12381 v0.3.1` declares `go 1.18`, and **`go 1.25.12` with
      every pin untouched** builds, vets, passes 17/17 packages + 24/24 crypto, and
      returns the determinism vector **byte-identical to D-082**. The platform was
      never trapped. The real go-1.26 binder is **`bytedance/sonic v1.14.0`**
      (a `//go:linkname` into runtime internals removed by Go 1.26's map rework,
      reached via `cosmossdk.io/log`) — **not kyber and not block-sdk**; the
      recorded block-sdk hypothesis is REFUTED, and go 1.26 is reachable for **four
      indirect `go.mod` lines**. The 2025.1 stack resolves MVS-clean with **nothing
      transitive above `go 1.23.8`** and **one** source-level compile error
      (`app/cvm/encoder.go:58`) — **compile-only evidence, carried at that
      strength**. Consequence: **3.3 SPLITS** into **3.3a** (toolchain + the 16
      reachable advisories + CometBFT v0.38.25 + golangci-lint, pulled AHEAD of the
      Phase-2 tail except 2.14) and **3.3b** (SDK-family migration, two-stop, still
      gates 3.8). All **six** written-in obligations discharged with evidence;
      **obligation 3's mechanism PROVEN** by the `6d6b730` calibration (which also
      caught an item nobody seeded — HEAD `15c2470` is cited nowhere). New findings
      **F-9…F-14** and gap rows **G-1…G-4**. The D-095 methodology amendment is
      **ADOPTED** with its mechanical form verbatim, plus a companion rule
      (**a FLAG is a CLAIM**) — both owed to METHODOLOGY as **F-14**.
      `make lint test` + vector green at `15c2470` before the Rev; source-only
      fingerprint proves docs-only.

- [x] **3.3a Toolchain + security patching — D-099.** The security-patch vehicle.
      **go 1.23.12 → 1.26.5** with cosmos-sdk / ibc-go / wasmd / block-sdk / kyber
      / kyber-bls12381 / gnark **all untouched** (asserted mechanically before
      every gate, not promised). **1.26 over 1.25 on evidence the 3.0 spike did
      not have: `go1.27rc2` is published**, so 1.25 leaves the support window
      within weeks and a security-patch vehicle must not land on a dying line.
      **Advisories 46 → 6** — and the inherited figure was **16**, which did not
      reproduce; task-time measurement governs. All 31 stdlib advisories closed by
      the toolchain alone; the 6 residuals **all have no published fix**
      (SDK x/crisis ×2 + slashing-evasion, msgpack ×2 via wasmvm, openpgp via
      go-getter), each accepted-risk with reasoning. **The "0" is licensed by a
      known-positive control**: the same command in the same invocation still
      reports 46 on the retained pre-patch binary. **Nine causes, nine isolated
      vector runs, all five D-098 hashes IDENTICAL every time** — including
      **iavl v1.2.4→v1.2.8 alone**, which the plan pre-committed to treating as a
      defect if it moved. It did not. `golangci-lint` 1.64.8 → **v2.12.2**: both
      walls hit in one command (v1 refuses the new directive; v2 refuses the old
      config), fixed by pinning it in the Makefile and **building it from source
      with the repo's own toolchain**, so the coupling holds by construction.
      **AUDIT F-5/F-6 CLOSED**, but F-5 not where it was assumed — `forbidigo`
      has measured positional blind spots on **both** linter majors, so the ban
      lives in `scripts/determinism_guards.sh`; all five guards **watched red on
      their predicted guard**. **F-13's check BUILT** (`make inventory-rederive`),
      with three defects in the check itself found and fixed before its output was
      trusted, and both failing branches proven live. **F-15: there was no CI at
      all**, while four criteria across three documents required it — FLAG P3-B's
      shape recurring inside the same plan. New tasks **3.13/3.14/3.15/3.16**.

- [ ] **Agent payments roadmap, Phase 6 (D-110).** Local rehearsal and
      review brief landed on the Phase 5 source at `d19cfd2`. Integration
      history includes `6d198c3`, `1bc23be`, `39feee1` and `9234099`.
      See `docs/TESTNET_REHEARSAL.md`. Independent review, a live upgrade
      and the public multi-host testnet remain open.
- [x] **Agent payments roadmap, Phase 5 (D-109).** Extend the marketplace
      from `5e718ec` with signed delivery evidence, local buyer history and
      verification against a trusted node. Native reputation stays separate.
      See `edge/agent/PROVIDERS.md` for recovery and verification limits.
- [x] **Agent payments roadmap, Phase 4 (D-108).** Extend the local
      agent package from `3393a48` with Sigil discovery, sealed quote
      requests and responses, and explicit selection under a spending cap.
      See `edge/agent/PROVIDERS.md` for the two-provider test and trust model.
- [x] **Agent payments roadmap, Phase 3 (D-107).** A prepaid CVM
      channel batches signed report usage on top of the `53cf8c5` gateway.
      See `edge/channel/README.md` for the local deployment, limits and
      direct versus channel measurement. Release review remains separate.
- [x] **Agent payments roadmap, Phase 2 (D-106).** The isolated
      `edge/agent` reference package exercises the delegated spending rules
      from `a831908` through Python, TypeScript, MCP and the Conclave x402
      adapter. See its README for the disposable devnet exercise and limits.
- [x] **Agent payments roadmap, Phase 1 (D-105).** The development
      branch integrates the D-104 platform and the 3.4 spending policy.
      The agent roadmap has its own numbering. Deployment gates remain in
      the Phase 3 plan. The base includes the README updates `31bcae4` and
      `fe20faa` and solver tests `fea0c2d` merged in `737c620`.
- [x] **3.4 Delegated spending rules.** Explicit message rules and native
      quantity limits replace the proposed price-based valuation. See
      D-105 for client changes, reservation settlement and fee consent.
- [ ] **3.3b SDK-family migration in progress.** D-104 covers SDK
      v0.53.9, IBC v10, Wasm, signature compatibility and local rehearsal.
      Keep this gate open for the cryptographic review, maintenance and
      release-family decisions, and attribution of the simulation changes.
      D-103 preserves the earlier SDK control.
- [x] **3.15 Syntax-based determinism guard (D-102).** Inspect all syntax
      positions in the consensus file list and retain G1/G2 as backstops.
- [x] **3.16 Historical commit references (D-102).** Feature hashes appear
      on their ledger rows. The remaining history covers the mirror helper
      (`a3fb027`), conventions (`7210b99`), session workflow (`4e50907`),
      Phase 1 design (`584f525`) and its initial status update (`a260a00`).
      The most recent ledger correction is `90a1b5d` for 2.9.

- [ ] **3.17 Simulation compatibility on future SDK changes.** Recheck
      the RNG draw count, pinned seed timestamp and independent process
      hashes whenever the SDK changes. Remove the genesis time override
      only if the SDK resumes drawing the identical seeded value.
- [ ] **3.19 SDK deprecation review.** Reassess the targeted SA1019
      exclusions for invariants, legacy parameter migrations and simulation
      flags after the dependency migration. Keep invariant coverage and
      remove each exception once its replacement has a test.

### The plan as originally proposed (D-080)

Authored 2026-07-10 mid-Phase-2 at `b2f633b` (research + planning session,
docs-only). **This session carries no Phase-2 task number** — it is a
plan-authoring session, not a ledger task, and it is noted here so the commit
maps to something (Rev 3, D-090).
**SPEC §10's Phase 3 is Chambers ALONE**; the plan proposes the surrounding
production-readiness scope with three-class authority labels in every section
header ([SPEC §10 PHASE 3] / [SPEC-MANDATED, NOT PHASE-NUMBERED] /
[PROPOSED — BEYOND CURRENT SPEC]). **NOT yet the phase authority** — task 3.0
(Rev at the Phase-2 boundary) re-validates it, and its precondition is now met.
**Status of that gate (D-095):** the Phase-2 ledger is CLOSED — 2.0–2.7, 2.11,
2.13, 2.16, §6a and §6b are DONE, **Phase 2 is EXITED**, and the six-task tail
(2.8, 2.9, 2.10, 2.12, 2.14, 2.15) is off the exit path with a §5.1 row each,
written at 2.16 so 3.0's row-by-row pass has a complete SET to verify. **3.0 is
TRIGGERED** and carries four obligations written into its criteria (see the exit
declaration in the Phase-2 ledger above). Headline structure: 3.1 audit = the gating dependency (opens with an
adopt-vs-audit STOP); 3.3 platform migration GATES the public testnet (go 1.23
+ SDK v0.50 + ibc-go v8 all EOL, block-sdk archived — D-080 research record);
3.11 Chambers = the one spec-named task, design-doc-first. ~~Carries §5.2
advisories for the remaining Phase-2 tasks (x402 v1.0 timing → 2.3; ibc-go v8
EOL supersedes D-077's "v8 suffices" → 2.5's plan-stop).~~ **All three §5.2
advisories are SPENT (D-095): 2.3/2.4/2.5 have closed, and 2.5's plan-stop
consumed the v8-EOL advisory into D-081's recorded POSTURE.** The transferable
working discipline is codified in **docs/METHODOLOGY.md** (10 rules + the
per-task checklist); Phase-3 sessions bootstrap from CLAUDE.md + SPEC +
DECISIONS + PHASE3_PLAN + METHODOLOGY.
