#!/usr/bin/env bash
#
# scripts/inventory_rederive.sh — PHASE3_PLAN §3.1.2's standing obligation, made
# executable (AUDIT/Rev-1 finding F-13, built at task 3.3a — D-099).
#
# WHY IT IS A COMMITTED ARTIFACT AND NOT A BLOCK OF PROSE. The authored-surface
# inventory has gone stale TWICE (D-066's four-piece claim vs task 1.7's
# consensus-integration surface; AUDIT_SCOPE §2.2 vs tasks 2.1–2.6), each time
# because a hand-maintained document was trusted instead of the tree. A grep
# block living in a plan is reproducible only by whoever retypes it. F-13 adds
# the sharper reason: the commit-citation gap RELOCATES TO THE NEWEST COMMIT
# EVERY TIME, so fixing it by hand is a treadmill and only a check ends it.
#
# Steps 1–7 are §3.1.2's block verbatim in behaviour. Step 8 is NEW: F-13's
# "enumerate commits from git log and assert every one is cited somewhere",
# tolerating exactly the HEAD-cannot-cite-itself case and no other.
#
# Exit status: 0 only if the ASSERTING steps (6, 7, 8) are clean. Steps 1–5 are
# INVENTORY steps — they print a surface to be diffed by a human against
# AUDIT_SCOPE_1.8.md §2.2 and PHASE3_PLAN §3.1.1, and cannot self-assert.
set -uo pipefail

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO"
RC=0
hdr() { echo; echo "=============== $* ==============="; }

hdr "1. crypto surface: what imports a crypto primitive"
grep -rln 'drand/kyber\|consensys/gnark\|groth16\|encrypt/ibe\|crypto/aes\|crypto/rand' \
     --include='*.go' . | grep -v '_test.go' | sort

hdr "2. authorization chokepoints (keyed on the REGISTRATION SITE, not a name list)"
grep -rn 'errorsmod\.Register' --include='*.go' x/ app/ | grep -v '_test.go'
ERRS=$(grep -rhoE '^\s*(Err[A-Za-z0-9_]+)\s*=\s*errorsmod\.Register' \
       --include='*.go' x/ app/ | grep -oE 'Err[A-Za-z0-9_]+' | sort -u | paste -sd'|')
echo "--- referenced at: ---"
grep -rnE "($ERRS)" --include='*.go' x/ app/ | grep -v '_test.go' | wc -l
echo "    (count only; run the grep by hand when diffing the inventory)"

hdr "3. key material + share custody"
grep -rln 'PrivKey\|SecretShare\|KeyShare\|ShareProvider\|dkg_shares' \
     --include='*.go' . | grep -v '_test.go' | sort

hdr "4. consensus-path recover() sites (each a fail-closed panic boundary)"
grep -rn 'recover()' --include='*.go' x/ app/ crypto/ | grep -v '_test.go'
echo "--- count: $(grep -rn 'recover()' --include='*.go' x/ app/ crypto/ | grep -vc '_test.go') ---"

hdr "5. ante-chain composition (order is security-bearing)"
grep -n 'Decorator' app/ante.go

hdr "6. CITATION RESOLUTION — every Test* cited by an authority doc must resolve"
DOCS="docs/EXIT_DEMO.md docs/PHASE2_DESIGN.md docs/PHASE3_PLAN.md \
      docs/edge/X402_SURFACE.md docs/edge/7683_SURFACE.md docs/AUDIT.md \
      docs/AUDIT_SCOPE_1.8.md CLAUDE.md docs/METHODOLOGY.md"
# grep -v '^>' drops keep-and-mark blocks: a SUPERSEDED block QUOTES an old
# claim and may legitimately cite a deleted test. That convention is what makes
# this sweep discriminating rather than red forever (Rule 7 step 4).
UNRESOLVED=$(comm -23 \
  <(grep -rhE 'Test[A-Za-z0-9_]+' $DOCS | grep -v '^\s*>' | grep -oE 'Test[A-Za-z0-9_]+' | sort -u) \
  <(grep -rhoE '^func (Test[A-Za-z0-9_]+)' --include='*_test.go' . | sed 's/^func //' | sort -u))
# KNOWN NON-FINDINGS — anything NOT here is a finding. Each entry names why.
#   TestKyberRecoverCommit  — a doc WRAPS ...SelectsLowestIndex across two lines
#   Testnet                 — an English word, not a citation
#   TestSignedConditionIsPermissionNotRequirement_BoundaryPin — DELETED by 2.7
#     (D-094); survives only inside marked supersession blocks + this allowlist
#   TestEquivocationSlashAlsoDoesNotPersist — DELETED by 2.17 (D-098), BY ITS OWN
#     INSTRUCTION. Added to this allowlist at task 3.3a (D-099), and the reason
#     matters more than the entry: the surviving citation is in CLAUDE.md's
#     ledger row for task 2.17 ITSELF, where it is not a claim about the tree but
#     a record of what 2.17 was REQUIRED to do — "MUST go red and be replaced
#     with the slash assertions, not relaxed". The task did it; the replacement
#     is TestEquivocationSlashPersists (app/solver_conformance_test.go:441).
#     A satisfied instruction inside a CLOSED row is exactly the case §3.1.2
#     predicts this sweep cannot filter by format, because ledger rows mark
#     supersession with strikethrough rather than a blockquote. Allowlisting is
#     the designed answer; SILENCING THE CHECK IS NOT. If this name ever appears
#     outside 2.17's row, it IS a finding.
ALLOW='^(TestKyberRecoverCommit|Testnet|TestSignedConditionIsPermissionNotRequirement_BoundaryPin|TestEquivocationSlashAlsoDoesNotPersist)$'
REAL=$(echo "$UNRESOLVED" | grep -vE "$ALLOW" | grep -v '^$' || true)
if [ -n "$REAL" ]; then
  echo "FINDING — cited but unresolved:"; echo "$REAL" | sed 's/^/    /'; RC=1
else
  echo "clean (allowlisted-only)"
fi

hdr "7. MARKER OWNERSHIP — every CONCLAVE-TODO must name an OPEN task"
# Extract explicit owners only. Past task numbers in the same comment
# document provenance and must never satisfy or fail ownership (F-18).
python3 scripts/marker_owners.py || RC=1

hdr "8. COMMIT CITATION — every commit must be cited somewhere (F-13)"
# The gap relocates to the newest commit every time, so it is checked, not fixed.
# HEAD is the ONE tolerated exception: a commit cannot cite its own hash.
HEADSHA=$(git rev-parse --short=7 HEAD)
MISSING=""
while read -r sha; do
  [ "$sha" = "$HEADSHA" ] && continue
  if ! grep -rqF "$sha" docs/ CLAUDE.md 2>/dev/null; then
    MISSING="$MISSING $sha"
  fi
done < <(git log --format='%h' --abbrev=7)
if [ -n "$MISSING" ]; then
  echo "FINDING — commits cited nowhere:$MISSING"; RC=1
else
  echo "clean — every commit except HEAD ($HEADSHA, cannot cite itself) is cited"
fi

echo
if [ "$RC" -eq 0 ]; then
  echo "inventory_rederive: asserting steps (6,7,8) CLEAN"
else
  echo "inventory_rederive: FINDINGS above — each must get an owner (Rule 6)" >&2
fi
exit "$RC"
