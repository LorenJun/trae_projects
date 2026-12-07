from datetime import datetime, timedelta, timezone
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import hashlib
from concurrent.futures import ThreadPoolExecutor

from domain.prematch_freeze import freeze_prematch, locate_fresh_snapshot
from domain.decision_record import canonical_bytes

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
        self.clock_now = self.kickoff - timedelta(minutes=55)
        owner = self
        class FrozenClock(datetime):
            @classmethod
            def now(cls, tz=None):
                return owner.clock_now
        self.clock = patch("domain.prematch_freeze.datetime", FrozenClock)
        self.clock.start()

    def tearDown(self):
        self.clock.stop()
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

    def test_same_market_distinct_decisions_are_preserved(self):
        self.write("2026-11-08T21:03:00")
        data = {"final_probabilities": [0.5, 0.3, 0.2],
                "selection_policy": {"selections": ["主胜", "平局"]}}
        first = freeze_prematch(self.base, self.match, "ok", "", data, self.since)
        original = first.read_bytes()
        data["selection_policy"]["selections"].append("客胜")
        second = freeze_prematch(self.base, self.match, "ok", "", data, self.since)
        self.assertNotEqual(first, second)
        self.assertEqual(first.read_bytes(), original)
        record = json.loads(second.read_text())
        self.assertEqual(record["decision"]["selection_policy"], data["selection_policy"])
        self.assertEqual(record["decision_sha256"],
                         hashlib.sha256(canonical_bytes(record["decision"])).hexdigest())

    def test_old_snapshot_filename_is_never_overwritten(self):
        snapshot = self.write("2026-11-08T21:03:00")
        folder = self.base / ".okooo-scraper/runtime/prematch_freeze" / self.match["match_date"]
        folder.mkdir(parents=True)
        sha = hashlib.sha256(snapshot.read_bytes()).hexdigest()
        legacy = folder / f"{self.match['match_id']}__{sha[:16]}.json"
        legacy.write_text('{"legacy": true}')
        out = freeze_prematch(self.base, self.match, "ok", "", {"probabilities": [0.5, 0.3, 0.2]}, self.since)
        self.assertNotEqual(legacy, out)
        self.assertEqual(legacy.read_text(), '{"legacy": true}')

    def test_recording_at_or_after_kickoff_is_rejected(self):
        self.write("2026-11-08T21:03:00")
        for offset in (0, 1):
            self.clock_now = self.kickoff + timedelta(seconds=offset)
            self.assertIsNone(freeze_prematch(self.base, self.match, "ok", "", {}, self.since))

    def test_registry_failure_does_not_lose_or_rewrite_published_freeze(self):
        self.write("2026-11-08T21:03:00")
        with patch("runtime.result_sync.register_frozen_result_sync",
                   side_effect=OSError("registry unavailable")) as register:
            first = freeze_prematch(self.base, self.match, "ok", "", {}, self.since)
            original = first.read_bytes()
            second = freeze_prematch(self.base, self.match, "ok", "", {}, self.since)
        self.assertEqual(register.call_count, 2)
        self.assertEqual(first, second)
        self.assertEqual(first.read_bytes(), original)
        self.assertEqual(list(first.parent.iterdir()), [first])

    def test_future_capture_is_rejected(self):
        self.write("2026-11-08T21:06:00")
        self.assertIsNone(freeze_prematch(self.base, self.match, "ok", "", {}, self.since))

    def test_blocked_shadow_probability_is_separate(self):
        self.write("2026-11-08T21:03:00")
        data = {"all_probabilities": {"主胜": .5, "平局": .3, "客胜": .2},
                "prediction_blocked": True, "blocked_reason": "missing_totals"}
        out = freeze_prematch(self.base, self.match, "blocked", "missing_totals", data, self.since)
        record = json.loads(out.read_text())
        self.assertIsNone(record["probabilities"])
        self.assertEqual(record["decision"]["disposition"], "blocked")
        self.assertEqual(record["decision"]["shadow_probabilities"], data["all_probabilities"])
        self.assertEqual(record["decision"]["result"], data)

    def test_candidate_receipts_and_qualification_are_frozen(self):
        self.write("2026-11-08T21:03:00")
        data = {"final_probabilities": [.5, .3, .2], "prediction_blocked": True,
                "production_qualified": False, "candidate_delivery_status": "complete",
                "candidate_trial_refs": {"direction": {"record_id": "r1", "payload_hash": "abc"}}}
        out = freeze_prematch(self.base, self.match, "ok", "trial", data, self.since)
        decision = json.loads(out.read_text())["decision"]
        self.assertEqual(decision["disposition"], "candidate")
        self.assertFalse(decision["production_qualified"])
        self.assertFalse(decision["selection_policy_present"])
        self.assertEqual(decision["candidate_trial_refs"], data["candidate_trial_refs"])
        self.assertEqual(decision["probabilities"], [.5, .3, .2])
        self.assertIn("selection_solver.py", decision["decision_code_sha256"])

    def test_newest_snapshot_wins_between_runtime_and_league(self):
        self.write("2026-11-08T21:03:00")
        latest = self.write("2026-11-08T21:04:00", sub="runtime_only/la_liga")
        self.assertEqual(locate_fresh_snapshot(self.base, self.match, self.since), latest)

    def test_concurrent_freeze_leaves_one_complete_file(self):
        self.write("2026-11-08T21:03:00")
        def run(_):
            return freeze_prematch(self.base, self.match, "ok", "", {"probabilities": [.5, .3, .2]}, self.since)
        with ThreadPoolExecutor(max_workers=4) as pool:
            paths = list(pool.map(run, range(8)))
        self.assertEqual(len(set(paths)), 1)
        record = json.loads(paths[0].read_text())
        self.assertEqual(record["probabilities"], [.5, .3, .2])
        self.assertEqual(list(paths[0].parent.iterdir()), [paths[0]])


if __name__ == "__main__":
    unittest.main()
