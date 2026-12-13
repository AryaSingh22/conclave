package keeper

import (
	"testing"

	"cosmossdk.io/math"
	sdk "github.com/cosmos/cosmos-sdk/types"
	"github.com/stretchr/testify/require"

	mandatetypes "github.com/AryaSingh22/conclave/x/mandate/types"
	"github.com/AryaSingh22/conclave/x/veil/types"
)

// Use the real mandate index and the seal/reveal lifecycle. The keeper
// fixture bypasses the ante chain, so explicitly reserve its recorded amount.
func TestDelegatedOfferBudget(t *testing.T) {
	service := func(units int64) types.IntentLeg {
		return types.IntentLeg{Asset: &types.IntentLeg_Svc{Svc: &types.ServiceVoucher{Schema: "compute", Units: math.NewInt(units)}}}
	}
	grant := types.IntentLeg{Asset: &types.IntentLeg_Data{Data: &types.DataGrant{ContentHash: []byte("dataset")}}}
	price := sdk.NewInt64Coin(usdcDenom, 100)
	coin := types.IntentLeg{Asset: &types.IntentLeg_Coin{Coin: &price}}
	units := sdk.NewInt64Coin("svc/compute", 3)
	one := sdk.NewInt64Coin("data/grant", 1)
	for _, tc := range []struct {
		name     string
		give     []types.IntentLeg
		declared sdk.Coins
		valid    bool
	}{
		{"service without allowance", []types.IntentLeg{service(3)}, nil, false},
		{"more service units than reserved", []types.IntentLeg{service(4)}, sdk.NewCoins(units), false},
		{"grant without allowance", []types.IntentLeg{grant}, nil, false},
		{"multiple grants", []types.IntentLeg{grant, grant}, sdk.NewCoins(one), false},
		{"malformed units", []types.IntentLeg{service(-1)}, sdk.NewCoins(units), false},
		{"repeated coin legs", []types.IntentLeg{coin, coin}, sdk.NewCoins(price), false},
		{"mixed exact", []types.IntentLeg{coin, service(3), grant}, sdk.NewCoins(price, units, one), true},
		{"conservative settlement", []types.IntentLeg{service(1)}, sdk.NewCoins(units), true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			f := setupKeeper(t)
			owner, agent := randAddr(), randAddr()
			sigil := f.registerSigil(t, owner)
			bond := minBond()
			budget := sdk.NewCoins(price, one, units, bond)
			_, err := f.mandate.IssueMandate(f.ctx, owner, mandatetypes.MandateTerms{
				SigilId: sigil, GranteeAddr: agent.String(), AllowedMsgTypes: []string{sdk.MsgTypeURL(&types.MsgSubmitIntent{})},
				SpendCeilingPerTx: budget, SpendCeilingWindow: budget, WindowBlocks: 100, ExpiryHeight: 1000,
			})
			require.NoError(t, err)
			f.beginBlock(t, 1)
			f.bank.fund(agent.String(), sdk.NewCoins(bond))
			payload := types.IntentPayload{Give: tc.give}
			raw, err := payload.Marshal()
			require.NoError(t, err)
			id, err := f.k.SubmitIntent(f.ctx, submitMsg(agent, sigil, raw, envelopeBytes(t, 100, "", tc.declared...), bond))
			require.NoError(t, err)
			m, ok, err := f.mandate.ActiveMandateByGrantee(f.ctx, 0, agent)
			require.NoError(t, err)
			require.True(t, ok)
			require.NoError(t, f.mandate.ChargeWindow(f.ctx, m, f.mustRecord(t, id).ChargedSpend, nil))
			f.ctx = f.ctx.WithBlockHeight(3)
			f.endBlock(t)
			f.beginBlock(t, 4)
			if !tc.valid {
				require.Equal(t, types.INTENT_STATE_INVALID, f.mustRecord(t, id).State)
				return
			}
			require.Equal(t, types.INTENT_STATE_OPEN, f.mustRecord(t, id).State)
			require.NoError(t, f.k.ConcludeIntent(f.ctx, id))
			m, ok, err = f.mandate.ActiveMandateByGrantee(f.ctx, 0, agent)
			require.NoError(t, err)
			require.True(t, ok)
			require.True(t, m.OutstandingCommitment.IsZero())
			require.Equal(t, tc.declared, m.WindowSpent)
			require.Equal(t, bond.Amount, f.bank.balanceOf(agent.String()).AmountOf(bondDenom))
			require.ErrorIs(t, f.mandate.ChargeWindow(f.ctx, m, tc.declared, nil), mandatetypes.ErrMandateExceeded)
			require.ErrorIs(t, f.k.ConcludeIntent(f.ctx, id), types.ErrIntentNotOpen)
			require.NoError(t, f.mandate.ChargeWindow(f.ctx.WithBlockHeight(200), m, tc.declared, nil))
		})
	}
}
