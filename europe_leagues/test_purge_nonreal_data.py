import json
import tempfile
import unittest
from pathlib import Path

from scripts.purge_nonreal_data import scan_nonreal_data


def _teams_doc(date: str, home: str, away: str) -> str:
    return (
        "| 序号 | 球队 |\n"
        "| --- | --- |\n"
        f"| 1 | {home} |\n"
        f"| 2 | {away} |\n\n"
        "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
        "| --- | --- | --- | --- | --- | --- |\n"
        f"| {date} | 20:00 | {home} | - | {away} | 未开赛 |\n"
    )


class PurgeNonrealDataTest(unittest.TestCase):
    def test_scan_accepts_matches_from_all_available_seasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            base_dir = Path(tmp)
            league_dir = base_dir / "premier_league"
            league_dir.mkdir(parents=True)
            (league_dir / "teams_2025-26.md").write_text(
                _teams_doc("2026-05-01", "旧主队", "旧客队"),
                encoding="utf-8",
            )
            (league_dir / "teams_2026-27.md").write_text(
                _teams_doc("2026-09-01", "新主队", "新客队"),
                encoding="utf-8",
            )

            runtime_dir = base_dir / ".okooo-scraper" / "runtime"
            runtime_dir.mkdir(parents=True)
            archive = {
                "old": {
                    "league": "premier_league",
                    "match_date": "2026-05-01",
                    "home_team": "旧主队",
                    "away_team": "旧客队",
                },
                "current": {
                    "league": "premier_league",
                    "match_date": "2026-09-01",
                    "home_team": "新主队",
                    "away_team": "新客队",
                },
                "fake": {
                    "league": "premier_league",
                    "match_date": "2026-09-02",
                    "home_team": "新主队",
                    "away_team": "新客队",
                },
            }
            (runtime_dir / "prediction_archive.json").write_text(
                json.dumps(archive, ensure_ascii=False),
                encoding="utf-8",
            )
            memory_path = base_dir / "MEMORY.md"
            memory_path.write_text("", encoding="utf-8")

            report = scan_nonreal_data(base_dir, memory_path)

            self.assertEqual(report["archive"]["bad_ids"], ["fake"])


if __name__ == "__main__":
    unittest.main()
