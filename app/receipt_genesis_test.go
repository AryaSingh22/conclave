package app_test

import (
	"testing"

	dbm "github.com/cosmos/cosmos-db"
	"github.com/stretchr/testify/require"

	"cosmossdk.io/log"
	abci "github.com/cometbft/cometbft/abci/types"
	"github.com/cosmos/cosmos-sdk/baseapp"
	"github.com/cosmos/cosmos-sdk/testutil/sims"

	"github.com/AryaSingh22/conclave/app"
	escrowtypes "github.com/AryaSingh22/conclave/x/escrow/types"
	receipttypes "github.com/AryaSingh22/conclave/x/receipt/types"
	sessionkeeper "github.com/AryaSingh22/conclave/x/session/keeper"
	sessiontypes "github.com/AryaSingh22/conclave/x/session/types"
)

// Import into a fresh database so no old index or commitment can mask a loss.
func restartSettlement(t *testing.T, f *t29Fixture) {
	t.Helper()
	state, err := f.app.ExportAppStateAndValidators(false, nil, nil)
	require.NoError(t, err)
	next := app.NewConclaveApp(log.NewNopLogger(), dbm.NewMemDB(), nil, true,
		sims.EmptyAppOptions{}, baseapp.SetChainID(solverConfChainID))
	_, err = next.InitChain(&abci.RequestInitChain{
		ChainId: solverConfChainID, AppStateBytes: state.AppState,
		InitialHeight: state.Height, ConsensusParams: &state.ConsensusParams,
	})
	require.NoError(t, err)
	_, err = next.FinalizeBlock(&abci.RequestFinalizeBlock{Height: state.Height})
	require.NoError(t, err)
	_, err = next.Commit()
	require.NoError(t, err)
	f.app = next
}

func TestReceiptGenesisDisputeRoundTrip(t *testing.T) {
	f := t29Settle(t, t29Optimistic(t29ReleaseWin))
	res := f.deliver(f.buyerPriv, &escrowtypes.MsgRaiseDispute{
		Signer: f.buyer.String(), EscrowId: f.escrowID, EvidenceHash: []byte("mismatch"),
	})
	require.Zero(t, res.Code, res.Log)
	before := []receipttypes.Receipt{f.receipt(t, f.sellerSigil), f.receipt(t, f.buyerSigil)}
	restartSettlement(t, f)
	for _, r := range before {
		require.Equal(t, receipttypes.CONDITION_OUTCOME_DISPUTED, r.ConditionOutcome)
		require.Equal(t, r, f.receipt(t, r.SigilId))
	}
	res = f.deliver(f.sellerPriv, &escrowtypes.MsgReleaseEscrow{
		Signer: f.seller.String(), EscrowId: f.escrowID, Preimage: []byte("wrong"),
	})
	require.NotZero(t, res.Code)
	res = f.deliver(f.sellerPriv, &escrowtypes.MsgReleaseEscrow{
		Signer: f.seller.String(), EscrowId: f.escrowID, Preimage: []byte(solverConfDataset),
	})
	require.Zero(t, res.Code, res.Log)
	for _, r := range before {
		r.ConditionOutcome = receipttypes.CONDITION_OUTCOME_RELEASED
		require.Equal(t, r, f.receipt(t, r.SigilId))
		proof, root := f.proofAndRoot(t, r.Id)
		require.Equal(t, r, proof.Receipt)
		require.NoError(t, t29Verify(proof, root, f.storeKey(t, r.Id)))
	}
}

func TestReceiptGenesisUnconditional(t *testing.T) {
	f := t29Settle(t, nil)
	before := f.app.SessionKeeper.ExportGenesis(f.app.NewContext(true)).Receipts
	require.Len(t, before, 2)
	require.Empty(t, before[0].EscrowId)
	restartSettlement(t, f)
	require.Equal(t, before, f.app.SessionKeeper.ExportGenesis(f.app.NewContext(true)).Receipts)
}

func TestReceiptGenesisRejectsBrokenArchive(t *testing.T) {
	f := t29Settle(t, t29Optimistic(t29ReleaseWin))
	ctx := f.app.NewContext(true)
	entries := f.app.SessionKeeper.ExportGenesis(ctx).Receipts
	require.Len(t, entries, 2)
	require.NoError(t, sessionkeeper.ValidateGenesisReceipts(entries))
	require.ErrorContains(t, sessionkeeper.ValidateGenesisReceipts([]sessiontypes.GenesisReceipt{entries[0], entries[0]}), "duplicate")
	entries[0].EscrowId = ""
	require.Error(t, sessionkeeper.ValidateGenesisReceipts(entries))
	entries[0].Receipt = []byte{0xff}
	require.Error(t, sessionkeeper.ValidateGenesisReceipts(entries))

	esc := f.app.EscrowKeeper.ExportGenesis(ctx)
	require.Len(t, esc.Commitments, 1)
	esc.Commitments = append(esc.Commitments, esc.Commitments[0])
	require.ErrorContains(t, esc.Validate(), "duplicate")
	esc.Commitments = nil
	require.ErrorContains(t, esc.Validate(), "missing optimistic commitment")
}
