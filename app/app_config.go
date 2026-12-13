package app

import (
	runtimev1alpha1 "cosmossdk.io/api/cosmos/app/runtime/v1alpha1"
	appv1alpha1 "cosmossdk.io/api/cosmos/app/v1alpha1"
	authmodulev1 "cosmossdk.io/api/cosmos/auth/module/v1"
	authzmodulev1 "cosmossdk.io/api/cosmos/authz/module/v1"
	bankmodulev1 "cosmossdk.io/api/cosmos/bank/module/v1"
	consensusmodulev1 "cosmossdk.io/api/cosmos/consensus/module/v1"
	crisismodulev1 "cosmossdk.io/api/cosmos/crisis/module/v1"
	distrmodulev1 "cosmossdk.io/api/cosmos/distribution/module/v1"
	evidencemodulev1 "cosmossdk.io/api/cosmos/evidence/module/v1"
	feegrantmodulev1 "cosmossdk.io/api/cosmos/feegrant/module/v1"
	genutilmodulev1 "cosmossdk.io/api/cosmos/genutil/module/v1"
	govmodulev1 "cosmossdk.io/api/cosmos/gov/module/v1"
	mintmodulev1 "cosmossdk.io/api/cosmos/mint/module/v1"
	paramsmodulev1 "cosmossdk.io/api/cosmos/params/module/v1"
	slashingmodulev1 "cosmossdk.io/api/cosmos/slashing/module/v1"
	stakingmodulev1 "cosmossdk.io/api/cosmos/staking/module/v1"
	txconfigv1 "cosmossdk.io/api/cosmos/tx/config/v1"
	upgrademodulev1 "cosmossdk.io/api/cosmos/upgrade/module/v1"
	vestingmodulev1 "cosmossdk.io/api/cosmos/vesting/module/v1"
	"cosmossdk.io/core/appconfig"
	"cosmossdk.io/depinject"
	_ "cosmossdk.io/x/evidence" // import for side-effects
	evidencetypes "cosmossdk.io/x/evidence/types"
	"cosmossdk.io/x/feegrant"
	_ "cosmossdk.io/x/feegrant/module" // import for side-effects
	_ "cosmossdk.io/x/upgrade"         // import for side-effects
	upgradetypes "cosmossdk.io/x/upgrade/types"

	"github.com/cosmos/cosmos-sdk/runtime"
	"github.com/cosmos/cosmos-sdk/types/module"
	_ "github.com/cosmos/cosmos-sdk/x/auth/tx/config" // import for side-effects
	authtypes "github.com/cosmos/cosmos-sdk/x/auth/types"
	_ "github.com/cosmos/cosmos-sdk/x/auth/vesting" // import for side-effects
	vestingtypes "github.com/cosmos/cosmos-sdk/x/auth/vesting/types"
	"github.com/cosmos/cosmos-sdk/x/authz"
	_ "github.com/cosmos/cosmos-sdk/x/authz/module" // import for side-effects
	_ "github.com/cosmos/cosmos-sdk/x/bank"         // import for side-effects
	banktypes "github.com/cosmos/cosmos-sdk/x/bank/types"
	_ "github.com/cosmos/cosmos-sdk/x/consensus" // import for side-effects
	consensustypes "github.com/cosmos/cosmos-sdk/x/consensus/types"
	_ "github.com/cosmos/cosmos-sdk/x/crisis" // import for side-effects
	crisistypes "github.com/cosmos/cosmos-sdk/x/crisis/types"
	_ "github.com/cosmos/cosmos-sdk/x/distribution" // import for side-effects
	distrtypes "github.com/cosmos/cosmos-sdk/x/distribution/types"
	"github.com/cosmos/cosmos-sdk/x/genutil"
	genutiltypes "github.com/cosmos/cosmos-sdk/x/genutil/types"
	"github.com/cosmos/cosmos-sdk/x/gov"
	govclient "github.com/cosmos/cosmos-sdk/x/gov/client"
	govtypes "github.com/cosmos/cosmos-sdk/x/gov/types"
	_ "github.com/cosmos/cosmos-sdk/x/mint" // import for side-effects
	minttypes "github.com/cosmos/cosmos-sdk/x/mint/types"
	_ "github.com/cosmos/cosmos-sdk/x/params" // import for side-effects
	paramsclient "github.com/cosmos/cosmos-sdk/x/params/client"
	paramstypes "github.com/cosmos/cosmos-sdk/x/params/types"
	_ "github.com/cosmos/cosmos-sdk/x/slashing" // import for side-effects
	slashingtypes "github.com/cosmos/cosmos-sdk/x/slashing/types"
	_ "github.com/cosmos/cosmos-sdk/x/staking" // import for side-effects
	stakingtypes "github.com/cosmos/cosmos-sdk/x/staking/types"

	ibctransfertypes "github.com/cosmos/ibc-go/v10/modules/apps/transfer/types"
	ibcexported "github.com/cosmos/ibc-go/v10/modules/core/exported"

	wasmtypes "github.com/CosmWasm/wasmd/x/wasm/types"

	unorderedtypes "github.com/AryaSingh22/conclave/app/unordered/types"
	epochtypes "github.com/AryaSingh22/conclave/x/epoch/types"
	escrowtypes "github.com/AryaSingh22/conclave/x/escrow/types"
	mandatetypes "github.com/AryaSingh22/conclave/x/mandate/types"
	receipttypes "github.com/AryaSingh22/conclave/x/receipt/types"
	sessiontypes "github.com/AryaSingh22/conclave/x/session/types"
	sigiltypes "github.com/AryaSingh22/conclave/x/sigil/types"
	veiltypes "github.com/AryaSingh22/conclave/x/veil/types"
)

// Conclave chain identity (SPEC §0 Naming Canon).
const (
	// AppName is the ABCI application name.
	AppName = "conclave"

	// Bech32Prefix is the human-readable part of all Conclave addresses
	// (accounts conc1..., validators concvaloper1...) per SPEC §0.
	Bech32Prefix          = "conc"
	Bech32PrefixValidator = Bech32Prefix + "valoper"
	Bech32PrefixConsensus = Bech32Prefix + "valcons"

	// BaseDenom is the native staking/gas token base denom: 10^6 uclv = 1 CLV (SPEC §0).
	BaseDenom    = "uclv"
	DisplayDenom = "clv"

	// MockUSDCDenom is the dev-only stable settlement asset minted at genesis (SPEC §3).
	MockUSDCDenom = "uusdc"
)

var (
	// module account permissions
	moduleAccPerms = []*authmodulev1.ModuleAccountPermission{
		{Account: authtypes.FeeCollectorName},
		{Account: distrtypes.ModuleName},
		{Account: minttypes.ModuleName, Permissions: []string{authtypes.Minter}},
		{Account: stakingtypes.BondedPoolName, Permissions: []string{authtypes.Burner, stakingtypes.ModuleName}},
		{Account: stakingtypes.NotBondedPoolName, Permissions: []string{authtypes.Burner, stakingtypes.ModuleName}},
		{Account: govtypes.ModuleName, Permissions: []string{authtypes.Burner}},
		{Account: ibctransfertypes.ModuleName, Permissions: []string{authtypes.Minter, authtypes.Burner}},
		// the mandate module account is the SPEC §6.2 fee-conversion pool:
		// a genesis-funded CLV float that accumulates converted fee denoms;
		// it never mints or burns
		{Account: mandatetypes.ModuleName},
		// the veil module account escrows intent anti-spam bonds (SPEC §6.3);
		// it never mints or burns — bonds flow back out as refunds or to the
		// community pool as INVALID slashes
		{Account: veiltypes.ModuleName},
		// the session module account is the SPEC §6.4 settlement escrow account
		// (coin legs route through it and it nets zero per Conclude), the
		// solver-bond custodian, and the protocol fee pool. It holds the Minter
		// permission to mint svc/{schema} service-voucher tokens at settlement.
		{Account: sessiontypes.ModuleName, Permissions: []string{authtypes.Minter}},
		// the escrow module account custodies conditioned-delivery escrows: the
		// buyer's escrowed payment and the OPTIMISTIC seller bond (SPEC §6.5,
		// D-073). It never mints or burns — funds flow out as release/refund.
		{Account: escrowtypes.ModuleName},
		// the wasm module account is wasmd's standard burn sink for
		// contract-burned funds (task 2.2); it holds no protocol custody
		{Account: wasmtypes.ModuleName, Permissions: []string{authtypes.Burner}},
	}

	// blocked account addresses (module accounts that must not receive user funds)
	blockAccAddrs = []string{
		authtypes.FeeCollectorName,
		distrtypes.ModuleName,
		minttypes.ModuleName,
		stakingtypes.BondedPoolName,
		stakingtypes.NotBondedPoolName,
		ibctransfertypes.ModuleName,
		mandatetypes.ModuleName,
		veiltypes.ModuleName,
		sessiontypes.ModuleName,
		escrowtypes.ModuleName,
		wasmtypes.ModuleName,
		// the gov module account is allowed to receive funds (deposits)
	}

	// AppConfig is the depinject application configuration (SPEC §3: depinject +
	// module wiring per Cosmos SDK v0.53 conventions).
	//
	// The IBC modules (ibc, transfer, light clients) do not support
	// depinject in ibc-go v10; they are wired manually in app.go via
	// RegisterStores/RegisterModules. Their module names still appear in the
	// ordering lists below — runtime.App.Load applies these orderings after
	// manual registration.
	AppConfig = depinject.Configs(appconfig.Compose(&appv1alpha1.Config{
		Modules: []*appv1alpha1.ModuleConfig{
			{
				Name: runtime.ModuleName,
				Config: appconfig.WrapAny(&runtimev1alpha1.Module{
					AppName: AppName,
					// NOTE: upgrade module is required to be prioritized
					PreBlockers: []string{
						upgradetypes.ModuleName,
						// x/auth gained a PreBlocker in SDK v0.53 (task 3.3b,
						// cause 1): x/auth/module.go asserts
						// appmodule.HasPreBlocker, and SetOrderPreBlockers
						// panics on any implementing module missing from this
						// list. It sweeps EXPIRED UNORDERED NONCES and is inert
						// here — the sweep is gated on
						// AccountKeeper.UnorderedTransactionsEnabled(), which
						// this app leaves false (authmodulev1.Module below sets
						// no enable_unordered_transactions), because Conclave
						// carries its own D-026 unordered encoding. It stops
						// being inert the moment native ADR-070 is adopted.
						authtypes.ModuleName,
					},
					// During begin block slashing happens after distr.BeginBlocker so that
					// there is nothing left over in the validator fee pool, so as to keep the
					// CanWithdrawInvariant invariant.
					// NOTE: staking module is required if HistoricalEntries param > 0
					BeginBlockers: []string{
						minttypes.ModuleName,
						distrtypes.ModuleName,
						slashingtypes.ModuleName,
						evidencetypes.ModuleName,
						stakingtypes.ModuleName,
						ibcexported.ModuleName,
						ibctransfertypes.ModuleName,
						authz.ModuleName,
						// the Reveal (SPEC §6.3): strictly the block after
						// the EndBlock that fixed ordering
						veiltypes.ModuleName,
					},
					EndBlockers: []string{
						crisistypes.ModuleName,
						govtypes.ModuleName,
						stakingtypes.ModuleName,
						ibcexported.ModuleName,
						ibctransfertypes.ModuleName,
						feegrant.ModuleName,
						// SPEC §6.4 EndBlock steps 1–5 (advance/scoring/conclude/
						// fallback/rollover) run BEFORE x/veil's expiry sweep +
						// boundary seal (steps 6–7) — the D-038 ordering pin.
						sessiontypes.ModuleName,
						// SPEC §6.5 escrow timeout sweep (HASHLOCK refund /
						// OPTIMISTIC auto-release / dispute resolution). Ordered
						// AFTER x/session (D-073) so escrows that CONCLUDE creates
						// this block are never swept before they exist; the same-
						// block creation always sets timeout_height > current.
						escrowtypes.ModuleName,
						// SPEC §6.3 veil lifecycle sweeps: expiry, then the
						// session-boundary seal that fixes intent ordering
						veiltypes.ModuleName,
						// PHASE1_DESIGN §2(b) DKG epoch lifecycle (D-068): boundary
						// detection, DKG finalize, drain-before-rotate. Ordered
						// AFTER staking (load-bearing: the committee snapshot reads
						// the validator set staking has finalized for the block) and
						// after veil (so RetireDrained observes the post-seal
						// in-flight set).
						epochtypes.ModuleName,
						// SPEC §6.7 unordered dedup-cache sweep (app-level
						// shim, manually registered)
						unorderedtypes.ModuleName,
					},
					OverrideStoreKeys: []*runtimev1alpha1.StoreKeyConfig{
						{
							ModuleName: authtypes.ModuleName,
							KvStoreKey: "acc",
						},
					},
					// NOTE: The genutils module must occur after staking so that pools are
					// properly initialized with tokens from genesis accounts.
					// NOTE: The genutils module must also occur after auth so that it can access the params from auth.
					InitGenesis: []string{
						authtypes.ModuleName,
						banktypes.ModuleName,
						distrtypes.ModuleName,
						stakingtypes.ModuleName,
						slashingtypes.ModuleName,
						govtypes.ModuleName,
						minttypes.ModuleName,
						crisistypes.ModuleName,
						ibcexported.ModuleName,
						ibctransfertypes.ModuleName,
						genutiltypes.ModuleName,
						evidencetypes.ModuleName,
						authz.ModuleName,
						feegrant.ModuleName,
						paramstypes.ModuleName,
						upgradetypes.ModuleName,
						vestingtypes.ModuleName,
						// Conclave modules (manually registered, SPEC §10 order)
						sigiltypes.ModuleName,
						mandatetypes.ModuleName,
						veiltypes.ModuleName,
						// Restore escrows first so session genesis can verify each
						// conditioned receipt against its escrow (SPEC §6.6).
						escrowtypes.ModuleName,
						sessiontypes.ModuleName,
						// PHASE1_DESIGN §2(b) DKG epoch lifecycle (D-068): InitGenesis
						// sets params + id counters; no ACTIVE epoch ships (the live
						// Reveal stays StubScheme until Task 1.6).
						epochtypes.ModuleName,
						// x/receipt is a store-less query/proof surface (D-052);
						// its InitGenesis is a no-op but the module manager
						// requires every registered module in the order list.
						receipttypes.ModuleName,
						// CosmWasm LAST (wasmd convention): contract genesis may
						// reference any other module's state. Task 2.2; the
						// default genesis ships the PERMISSIONED upload posture
						// (wasm.go). x/wasm has no begin/end blocker in v0.60,
						// so it appears only here.
						wasmtypes.ModuleName,
					},
				}),
			},
			{
				Name: authtypes.ModuleName,
				Config: appconfig.WrapAny(&authmodulev1.Module{
					Bech32Prefix:             Bech32Prefix,
					ModuleAccountPermissions: moduleAccPerms,
				}),
			},
			{
				Name:   vestingtypes.ModuleName,
				Config: appconfig.WrapAny(&vestingmodulev1.Module{}),
			},
			{
				Name: banktypes.ModuleName,
				Config: appconfig.WrapAny(&bankmodulev1.Module{
					BlockedModuleAccountsOverride: blockAccAddrs,
				}),
			},
			{
				Name: stakingtypes.ModuleName,
				Config: appconfig.WrapAny(&stakingmodulev1.Module{
					Bech32PrefixValidator: Bech32PrefixValidator,
					Bech32PrefixConsensus: Bech32PrefixConsensus,
				}),
			},
			{
				Name:   slashingtypes.ModuleName,
				Config: appconfig.WrapAny(&slashingmodulev1.Module{}),
			},
			{
				Name:   paramstypes.ModuleName,
				Config: appconfig.WrapAny(&paramsmodulev1.Module{}),
			},
			{
				Name: "tx",
				Config: appconfig.WrapAny(&txconfigv1.Config{
					// the Conclave ante pipeline is set explicitly in app.go;
					// task 0.4 extends it with MandateDecorator (SPEC §6.2)
					SkipAnteHandler: true,
				}),
			},
			{
				Name:   genutiltypes.ModuleName,
				Config: appconfig.WrapAny(&genutilmodulev1.Module{}),
			},
			{
				Name:   authz.ModuleName,
				Config: appconfig.WrapAny(&authzmodulev1.Module{}),
			},
			{
				Name:   upgradetypes.ModuleName,
				Config: appconfig.WrapAny(&upgrademodulev1.Module{}),
			},
			{
				Name:   distrtypes.ModuleName,
				Config: appconfig.WrapAny(&distrmodulev1.Module{}),
			},
			{
				Name:   evidencetypes.ModuleName,
				Config: appconfig.WrapAny(&evidencemodulev1.Module{}),
			},
			{
				Name:   minttypes.ModuleName,
				Config: appconfig.WrapAny(&mintmodulev1.Module{}),
			},
			{
				Name:   feegrant.ModuleName,
				Config: appconfig.WrapAny(&feegrantmodulev1.Module{}),
			},
			{
				Name:   govtypes.ModuleName,
				Config: appconfig.WrapAny(&govmodulev1.Module{}),
			},
			{
				Name:   crisistypes.ModuleName,
				Config: appconfig.WrapAny(&crisismodulev1.Module{}),
			},
			{
				Name:   consensustypes.ModuleName,
				Config: appconfig.WrapAny(&consensusmodulev1.Module{}),
			},
		},
	}),
		depinject.Supply(
			// supply custom module basics
			map[string]module.AppModuleBasic{
				genutiltypes.ModuleName: genutil.NewAppModuleBasic(genutiltypes.DefaultMessageValidator),
				govtypes.ModuleName: gov.NewAppModuleBasic(
					[]govclient.ProposalHandler{
						paramsclient.ProposalHandler,
					},
				),
			},
		))
)
