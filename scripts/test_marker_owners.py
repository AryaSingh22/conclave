import unittest

from marker_owners import marker_owners, task_status


class OwnershipTest(unittest.TestCase):
    def test_history_and_wrapping(self):
        lines = """// CONCLAVE-TODO(phase-3): Owned
// by **task 3.3b**. RE-POINTED from "task 3.3" at task 3.3a.
// CONCLAVE-TODO(phase-2): RE-POINTED by D-089 from task 2.6 to **task 2.12**
// CONCLAVE-TODO(phase-2): owned by **task 2.15(a)**.""".splitlines()
        self.assertEqual(list(marker_owners(lines)), [(1, ["3.3b"]), (3, ["2.12"]), (4, ["2.15"])])

    def test_history_cannot_supply_an_owner(self):
        lines = """// CONCLAVE-TODO(phase-3): fixed at task 3.3a.
// CONCLAVE-TODO(phase-3): see task 3.11
func other() {}
// Owned by task 3.4""".splitlines()
        self.assertEqual(list(marker_owners(lines)), [(1, []), (2, [])])

    def test_ledger_overrides_plan_and_matches_exactly(self):
        ledger = "- [x] 2.5 task\n- [x] **3.3a task**\n- [ ] **2.15 task**\n- [ ] **3.3b task**"
        state = task_status(ledger, "### 3.3 — Platform\n### 3.11 — Chambers")
        self.assertEqual(state["2.5"], "closed")
        self.assertEqual(state["3.3"], "split")
        self.assertEqual(state["3.3a"], "closed")
        self.assertEqual(state["3.3b"], "open")
        self.assertEqual(state["2.15"], "open")
        self.assertEqual(state["3.11"], "open")
        self.assertNotIn("3.1", state)


if __name__ == "__main__":
    unittest.main()
