package keeper

import (
	"bytes"
	"crypto/sha256"
	"fmt"

	sdk "github.com/cosmos/cosmos-sdk/types"

	escrowtypes "github.com/AryaSingh22/conclave/x/escrow/types"
	receipttypes "github.com/AryaSingh22/conclave/x/receipt/types"
	"github.com/AryaSingh22/conclave/x/session/types"
)

// Walk the by-ID copy exactly once. The escrow ID cannot be derived from
// receipt fields, so invert the 0x0C index before walking 0x08 in key order.
func (k Keeper) exportReceipts(ctx sdk.Context) ([]types.GenesisReceipt, error) {
	store := k.storeService.OpenKVStore(ctx)
	scan := func(prefix []byte, visit func([]byte, []byte) error) error {
		it, err := store.Iterator(prefix, types.PrefixEnd(prefix))
		if err != nil {
			return err
		}
		defer it.Close()
		for ; it.Valid(); it.Next() {
			if err := visit(it.Key()[len(prefix):], it.Value()); err != nil {
				return err
			}
		}
		return nil
	}
	links := make(map[string]string)
	err := scan(types.EscrowReceiptIdxPrefix, func(key, _ []byte) error {
		if len(key) != 2*types.IDLength {
			return fmt.Errorf("malformed escrow receipt key %x", key)
		}
		rid := string(key[types.IDLength:])
		if _, exists := links[rid]; exists {
			return fmt.Errorf("multiple escrows for receipt %x", rid)
		}
		links[rid] = types.IDHex(key[:types.IDLength])
		return nil
	})
	if err != nil {
		return nil, err
	}

	var out []types.GenesisReceipt
	err = scan(types.ReceiptByIDPrefix, func(key, value []byte) error {
		entry := types.GenesisReceipt{Receipt: bytes.Clone(value), EscrowId: links[string(key)]}
		rec, err := decodeGenesisReceipt(entry)
		if err != nil {
			return err
		}
		if types.IDHex(key) != rec.Id {
			return fmt.Errorf("incorrect store key for receipt %s", rec.Id)
		}
		out = append(out, entry)
		delete(links, string(key))
		return nil
	})
	if err != nil {
		return nil, err
	}
	if len(links) != 0 {
		return nil, fmt.Errorf("%d orphaned escrow receipt links", len(links))
	}
	return out, nil
}

func decodeGenesisReceipt(entry types.GenesisReceipt) (receipttypes.Receipt, error) {
	var r receipttypes.Receipt
	if err := r.Unmarshal(entry.Receipt); err != nil {
		return r, fmt.Errorf("decode receipt: %w", err)
	}
	if _, err := types.IDBytes(r.SigilId); err != nil {
		return r, err
	}
	if _, err := types.IDBytes(r.IntentId); err != nil {
		return r, err
	}
	if r.ChamberId != phase0Chamber || len(r.TermsHash) != sha256.Size ||
		r.Id != deriveID(domainReceipt, r.ChamberId, append(u64be(r.SessionId), r.IntentId...)) {
		return r, fmt.Errorf("invalid genesis receipt %q", r.Id)
	}
	switch r.ConditionOutcome {
	case receipttypes.CONDITION_OUTCOME_NONE:
		if entry.EscrowId != "" {
			return r, fmt.Errorf("unconditioned receipt %s has escrow", r.Id)
		}
	case receipttypes.CONDITION_OUTCOME_PENDING, receipttypes.CONDITION_OUTCOME_DISPUTED,
		receipttypes.CONDITION_OUTCOME_RELEASED, receipttypes.CONDITION_OUTCOME_REFUNDED:
		if _, err := types.IDBytes(entry.EscrowId); err != nil {
			return r, fmt.Errorf("receipt %s escrow: %w", r.Id, err)
		}
	default:
		return r, fmt.Errorf("invalid outcome for receipt %s", r.Id)
	}
	return r, nil
}

// ValidateGenesisReceipts checks the §6.6 archive before initialization. The
// session types package cannot import receipt types (PricePoint dependency).
func ValidateGenesisReceipts(entries []types.GenesisReceipt) error {
	seen := make(map[string]bool, len(entries))
	for i, entry := range entries {
		r, err := decodeGenesisReceipt(entry)
		if err != nil {
			return fmt.Errorf("receipt %d: %w", i, err)
		}
		if seen[r.Id] {
			return fmt.Errorf("duplicate receipt %s", r.Id)
		}
		seen[r.Id] = true
	}
	return nil
}

func (k Keeper) restoreReceipts(ctx sdk.Context, entries []types.GenesisReceipt) error {
	store := k.storeService.OpenKVStore(ctx)
	for _, entry := range entries {
		r, err := decodeGenesisReceipt(entry)
		if err != nil {
			return err
		}
		rid, err := types.IDBytes(r.Id)
		if err != nil {
			return err
		}
		sigil, err := types.IDBytes(r.SigilId)
		if err != nil {
			return err
		}
		exists, err := store.Has(types.ReceiptByIDKey(rid))
		if err != nil {
			return err
		}
		if exists {
			return fmt.Errorf("duplicate receipt %s", r.Id)
		}
		if entry.EscrowId != "" {
			esc, err := k.escrowKeeper.GetEscrow(ctx, r.ChamberId, entry.EscrowId)
			if err != nil {
				return err
			}
			want := receipttypes.CONDITION_OUTCOME_PENDING
			if esc.State != escrowtypes.ESCROW_STATE_ACTIVE {
				want, err = outcomeForEscrowState(esc.State)
				if err != nil {
					return err
				}
			}
			if esc.Condition.Condition == nil || esc.SessionId != r.SessionId || want != r.ConditionOutcome ||
				(esc.PayerSigil != r.SigilId && esc.PayeeSigil != r.SigilId) {
				return fmt.Errorf("receipt %s inconsistent with escrow %s", r.Id, esc.Id)
			}
			eid, err := types.IDBytes(entry.EscrowId)
			if err != nil {
				return err
			}
			if err := store.Set(types.EscrowReceiptIdxKey(eid, rid), []byte{}); err != nil {
				return err
			}
		}
		if err := store.Set(types.ReceiptKey(r.ChamberId, sigil, r.Height, rid), entry.Receipt); err != nil {
			return err
		}
		if err := store.Set(types.ReceiptByIDKey(rid), entry.Receipt); err != nil {
			return err
		}
	}
	return nil
}
