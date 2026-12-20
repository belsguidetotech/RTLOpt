"""Pure recovery safeguards; no EDA or credentials required."""

import unittest

from scripts.benchmark.recovery import (
    IDENTITY,
    NATIVE,
    PROPOSALS,
    patch_exact,
    plan_row,
    select_rows,
)


class RecoveryTests(unittest.TestCase):
    def rows(self):
        return [
            {
                "id": name,
                "design": name,
                "level": "L2",
                "native_stages": {},
                "admission": "READY_IDENTITY_ATTEMPT" if name in IDENTITY else "NATIVE_FAILED",
            }
            for name in (*IDENTITY, *NATIVE)
        ]

    def test_exact_cohort_and_no_admission(self):
        rows = select_rows(self.rows())
        self.assertEqual(len(rows), 12)
        self.assertEqual(len(select_rows(self.rows(), "identity")), 5)
        self.assertEqual(len(select_rows(self.rows(), "native")), 7)
        self.assertTrue(all(not plan_row(row)["admission"] for row in rows))

    def test_reject_wrong_group_duplicates_and_registry_change(self):
        with self.assertRaises(ValueError):
            select_rows(self.rows(), "identity", ["ring_counter"])
        with self.assertRaises(ValueError):
            select_rows(self.rows(), "all", ["alu", "alu"])
        rows = self.rows()
        rows[0]["admission"] = "HELD_PHYSICAL_CONTRACT"
        with self.assertRaises(ValueError):
            select_rows(rows)

    def test_repair_requires_unique_pattern(self):
        self.assertEqual(patch_exact(b"before old after", b"old", b"new"), b"before new after")
        for source in (b"missing", b"old old"):
            with self.assertRaises(ValueError):
                patch_exact(source, b"old", b"new")

    def test_only_reviewed_probe_kinds(self):
        self.assertEqual(set(PROPOSALS), {"synchronizer", "freq_divbyeven"})
        self.assertEqual(PROPOSALS["synchronizer"]["kind"], "RTL_SPEC_REPAIR_PROPOSAL")
        self.assertEqual(PROPOSALS["freq_divbyeven"]["kind"], "ORACLE_SYNTAX_REPAIR_PROPOSAL")


if __name__ == "__main__":
    unittest.main()
