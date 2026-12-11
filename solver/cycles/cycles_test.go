package cycles

import (
	"testing"

	"cosmossdk.io/math"
	sdk "github.com/cosmos/cosmos-sdk/types"

	"github.com/AryaSingh22/conclave/solver/match"
	sessiontypes "github.com/AryaSingh22/conclave/x/session/types"
	veiltypes "github.com/AryaSingh22/conclave/x/veil/types"
)

func coin(denom string, amt int64) veiltypes.IntentLeg {
	c := sdk.Coin{Denom: denom, Amount: math.NewInt(amt)}
	return veiltypes.IntentLeg{Asset: &veiltypes.IntentLeg_Coin{Coin: &c}}
}

func svc(schema string, units int64) veiltypes.IntentLeg {
	return veiltypes.IntentLeg{Asset: &veiltypes.IntentLeg_Svc{Svc: &veiltypes.ServiceVoucher{Schema: schema, Units: math.NewInt(units)}}}
}

func intent(id string, give, want veiltypes.IntentLeg, partial bool) match.OpenIntent {
	return match.OpenIntent{ID: id, Sigil: "sigil-" + id, Give: []veiltypes.IntentLeg{give}, Want: []veiltypes.IntentLeg{want}, AllowPartial: partial}
}

// A gives 10 aaa for 20 bbb, B gives 20 bbb for 40 ccc, C gives 40 ccc for 10 aaa.
func threeWay() []match.OpenIntent {
	return []match.OpenIntent{
		intent("c", coin("ccc", 40), coin("aaa", 10), false),
		intent("a", coin("aaa", 10), coin("bbb", 20), false),
		intent("b", coin("bbb", 20), coin("ccc", 40), false),
	}
}

func price(t *testing.T, m sessiontypes.Match, base string) math.LegacyDec {
	t.Helper()
	for _, p := range m.ClearingPrices {
		if p.Base == base {
			return p.Price
		}
	}
	t.Fatalf("no price for %s in %+v", base, m.ClearingPrices)
	return math.LegacyDec{}
}

func TestFindThreePartyCycle(t *testing.T) {
	groups := Find(threeWay())
	if len(groups) != 1 {
		t.Fatalf("want one cycle, got %d", len(groups))
	}
	alts := groups[0]
	if len(alts) != 3 {
		t.Fatalf("want one pricing per coin give-asset (3), got %d", len(alts))
	}
	m := alts[0] // anchored on "aaa", the first in sorted order
	if got := m.IntentIds; len(got) != 3 || got[0] != "a" || got[1] != "b" || got[2] != "c" {
		t.Fatalf("intent ids %v", got)
	}
	// B pays A, C pays B, A pays C, each exactly what the consumer wants.
	wantLegs := []struct {
		from, to, denom string
		amt             int64
	}{{"sigil-b", "sigil-a", "bbb", 20}, {"sigil-c", "sigil-b", "ccc", 40}, {"sigil-a", "sigil-c", "aaa", 10}}
	for i, w := range wantLegs {
		l := m.Legs[i]
		if l.FromSigil != w.from || l.ToSigil != w.to || l.GetCoin().Denom != w.denom || !l.GetCoin().Amount.Equal(math.NewInt(w.amt)) {
			t.Fatalf("leg %d = %+v, want %+v", i, l, w)
		}
	}
	for _, p := range m.ClearingPrices {
		if p.Quote != "aaa" {
			t.Fatalf("every price should be quoted in the anchor, got %+v", p)
		}
	}
	if !price(t, m, "aaa").Equal(math.LegacyOneDec()) ||
		!price(t, m, "bbb").Equal(math.LegacyMustNewDecFromStr("0.5")) ||
		!price(t, m, "ccc").Equal(math.LegacyMustNewDecFromStr("0.25")) {
		t.Fatalf("prices %+v", m.ClearingPrices)
	}
	// Every party gives and receives the same value at these prices.
	if !price(t, m, "aaa").MulInt64(10).Equal(price(t, m, "bbb").MulInt64(20)) ||
		!price(t, m, "bbb").MulInt64(20).Equal(price(t, m, "ccc").MulInt64(40)) {
		t.Fatal("clearing prices do not balance")
	}
	if q := alts[1].ClearingPrices[0].Quote; q != "bbb" {
		t.Fatalf("second alternative should be anchored on bbb, got %s", q)
	}
}

func TestFindIsDeterministic(t *testing.T) {
	in := threeWay()
	reversed := []match.OpenIntent{in[2], in[1], in[0]}
	a, b := Find(in), Find(reversed)
	if len(a) != 1 || len(b) != 1 || a[0][0].IntentIds[0] != b[0][0].IntentIds[0] {
		t.Fatalf("input order changed the result: %+v vs %+v", a, b)
	}
}

func TestFindTwoPartySwap(t *testing.T) {
	groups := Find([]match.OpenIntent{
		intent("x", coin("aaa", 5), coin("bbb", 7), false),
		intent("y", coin("bbb", 7), coin("aaa", 5), false),
	})
	if len(groups) != 1 || len(groups[0][0].Legs) != 2 {
		t.Fatalf("want a two-leg swap, got %+v", groups)
	}
}

func TestFindNoCycle(t *testing.T) {
	in := threeWay()[1:] // drop C: nobody gives ccc / wants aaa
	if groups := Find(in); len(groups) != 0 {
		t.Fatalf("want no cycle, got %+v", groups)
	}
	if groups := Find(nil); len(groups) != 0 {
		t.Fatal("no intents, no cycles")
	}
}

func TestFindPartialFillNeedsAllowPartial(t *testing.T) {
	// B offers 30 bbb but A wants only 20.
	build := func(partial bool) []match.OpenIntent {
		return []match.OpenIntent{
			intent("a", coin("aaa", 10), coin("bbb", 20), false),
			intent("b", coin("bbb", 30), coin("aaa", 10), partial),
		}
	}
	if groups := Find(build(false)); len(groups) != 0 {
		t.Fatal("an over-sized give without allow_partial must not be split")
	}
	groups := Find(build(true))
	if len(groups) != 1 {
		t.Fatalf("allow_partial should let B fill A's 20, got %+v", groups)
	}
	leg := groups[0][0].Legs[0]
	if leg.FromSigil != "sigil-b" || !leg.GetCoin().Amount.Equal(math.NewInt(20)) {
		t.Fatalf("B should hand over exactly 20 bbb, got %+v", leg)
	}
}

func TestFindNeverOverfillsAWant(t *testing.T) {
	// B offers less than A wants: no fill, partial or not.
	groups := Find([]match.OpenIntent{
		intent("a", coin("aaa", 10), coin("bbb", 20), true),
		intent("b", coin("bbb", 15), coin("aaa", 10), true),
	})
	if len(groups) != 0 {
		t.Fatalf("a give smaller than the want cannot fill it, got %+v", groups)
	}
}

func TestFindUsesEachIntentOnce(t *testing.T) {
	in := append(threeWay(), intent("d", coin("ccc", 40), coin("aaa", 10), false))
	groups := Find(in)
	if len(groups) != 1 {
		t.Fatalf("D competes with C for the same cycle; want one group, got %d", len(groups))
	}
	seen := map[string]bool{}
	for _, id := range groups[0][0].IntentIds {
		if seen[id] {
			t.Fatalf("intent %s used twice", id)
		}
		seen[id] = true
	}
	if seen["d"] {
		t.Fatal("C comes first in id order, so D should be left out")
	}
}

func TestFindSkipsCyclesWithNoCoin(t *testing.T) {
	groups := Find([]match.OpenIntent{
		intent("a", svc("x", 1), svc("y", 2), false),
		intent("b", svc("y", 2), svc("x", 1), false),
	})
	if len(groups) != 0 {
		t.Fatalf("a cycle with no coin cannot be priced in a coin numeraire, got %+v", groups)
	}
}

func TestFindSkipsMultiLegIntents(t *testing.T) {
	in := threeWay()
	in[0].Give = append(in[0].Give, coin("zzz", 1))
	if groups := Find(in); len(groups) != 0 {
		t.Fatalf("an intent with two give legs is out of Phase-0 scope, got %+v", groups)
	}
}
