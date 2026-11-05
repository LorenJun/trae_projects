import json
import tempfile
import unittest
from pathlib import Path

from scripts.backfill_27_season_market_snapshots import (
    _find_existing_snapshot,
    _market_payload_from_archive,
)
from okooo_live_snapshot import find_snapshot_for_match


class MarketSnapshotLookupTest(unittest.TestCase):
    def test_formal_lookup_finds_archive_only_competition_snapshot(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            snapshot_dir = (
                Path(temp_dir)
                / ".okooo-scraper"
                / "snapshots"
                / "runtime_only"
                / "europa_league"
            )
            snapshot_dir.mkdir(parents=True)
            expected = snapshot_dir / "波兹南vs勒沃.json"
            expected.write_text(
                json.dumps(
                    {
                        "match_id": "1347722",
                        "match_date": "2026-10-16",
                        "home_team": "波兹南",
                        "away_team": "勒沃",
                    }
                ),
                encoding="utf-8",
            )

            found = find_snapshot_for_match(
                temp_dir,
                "europa_league",
                match_id="1347722",
                home_team="波兹南",
                away_team="勒沃",
                match_date="2026-10-16",
            )

        self.assertIsNotNone(found)
        self.assertEqual(Path(found[0]), expected)

    def test_archive_market_payload_falls_back_to_full_prediction(self):
        payload = {"available": True, "euro": {"initial": {}, "final": {}}}

        resolved = _market_payload_from_archive(
            {"full_prediction": {"market_snapshot": payload}}
        )

        self.assertEqual(resolved, payload)

    def _write_snapshots(self, root: Path) -> Path:
        snapshot_dir = root / ".okooo-scraper" / "snapshots" / "serie_a"
        snapshot_dir.mkdir(parents=True)
        (snapshot_dir / "a_date_fallback.json").write_text(
            json.dumps(
                {
                    "match_id": "wrong-id",
                    "match_date": "2026-09-08",
                    "home_team": "卡利亚里",
                    "away_team": "莱切",
                }
            ),
            encoding="utf-8",
        )
        exact = snapshot_dir / "z_exact_id.json"
        exact.write_text(
            json.dumps(
                {
                    "match_id": "1328081",
                    "match_date": "2026-09-07",
                    "home_team": "卡利亚里",
                    "away_team": "莱切",
                }
            ),
            encoding="utf-8",
        )
        return exact

    def test_backfill_lookup_prioritizes_match_id_over_date_fallback(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            exact = self._write_snapshots(root)
            path, payload = _find_existing_snapshot(
                root,
                {
                    "league": "serie_a",
                    "match_date": "2026-09-08",
                    "home_team": "卡利亚里",
                    "away_team": "莱切",
                    "external_match_id": "1328081",
                },
            )

        self.assertEqual(path, exact)
        self.assertEqual(payload["match_id"], "1328081")

if __name__ == "__main__":
    unittest.main()
