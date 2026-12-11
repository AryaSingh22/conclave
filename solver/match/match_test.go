package match

import (
	"testing"

	"cosmossdk.io/math"
	sdk "github.com/cosmos/cosmos-sdk/types"

	veiltypes "github.com/AryaSingh22/conclave/x/veil/types"
)

func coinLeg(denom string, amt int64) veiltypes.IntentLeg {
	c := sdk.Coin{Denom: denom, Amount: math.NewInt(amt)}
	return veiltypes.IntentLeg{Asset: &veiltypes.IntentLeg_Coin{Coin: &c}}
}

func svcLeg(schema string, units int64) veiltypes.IntentLeg {
	return veiltypes.IntentLeg{Asset: &veiltypes.IntentLeg_Svc{Svc: &veiltypes.ServiceVoucher{Schema: schema, Units: math.NewInt(units)}}}
}

func dataLeg(hash []byte) veiltypes.IntentLeg {
	return veiltypes.IntentLeg{Asset: &veiltypes.IntentLeg_Data{Data: &veiltypes.DataGrant{ContentHash: hash}}}
}

func TestLegKeyAmount(t *testing.T) {
	cases := []struct {
		name    string
		leg     veiltypes.IntentLeg
		wantKey string
		wantAmt int64
		ok      bool
	}{
		{"coin", coinLeg("uusdc", 42), "uusdc", 42, true},
		{"service voucher", svcLeg("cmpt", 7), "svc/cmpt", 7, true},
		{"data grant counts as one", dataLeg([]byte{0xab, 0x01}), "data/ab01", 1, true},
		{"no asset", veiltypes.IntentLeg{}, "", 0, false},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			key, amt, ok := LegKeyAmount(tc.leg)
			if ok != tc.ok || key != tc.wantKey || !amt.Equal(math.NewInt(tc.wantAmt)) {
				t.Fatalf("got (%q, %s, %v), want (%q, %d, %v)", key, amt, ok, tc.wantKey, tc.wantAmt, tc.ok)
			}
		})
	}
}

func TestIsCoinDenom(t *testing.T) {
	for key, want := range map[string]bool{
		"uusdc":     true,
		"ibc/ABCD":  true,
		"svc/cmpt":  false,
		"data/ab01": false,
		"":          false,
	} {
		if got := IsCoinDenom(key); got != want {
			t.Errorf("IsCoinDenom(%q) = %v, want %v", key, got, want)
		}
	}
}

func TestSingleGiveWant(t *testing.T) {
	one := OpenIntent{Give: []veiltypes.IntentLeg{coinLeg("a", 1)}, Want: []veiltypes.IntentLeg{coinLeg("b", 2)}}
	if _, _, ok := one.SingleGiveWant(); !ok {
		t.Fatal("one give and one want should be accepted")
	}
	two := OpenIntent{Give: []veiltypes.IntentLeg{coinLeg("a", 1), coinLeg("c", 1)}, Want: one.Want}
	if _, _, ok := two.SingleGiveWant(); ok {
		t.Fatal("two give legs should be refused")
	}
	none := OpenIntent{Give: one.Give}
	if _, _, ok := none.SingleGiveWant(); ok {
		t.Fatal("no want leg should be refused")
	}
}

func TestLegToSettle(t *testing.T) {
	for _, leg := range []veiltypes.IntentLeg{coinLeg("uusdc", 5), svcLeg("cmpt", 3), dataLeg([]byte{1})} {
		out := LegToSettle("from", "to", leg)
		if out.FromSigil != "from" || out.ToSigil != "to" || out.Asset == nil {
			t.Fatalf("bad settle leg %+v for %+v", out, leg)
		}
	}
	if out := LegToSettle("f", "t", veiltypes.IntentLeg{}); out.Asset != nil {
		t.Fatalf("a leg with no asset should settle nothing, got %+v", out.Asset)
	}
}

func TestLegToSettleAmount(t *testing.T) {
	coin := coinLeg("uusdc", 100)
	out, ok := LegToSettleAmount("f", "t", coin, math.NewInt(40))
	if !ok || !out.GetCoin().Amount.Equal(math.NewInt(40)) || out.GetCoin().Denom != "uusdc" {
		t.Fatalf("partial coin leg: got %+v, %v", out, ok)
	}
	if !coin.GetCoin().Amount.Equal(math.NewInt(100)) {
		t.Fatal("the intent's own leg must not be changed by a partial fill")
	}

	svc := svcLeg("cmpt", 9)
	out, ok = LegToSettleAmount("f", "t", svc, math.NewInt(4))
	if !ok || !out.GetSvc().Units.Equal(math.NewInt(4)) || !svc.GetSvc().Units.Equal(math.NewInt(9)) {
		t.Fatalf("partial service leg: got %+v, %v", out, ok)
	}

	data := dataLeg([]byte{1})
	if _, ok := LegToSettleAmount("f", "t", data, math.OneInt()); !ok {
		t.Fatal("a whole data grant should settle")
	}
	if _, ok := LegToSettleAmount("f", "t", data, math.NewInt(2)); ok {
		t.Fatal("a data grant cannot be split")
	}
	if _, ok := LegToSettleAmount("f", "t", veiltypes.IntentLeg{}, math.OneInt()); ok {
		t.Fatal("a leg with no asset should be refused")
	}
}

func TestDecodeOpenIntent(t *testing.T) {
	payload := veiltypes.IntentPayload{Give: []veiltypes.IntentLeg{coinLeg("a", 1)}, Want: []veiltypes.IntentLeg{svcLeg("cmpt", 2)}}
	ct, err := payload.Marshal()
	if err != nil {
		t.Fatal(err)
	}
	env, err := (&veiltypes.IntentEnvelope{AllowPartial: true}).Marshal()
	if err != nil {
		t.Fatal(err)
	}
	rec := veiltypes.IntentRecord{Intent: veiltypes.SealedIntent{Id: "i1", SenderSigil: "s1", Ciphertext: ct, Envelope: env}}

	oi, ok := DecodeOpenIntent(rec)
	if !ok || oi.ID != "i1" || oi.Sigil != "s1" || !oi.AllowPartial || len(oi.Give) != 1 || len(oi.Want) != 1 || oi.Condition != nil {
		t.Fatalf("decoded %+v, %v", oi, ok)
	}

	rec.Intent.Envelope = []byte{0xff, 0xff, 0xff}
	oi, ok = DecodeOpenIntent(rec)
	if !ok || oi.AllowPartial {
		t.Fatalf("a bad envelope should still decode, with allow_partial off: %+v, %v", oi, ok)
	}

	rec.Intent.Ciphertext = []byte{0xff, 0xff, 0xff}
	if _, ok := DecodeOpenIntent(rec); ok {
		t.Fatal("a payload that does not unmarshal is not a matchable intent")
	}
}
