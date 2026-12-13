package types

import "fmt"

// DefaultGenesis returns the default x/escrow genesis state: no escrows.
func DefaultGenesis() *GenesisState {
	return &GenesisState{}
}

// Validate performs basic genesis state validation: escrow ids are well-formed
// 32-byte hex, unique, in a known non-UNSPECIFIED state, and coin amounts are
// valid.
func (gs GenesisState) Validate() error {
	seen := make(map[string]bool, len(gs.Escrows))
	optimistic := make(map[string]bool)
	for i := range gs.Escrows {
		esc := gs.Escrows[i]
		id, err := IDBytes(esc.Id)
		if err != nil {
			return fmt.Errorf("escrow %d: %w", i, err)
		}
		if seen[string(id)] {
			return fmt.Errorf("duplicate escrow %s", esc.Id)
		}
		seen[string(id)] = true
		if esc.Condition.GetOptimistic() != nil {
			optimistic[esc.Id] = true
		}
		if esc.State == ESCROW_STATE_UNSPECIFIED {
			return fmt.Errorf("escrow %s has unspecified state", esc.Id)
		}
		if err := esc.Amount.Validate(); err != nil {
			return fmt.Errorf("escrow %s amount: %w", esc.Id, err)
		}
	}
	for _, c := range gs.Commitments {
		if !optimistic[c.EscrowId] {
			return fmt.Errorf("unexpected or duplicate optimistic commitment for %s", c.EscrowId)
		}
		if len(c.ContentHash) == 0 {
			return fmt.Errorf("empty optimistic commitment for %s", c.EscrowId)
		}
		delete(optimistic, c.EscrowId)
	}
	// Older exports omitted all commitments. Terminal escrows cannot reveal
	// again, but restoring a live dispute without its defense would be unsafe.
	for _, esc := range gs.Escrows {
		if optimistic[esc.Id] && (esc.State == ESCROW_STATE_ACTIVE || esc.State == ESCROW_STATE_DISPUTED) {
			return fmt.Errorf("missing optimistic commitment for live escrow %s", esc.Id)
		}
	}
	return nil
}
