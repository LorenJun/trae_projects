"""显式联赛别名不改变赛事身份；真实身份与时间冲突仍须阻断。"""
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from domain.evidence_records import record_schedule_capture
from domain.prediction_evidence import BEIJING
from storage.fixtures import FixtureRepository


class FixtureAliasIdentityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "okooo_team_aliases.json").write_text(json.dumps({
            "premier_league": {"热刺": ["托特纳姆热刺"], "利兹联": []},
            "other_league": {"不同队": ["仅外联赛别名"]},
        }), encoding="utf-8")
        self.start = datetime.now(BEIJING) + timedelta(hours=3)
        self.repository = FixtureRepository(self.root)
        self.fixture = {"league": "premier_league", "season": "2026-27",
                        "home_team": "利兹联", "away_team": "托特纳姆热刺",
                        "kickoff": self.start.isoformat(), "status": "scheduled"}
        self.bound = self.repository.revise(
            self.fixture, provider="okooo", provider_id="1331864", evidence_id=None,
            now=datetime.now(BEIJING).isoformat(), key="original")

    def identity(self, **changes):
        args = dict(provider="okooo", provider_id="1331864", league="premier_league",
                    home="利兹联", away="热刺", kickoff=self.start.isoformat(),
                    as_of=datetime.now(BEIJING).isoformat())
        args.update(changes)
        return self.repository.prediction_identity(**args)

    def test_stored_alias_resolves_without_revising_identity(self):
        result = self.identity()
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["fixture_record_id"], self.bound["record_id"])
        self.assertEqual(len(self.repository.records.history("fixture", self.bound["fixture_id"])), 1)

    def test_current_snapshot_accepts_same_league_alias(self):
        snapshot = {"captured_at": datetime.now(BEIJING).isoformat(),
                    "identity_verified": True, "match_id": "1331864",
                    "league_code": "premier_league", "home_team": "利兹联",
                    "away_team": "热刺", "match_date": self.start.date().isoformat()}
        result = self.repository.bind_current_target(
            snapshot, league="premier_league", home="利兹联", away="托特纳姆热刺",
            kickoff=self.start.isoformat(), as_of=datetime.now(BEIJING).isoformat())
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["fixture_record_id"], self.bound["record_id"])

    def test_different_reversed_league_and_kickoff_still_block(self):
        for changes in ({"away": "不同队"}, {"home": "热刺", "away": "利兹联"},
                        {"league": "other_league"},
                        {"kickoff": (self.start + timedelta(minutes=1)).isoformat()},
                        {"away": "仅外联赛别名"}):
            with self.subTest(changes=changes):
                self.assertFalse(self.identity(**changes)["passed"])

    def test_finished_status_still_blocks(self):
        self.repository.records.append("fixture", self.bound["fixture_id"],
                                       {**self.fixture, "status": "finished"})
        self.repository.records.append("provider_mapping", "okooo:1331864", {
            **self.bound, "fixture_revision": 2,
            "effective_at": datetime.now(BEIJING).isoformat()})
        self.assertFalse(self.identity()["passed"])

    def schedule(self, **changes):
        row = {"match_id": "1331864", "home_team": "利兹联", "away_team": "热刺",
               "kickoff_time": self.start.strftime("%H:%M"), "status": "待进行"}
        row.update(changes)
        # 赛程以分钟为单位；原记录同样采用这一精度。
        return {"league_code": "premier_league", "date": self.start.date().isoformat(),
                "source_url": "https://m.okooo.com/saishi/17/",
                "date_click": {"clicked": True}, "matches": [row]}

    def test_schedule_alias_preserves_mapping_without_spurious_revision(self):
        self.start = self.start.replace(second=0, microsecond=0)
        self.repository.revise({**self.fixture, "kickoff": self.start.isoformat()},
            provider="okooo", provider_id="1331864", evidence_id=None,
            now=datetime.now(BEIJING).isoformat(), key="minute-time")
        before = self.repository.records.history("fixture", self.bound["fixture_id"])
        result = record_schedule_capture(self.root, self.schedule(), raw_uri="source.json")
        self.assertTrue(result["passed"], result)
        self.assertEqual(self.repository.records.history("fixture", self.bound["fixture_id"]), before)
        rejected = record_schedule_capture(
            self.root, self.schedule(away_team="不同队"), raw_uri="different.json")
        self.assertFalse(rejected["passed"])
        self.assertEqual(rejected["errors"][0]["reason"],
                         "provider_identity_change_requires_manual_proof")


if __name__ == "__main__":
    unittest.main()
