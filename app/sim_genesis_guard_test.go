package app_test

// F-19 GUARD (task 3.3b cause 1).
//
// WHY THIS EXISTS, AND WHY IT IS NOT DEFERRED TO 3.5. The determinism gate's
// genesis timestamp stopped being a function of the seed when cosmos-sdk v0.53
// changed the -GenesisTime flag default from 0 to time.Now().Unix() and deleted
// the `RandTimestamp(r)` branch in testutil/sims/state_helpers.go. The defect
// arrived through a DEPENDENCY, so it can return with any future bump — which
// is precisely why the guard lands with the bump that found it rather than in a
// later gate-hardening task two causes downstream.
//
// WHY TestAppStateDeterminism CANNOT COVER THIS. It compares run_0 against
// run_1 INSIDE ONE PROCESS, and simConfig() is evaluated once per process, so a
// wall-clock input is frozen for the whole run and both runs agree. An
// in-process check is STRUCTURALLY BLIND to a per-process input. Only
// scripts/sim_determinism.sh's two independent invocations can see one — and on
// the run that found this, pass 1 was OOM-killed before pass 2 could contradict
// it. A resource kill on either pass silently downgrades the gate to the weaker
// in-process check, which is why sim_determinism.sh now names a kill as its own
// hard failure rather than as an abort.
//
// This test deliberately needs NO -Enabled flag: it never calls
// SimulateFromSeed, so it runs in `make test` and in CI on every push, which is
// where a dependency-introduced regression of this class should be caught.

import (
	"math/rand"
	"testing"
	"time"

	dbm "github.com/cosmos/cosmos-db"
	simtypes "github.com/cosmos/cosmos-sdk/types/simulation"
	"github.com/cosmos/cosmos-sdk/x/simulation"
)

// seed1GenesisTime is what simtypes.RandTimestamp yields for seed 1 once
// RandomParams has consumed its draws — i.e. what cosmos-sdk v0.50.15 produced,
// and what the D-098 baseline was measured on. Pinned BY VALUE so that a change
// to RandTimestamp itself fails here by name, rather than surfacing as an
// unexplained vector movement several causes later.
const seed1GenesisTime = "2175-02-18T08:40:16Z"

func TestSimGenesisTimeIsSeedDerived(t *testing.T) {
	build := func(genesisTimeCfg int64) time.Time {
		t.Helper()
		cfg := simConfig()
		cfg.Seed = 1
		cfg.GenesisTime = genesisTimeCfg
		db := dbm.NewMemDB()
		a := newSimAppCfg(t, db, simAppCfg{invCheckPeriod: 0})
		r := rand.New(rand.NewSource(cfg.Seed))
		p := simulation.RandomParams(r)
		accs := simtypes.RandomAccounts(r, p.NumKeys())
		_, _, _, ts := simAppStateFn(a)(r, accs, cfg)
		return ts.UTC()
	}

	// 1. The value is the seed-derived one, pinned.
	got := build(0)
	if got.Format(time.RFC3339) != seed1GenesisTime {
		t.Fatalf("sim genesis time for seed 1 is %s, want %s — the harness is no longer "+
			"drawing it from the seeded rng (F-19: SDK v0.53 deleted RandTimestamp from "+
			"AppStateFn, so app/sim_test.go must take the draw back)",
			got.Format(time.RFC3339), seed1GenesisTime)
	}

	// 2. And it is INDEPENDENT of config.GenesisTime — the wall-clock channel
	//    the SDK opened. Without this second assertion the pin above still
	//    passes on a tree where the value happens to be right for the wrong
	//    reason, which is the shape of every finding in this task.
	wall := build(time.Now().Unix())
	if !wall.Equal(got) {
		t.Fatalf("sim genesis time depends on config.GenesisTime (%s vs %s) — the gate's "+
			"input is wall-clock dependent, which is AUDIT F-1's class (D-063) arriving "+
			"through a dependency instead of through our own harness",
			wall.Format(time.RFC3339), got.Format(time.RFC3339))
	}
}
