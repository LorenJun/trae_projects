from datetime import datetime, timedelta, timezone
import json
import tempfile
import unittest
from pathlib import Path

from domain.prematch_freeze import freeze_prematch, locate_fresh_snapshot

BJ = timezone(timedelta(hours=8))


class PrematchFreezeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name)
        self.kickoff = datetime(2026, 11, 8, 22, 0, tzinfo=BJ)
        self.match = {"league": "la_liga", "home_team": "A", "away_team": "B",
                      "match_date": "2026-11-08", "match_time": "22:00",
                      "match_id": "la_liga_20261108_A_B", "kickoff": self.kickoff}
        self.since = self.kickoff-timedelta(minutes=58)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, captured, sub="la_liga"):
        p = self.base/".okooo-scraper/snapshots"/sub/"AvsB.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"match_date": "2026-11-08", "captured_at": captured,
                                 "阵容": {"home_starting_xi": ["x"]}, "欧赔": {}}))
        return p

    def test_freezes_fresh_snapshot_once_with_hash(self):
        self.write("2026-11-08T21:03:00")
        data = {"final_probabilities": [0.5, 0.3, 0.2]}
        out = freeze_prematch(self.base, self.match, "ok", "", data, self.since)
        rec = json.loads(out.read_text())
        self.assertEqual(rec["probabilities"], [0.5, 0.3, 0.2])
        self.assertEqual(rec["usage"], "postmatch_review_and_ledger_only")
        self.assertLess(rec["snapshot_captured_at"], rec["kickoff"])
        self.assertEqual(freeze_prematch(self.base, self.match, "ok", "", data, self.since), out)
        self.assertEqual(len(list(out.parent.iterdir())), 1)

    def test_stale_snapshot_from_earlier_run_is_not_frozen(self):
        self.write("2026-11-08T18:00:00")
        self.assertIsNone(freeze_prematch(self.base, self.match, "blocked", "x", None, self.since))

    def test_post_kickoff_capture_is_rejected(self):
        self.write("2026-11-08T22:05:00")
        self.assertIsNone(freeze_prematch(self.base, self.match, "ok", "", None, self.since))

    def test_runtime_only_location_is_found(self):
        p = self.write("2026-11-08T21:04:00", sub="runtime_only/la_liga")
        self.assertEqual(locate_fresh_snapshot(self.base, self.match, self.since), p)


if __name__ == "__main__":
    unittest.main()
