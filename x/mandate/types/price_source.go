package types

import (
	sdk "github.com/cosmos/cosmos-sdk/types"

	veiltypes "github.com/AryaSingh22/conclave/x/veil/types"
)

// PriceSource gives an integer quantity in the asset's own budget unit.
// D-105 keeps market prices out of delegated authority. Missing units cannot
// be covered by an unrelated coin allowance, even on a cold market.
type PriceSource interface {
	GiveLegValue(ctx sdk.Context, leg *veiltypes.IntentLeg) sdk.Coins
}

// FaceValuePriceSource counts coins, service units and individual grants.
// The grant counter deliberately omits the private data hash.
type FaceValuePriceSource struct{}

var _ PriceSource = FaceValuePriceSource{}

// GiveLegValue returns nil for a malformed or unsupported leg. Delegated
// reveal treats that as a failed valuation, never a zero-cost permission.
func (FaceValuePriceSource) GiveLegValue(_ sdk.Context, leg *veiltypes.IntentLeg) sdk.Coins {
	if leg == nil {
		return nil
	}
	if coin := leg.GetCoin(); coin != nil && !coin.IsNil() && coin.IsValid() && coin.IsPositive() {
		return sdk.NewCoins(*coin)
	}
	if svc := leg.GetSvc(); svc != nil && svc.Schema != "" && !svc.Units.IsNil() && svc.Units.IsPositive() {
		denom := "svc/" + svc.Schema
		if sdk.ValidateDenom(denom) == nil {
			return sdk.NewCoins(sdk.NewCoin(denom, svc.Units))
		}
	}
	if leg.GetData() != nil {
		return sdk.NewCoins(sdk.NewInt64Coin("data/grant", 1))
	}
	return nil
}
