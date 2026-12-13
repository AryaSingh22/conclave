package ante

import (
	"testing"

	sdk "github.com/cosmos/cosmos-sdk/types"
	govv1 "github.com/cosmos/cosmos-sdk/x/gov/types/v1"
	stakingtypes "github.com/cosmos/cosmos-sdk/x/staking/types"
	transfertypes "github.com/cosmos/ibc-go/v10/modules/apps/transfer/types"
	clienttypes "github.com/cosmos/ibc-go/v10/modules/core/02-client/types"
	"github.com/stretchr/testify/require"

	"github.com/AryaSingh22/conclave/x/mandate/types"
)

func TestIBCWindowAndFees(t *testing.T) {
	f := setup(t)
	m := transfertypes.NewMsgTransfer("transfer", "channel-0", usdc(450)[0], f.grantee.String(), "remote", clienttypes.NewHeight(1, 1000), 0, "")
	f.issue(t, []string{sdk.MsgTypeURL(m), sendURL})
	require.ErrorIs(t, f.runMandateDecorator(t, f.buildTx(t, usdc(51), m)), types.ErrMandateExceeded)
	require.NoError(t, f.runMandateDecorator(t, f.buildTx(t, usdc(50), m)))
	require.Equal(t, usdc(500), f.windowSpent(t))
	require.ErrorIs(t, f.runMandateDecorator(t, f.buildTx(t, nil, bankSend(f.grantee, usdc(1)))), types.ErrMandateExceeded)
}

func TestVoucherAndUnsupportedMessages(t *testing.T) {
	f := setup(t)
	d := NewMandateDecorator(f.k)
	denom := "ibc/27394FB092D2ECCD56123C74F36E4C1F926001CEADA9CA97EA622B25F41E5EB2"
	token := sdk.NewInt64Coin(denom, 200)
	m := transfertypes.NewMsgTransfer("transfer", "channel-0", token, f.grantee.String(), "remote", clienttypes.NewHeight(1, 1000), 0, "")
	c, s, err := d.spendIntent(f.ctx, m)
	require.NoError(t, err)
	require.True(t, c.IsZero())
	require.Equal(t, sdk.NewCoins(token), s)
	m.Token = sdk.Coin{}
	_, _, err = d.spendIntent(f.ctx, m)
	require.ErrorIs(t, err, types.ErrMsgNotPermitted)
	// An old on-chain allowlist cannot turn an unknown message into zero spend.
	stake := &stakingtypes.MsgDelegate{}
	_, _, err = d.checkMsg(f.ctx, map[string]bool{sdk.MsgTypeURL(stake): true}, stake, 0, 8)
	require.ErrorIs(t, err, types.ErrMsgNotPermitted)
}

func TestWrapperDepositAndNestedSpend(t *testing.T) {
	f := setup(t)
	proposal, err := govv1.NewMsgSubmitProposal([]sdk.Msg{bankSend(f.grantee, usdc(201))}, usdc(300), f.grantee.String(), "", "test", "summary", false)
	require.NoError(t, err)
	f.issue(t, []string{sdk.MsgTypeURL(proposal), sendURL})
	require.ErrorIs(t, f.runMandateDecorator(t, f.buildTx(t, nil, proposal)), types.ErrMandateExceeded)
	proposal.InitialDeposit = usdc(299)
	require.NoError(t, f.runMandateDecorator(t, f.buildTx(t, nil, proposal)))
	require.Equal(t, usdc(500), f.windowSpent(t))
}

func TestReservationRequiresStandaloneOwner(t *testing.T) {
	f := setup(t)
	f.issue(t, []string{intentURL, execURL, sendURL})
	sub := f.submitIntentMsg(t)
	require.ErrorIs(t, f.runMandateDecorator(t, f.buildTx(t, nil, sub, bankSend(f.grantee, usdc(1)))), types.ErrMsgNotPermitted)
	require.ErrorIs(t, f.runMandateDecorator(t, f.buildTx(t, nil, wrapExec(t, f.grantee, sub))), types.ErrMsgNotPermitted)
	require.True(t, f.outstandingCommitment(t).IsZero())
}
