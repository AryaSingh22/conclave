package app

// ibctesting.go — the ibc-go v10 ibctesting.TestingApp surface (task 2.5).
// Pure getters over already-exported state: no behavior, no wiring. They let
// the ibctesting coordinator drive two in-process Conclave chains through a
// REAL ICS-20 transfer channel (the 2.5 IBC-USDC e2e), replacing nothing in
// production paths.

import (
	"github.com/cosmos/cosmos-sdk/baseapp"
	"github.com/cosmos/cosmos-sdk/client"

	ibckeeper "github.com/cosmos/ibc-go/v10/modules/core/keeper"
)

// GetBaseApp implements ibctesting.TestingApp.
func (app *ConclaveApp) GetBaseApp() *baseapp.BaseApp { return app.App.BaseApp }

// GetIBCKeeper implements ibctesting.TestingApp.
func (app *ConclaveApp) GetIBCKeeper() *ibckeeper.Keeper { return app.IBCKeeper }

// GetTxConfig implements ibctesting.TestingApp.
func (app *ConclaveApp) GetTxConfig() client.TxConfig { return app.txConfig }
