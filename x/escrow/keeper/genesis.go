package keeper

import (
	sdk "github.com/cosmos/cosmos-sdk/types"

	"github.com/AryaSingh22/conclave/x/escrow/types"
)

// InitGenesis restores SPEC §6.5 escrows, their participant and sweep indexes,
// and the OPTIMISTIC reveal commitments. Funds are restored by bank genesis.
func (k Keeper) InitGenesis(ctx sdk.Context, gs types.GenesisState) {
	if err := gs.Validate(); err != nil {
		panic(err)
	}
	store := k.storeService.OpenKVStore(ctx)
	for i := range gs.Escrows {
		esc := gs.Escrows[i]
		idBz, err := types.IDBytes(esc.Id)
		if err != nil {
			panic(err)
		}
		if err := k.setEscrow(ctx, esc); err != nil {
			panic(err)
		}
		if err := store.Set(types.SigilIdxKey(esc.PayerSigil, idBz), []byte{}); err != nil {
			panic(err)
		}
		if err := store.Set(types.SigilIdxKey(esc.PayeeSigil, idBz), []byte{}); err != nil {
			panic(err)
		}
		nonTerminal := esc.State == types.ESCROW_STATE_ACTIVE || esc.State == types.ESCROW_STATE_DISPUTED
		if _, swept, _ := conditionWindow(esc); swept && nonTerminal && esc.TimeoutHeight != 0 {
			if err := store.Set(types.SweepIdxKey(esc.TimeoutHeight, idBz), []byte{}); err != nil {
				panic(err)
			}
		}
	}
	for _, c := range gs.Commitments {
		id, err := types.IDBytes(c.EscrowId)
		if err != nil {
			panic(err)
		}
		if err := k.setCommit(ctx, id, c.ContentHash); err != nil {
			panic(err)
		}
	}
}

// ExportGenesis exports SPEC §6.5 records in deterministic escrow key order.
func (k Keeper) ExportGenesis(ctx sdk.Context) *types.GenesisState {
	gs := &types.GenesisState{}
	store := k.storeService.OpenKVStore(ctx)
	if err := k.IterateEscrows(ctx, func(esc types.Escrow) bool {
		gs.Escrows = append(gs.Escrows, esc)
		if classOf(esc) == classOptimistic {
			id, err := types.IDBytes(esc.Id)
			if err != nil {
				panic(err)
			}
			hash, err := store.Get(types.CommitKey(id))
			if err != nil {
				panic(err)
			}
			if hash != nil {
				gs.Commitments = append(gs.Commitments, types.OptimisticCommitment{EscrowId: esc.Id, ContentHash: hash})
			}
		}
		return false
	}); err != nil {
		panic(err)
	}
	if err := gs.Validate(); err != nil {
		panic(err)
	}
	return gs
}
