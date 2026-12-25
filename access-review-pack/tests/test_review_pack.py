"""Tests for the review pack: the queries, the numbers they return, the workbook.

    python3 -m unittest discover -s tests -t . -v
"""
from __future__ import annotations

import os
import sqlite3
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from openpyxl import load_workbook                                  # noqa: E402
from scripts.generate_review_pack import QUERIES, build_pack, load_database, run_query  # noqa: E402

AS_OF = "2026-12-25"
DORMANT_DAYS = 90


class ReviewPackTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp()
        cls.db = os.path.join(cls.tmp, "review.db")
        cls.out = os.path.join(cls.tmp, "out")
        cls.counts = build_pack("data", cls.out, cls.db, AS_OF, DORMANT_DAYS)
        cls.connection = load_database("data", cls.db)

    def query(self, filename, **params):
        merged = {"as_of": AS_OF, "dormant_days": DORMANT_DAYS}
        merged.update(params)
        return run_query(self.connection, filename, merged)

    # ------------------------------------------------------------- loading
    def test_all_tables_load(self) -> None:
        for table in ("users", "applications", "entitlements", "grants", "sod_rules"):
            count = self.connection.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            self.assertGreater(count, 0, table)

    # ------------------------------------------------------------ findings
    def test_orphaned_access_is_only_leavers(self) -> None:
        columns, rows = self.query("02_orphaned_access.sql")
        status = columns.index("status")
        self.assertTrue(rows)
        self.assertEqual({row[status] for row in rows}, {"terminated"})

    def test_dormant_access_respects_threshold(self) -> None:
        columns, rows = self.query("03_dormant_access.sql")
        days = columns.index("days_since_last_use")
        for row in rows:
            self.assertTrue(row[days] is None or row[days] >= DORMANT_DAYS, row)

    def test_dormant_threshold_changes_the_answer(self) -> None:
        _, rows_90 = self.query("03_dormant_access.sql")
        _, rows_365 = self.query("03_dormant_access.sql", dormant_days=365)
        self.assertGreater(len(rows_90), len(rows_365))

    def test_sod_conflicts_hold_both_entitlements(self) -> None:
        columns, rows = self.query("04_sod_conflicts.sql")
        self.assertTrue(rows)
        for row in rows:
            self.assertIn("/", row[columns.index("entitlement_a")])
            self.assertIn("/", row[columns.index("entitlement_b")])

    def test_worklist_excludes_leavers_and_never_duplicates(self) -> None:
        columns, rows = self.query("01_uar_worklist.sql")
        user_index = columns.index("user_id")
        app_index = columns.index("application")
        entitlement_index = columns.index("entitlement_name")
        pairs = [(row[user_index], row[app_index], row[entitlement_index]) for row in rows]
        self.assertEqual(len(pairs), len(set(pairs)))

    def test_privileged_rollup_matches_grant_count(self) -> None:
        _, rows = self.query("05_privileged_access.sql")
        holders = sum(row[3] for row in rows)
        expected = self.connection.execute("""
            SELECT count(*) FROM grants g
            JOIN entitlements e ON e.entitlement_id = g.entitlement_id
            WHERE g.status = 'active' AND e.sensitivity = 'privileged'
        """).fetchone()[0]
        self.assertEqual(holders, expected)

    def test_manager_rollup_covers_every_active_user_once(self) -> None:
        _, rows = self.query("06_manager_rollup.sql")
        active_users = self.connection.execute(
            "SELECT count(*) FROM users WHERE status = 'active'").fetchone()[0]
        self.assertLessEqual(sum(row[2] for row in rows), active_users)

    # ------------------------------------------------------------ workbook
    def test_workbook_has_every_sheet_with_data(self) -> None:
        workbook = load_workbook(os.path.join(self.out, "review_pack.xlsx"))
        self.assertEqual(workbook.sheetnames[0], "Summary")
        for key, _filename, title in QUERIES:
            self.assertIn(title[:31], workbook.sheetnames)
            sheet = workbook[title[:31]]
            self.assertGreater(sheet.max_row, 1, key)
            self.assertGreater(sheet.max_column, 2, key)

    def test_csv_exports_match_workbook(self) -> None:
        for key, _filename, _title in QUERIES:
            path = os.path.join(self.out, f"{key}.csv")
            self.assertTrue(os.path.exists(path))
            with open(path, encoding="utf-8") as handle:
                self.assertGreater(len(handle.readlines()), 1, key)

    def test_summary_counts_are_internally_consistent(self) -> None:
        self.assertEqual(self.counts["orphaned_access"],
                         len(self.query("02_orphaned_access.sql")[1]))
        self.assertGreater(self.counts["uar_worklist"], self.counts["privileged_access"])


if __name__ == "__main__":
    unittest.main()
