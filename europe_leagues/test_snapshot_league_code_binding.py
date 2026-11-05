from datetime import datetime, timedelta, timezone
import tempfile
import unittest
from pathlib import Path

from okooo_live_snapshot import LEAGUE_CODE_TO_CN
from okooo_save_snapshot import _league_slug
from storage.fixtures import FixtureRepository

BJ = timezone(timedelta(hours=8))


class SnapshotLeagueCodeBindingTest(unittest.TestCase):
    """Refresh passes the Chinese league label; the snapshot must carry the project code."""

    def test_five_leagues_bind_with_snapshot_league_code(self):
        kickoff = datetime(2026, 11, 8, 22, 0, tzinfo=BJ)
        for i, code in enumerate(("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")):
            with self.subTest(code=code), tempfile.TemporaryDirectory() as tmp:
                snapshot = {"captured_at": (kickoff-timedelta(hours=1)).isoformat(),
                            "identity_verified": True, "match_id": str(1336000+i),
                            "league_code": _league_slug(LEAGUE_CODE_TO_CN[code]),
                            "home_team": "A", "away_team": "B", "match_date": "2026-11-08"}
                result = FixtureRepository(Path(tmp)).bind_current_target(
                    snapshot, league=code, home="A", away="B", kickoff="2026-11-08T22:00",
                    as_of=(kickoff-timedelta(minutes=55)).isoformat())
                self.assertEqual(result["reason"], "current_fixture_fields_bound")

    def test_missing_league_code_still_blocks(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = FixtureRepository(Path(tmp)).bind_current_target(
                {"captured_at": "2026-11-08T21:00:00+08:00", "identity_verified": True,
                 "match_id": "1", "home_team": "A", "away_team": "B", "match_date": "2026-11-08"},
                league="la_liga", home="A", away="B", kickoff="2026-11-08T22:00",
                as_of="2026-11-08T21:05:00+08:00")
            self.assertEqual(result["reason"], "fixture_mapping_identity_or_status_conflict")


if __name__ == "__main__":
    unittest.main()
