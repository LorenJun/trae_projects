"""重复事实与供应商记录必须隔离，不能按遍历顺序选择比分或xG。"""
import unittest

from domain.xg_data import crosscheck_fixtures


class XgFixtureConflictsTest(unittest.TestCase):
    def setUp(self):
        self.fact = {"date": "2026-09-01", "home": "H", "away": "A", "hg": 1, "ag": 0}
        self.native = {"id": "101", "isResult": True, "datetime": "2026-09-01 12:00:00",
                       "h": {"title": "H"}, "a": {"title": "A"},
                       "goals": {"h": "1", "a": "0"}, "xG": {"h": "1.1", "a": ".2"}}

    def check(self, facts, rows):
        return crosscheck_fixtures({"dates": rows}, facts, {"H": "H", "A": "A"})

    def test_conflicting_sot_duplicate_rejected_in_either_order(self):
        wrong = {**self.fact, "hg": 2}
        for facts in ([wrong, self.fact], [self.fact, wrong]):
            with self.subTest(facts=facts):
                accepted, audit = self.check(facts, [self.native])
                self.assertEqual(accepted, [])
                self.assertEqual(audit["excluded"].get("sot_identity_conflict"), 1)

    def test_distinct_supplier_ids_for_same_fixture_are_all_quarantined(self):
        other = {**self.native, "id": "102"}
        accepted, audit = self.check([self.fact], [self.native, other])
        self.assertEqual(accepted, [])
        self.assertEqual(audit["excluded"].get("source_fixture_conflict"), 2)

    def test_duplicate_supplier_id_with_changed_xg_is_all_quarantined(self):
        other = {**self.native, "xG": {"h": "2.1", "a": ".2"}}
        accepted, audit = self.check([self.fact], [self.native, other])
        self.assertEqual(accepted, [])
        self.assertEqual(audit["excluded"].get("source_id_conflict"), 2)

    def test_exact_duplicate_sot_rows_and_source_rows_deduplicate(self):
        accepted, audit = self.check([self.fact, dict(self.fact)], [self.native, dict(self.native)])
        self.assertEqual(len(accepted), 1)
        self.assertEqual(audit["excluded"].get("duplicate"), 1)


if __name__ == "__main__":
    unittest.main()
