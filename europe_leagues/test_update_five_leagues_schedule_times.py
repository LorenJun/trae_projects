import unittest
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from update_five_leagues_schedule_times import (
    MarkdownRow,
    SourceMatch,
    build_round_table,
    choose_later_schedule,
    merge_fallback_schedule,
    sync_postponed_league,
    sync_upcoming_schedule_league,
    update_markdown_file,
)


class UpdateFiveLeaguesScheduleTimesTest(unittest.TestCase):
    def test_update_markdown_file_is_byte_idempotent(self):
        source_rounds = {
            1: [SourceMatch(1, "2026-08-15", "22:00", "主队A", "客队A", "-", False)],
            2: [SourceMatch(2, "2026-08-22", "22:00", "主队B", "客队B", "-", False)],
        }
        body = (
            "# 联赛\n\n"
            "## 赛程信息\n\n"
            "### 第1轮\n"
            "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
            "|-----|------|-----|------|-----|------|\n"
            "| 2026-08-15 | 22:00 | 主队A | - | 客队A | 未开赛 |\n"
            "### 第2轮\n"
            "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
            "|-----|------|-----|------|-----|------|\n"
            "| 2026-08-22 | 22:00 | 主队B | - | 客队B | 未开赛 |\n"
        )

        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "teams_2026-27.md"
            path.write_text(body, encoding="utf-8")
            update_markdown_file(path, source_rounds)
            first = path.read_bytes()
            update_markdown_file(path, source_rounds)
            second = path.read_bytes()

        self.assertEqual(second, first)
        self.assertIn(b"\n\n###", second)

    def test_choose_later_schedule_prefers_later_time_on_same_date(self):
        chosen = choose_later_schedule("2026-05-18", "20:00", "2026-05-18", "22:00")
        self.assertEqual(chosen, ("2026-05-18", "22:00"))

    def test_choose_later_schedule_prefers_later_date_even_if_time_earlier(self):
        chosen = choose_later_schedule("2026-05-18", "23:30", "2026-05-19", "00:30")
        self.assertEqual(chosen, ("2026-05-19", "00:30"))

    def test_choose_later_schedule_preserves_existing_valid_time_when_fetched_time_missing(self):
        chosen = choose_later_schedule("2026-05-18", "21:00", "2026-05-18", "")
        self.assertEqual(chosen, ("2026-05-18", "21:00"))

    def test_merge_fallback_schedule_only_replaces_when_fallback_is_later(self):
        rounds = {
            37: [
                SourceMatch(37, "2026-05-18", "20:00", "埃尔切", "赫塔费", "-", False),
                SourceMatch(37, "2026-05-18", "22:00", "皇家马德里", "巴塞罗那", "-", False),
            ]
        }
        fallback_rows = {
            (37, "埃尔切", "赫塔费"): ("2026-05-18", "22:00"),
            (37, "皇家马德里", "巴塞罗那"): ("2026-05-18", "21:00"),
        }

        merged = merge_fallback_schedule(rounds, fallback_rows)

        self.assertEqual(merged[37][0].time, "22:00")
        self.assertEqual(merged[37][1].time, "22:00")

    def test_build_round_table_keeps_later_existing_markdown_schedule(self):
        source_rows = [
            SourceMatch(37, "2026-05-18", "20:00", "埃尔切", "赫塔费", "-", False),
        ]
        existing_rows = {
            ("埃尔切", "赫塔费"): MarkdownRow(
                date="2026-05-18",
                time="22:00",
                home_team="埃尔切",
                score="-",
                away_team="赫塔费",
                remark="进行中；预测:平局",
            )
        }

        lines = build_round_table(source_rows, existing_rows)

        self.assertIn("| 2026-05-18 | 22:00 | 埃尔切 | - | 赫塔费 | 进行中；预测:平局 |\n", lines)

    def test_build_round_table_uses_later_fetched_schedule_when_it_exceeds_markdown(self):
        source_rows = [
            SourceMatch(37, "2026-05-19", "00:30", "埃尔切", "赫塔费", "-", False),
        ]
        existing_rows = {
            ("埃尔切", "赫塔费"): MarkdownRow(
                date="2026-05-18",
                time="22:00",
                home_team="埃尔切",
                score="-",
                away_team="赫塔费",
                remark="进行中",
            )
        }

        lines = build_round_table(source_rows, existing_rows)

        self.assertIn("| 2026-05-19 | 00:30 | 埃尔切 | - | 赫塔费 | 进行中 |\n", lines)

    def test_build_round_table_marks_finished_and_preserves_prediction_remark(self):
        source_rows = [
            SourceMatch(3, "2026-09-07", "00:00", "博洛尼亚", "萨索洛", "2-2", True),
        ]
        existing_rows = {
            ("博洛尼亚", "萨索洛"): MarkdownRow(
                date="2026-09-07",
                time="00:00",
                home_team="博洛尼亚",
                score="-",
                away_team="萨索洛",
                remark="未开赛；预测:平局 MatchID:1328080",
            )
        }

        lines = build_round_table(source_rows, existing_rows)

        self.assertIn(
            "| 2026-09-07 | 00:00 | 博洛尼亚 | 2-2 | 萨索洛 | 已结束；预测:平局 MatchID:1328080 |\n",
            lines,
        )


class SyncPostponedLeagueTest(unittest.TestCase):
    def _write_md(self, tmp_path, body: str):
        league_dir = tmp_path / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        md = league_dir / "teams_2026-27.md"
        md.write_text(body, encoding="utf-8")
        return md

    def test_sync_postponed_rewrites_only_postponed_row(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第1轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                # 已延期：md 开球时间已过，权威源挪到 08-28
                "| 2026-08-17 | 03:30 | 塞尔塔 | - | 奥萨苏纳 | 未开赛 |\n"
                # 已完赛：有比分，永不改写
                "| 2026-08-16 | 01:30 | 阿拉维斯 | 3-0 | 赫塔费 | 预测:主胜 |\n"
                # 未来未开赛：不是延期，保持不动
                "| 2026-09-01 | 03:00 | 巴塞罗那 | - | 毕尔巴鄂竞技 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)

            fake_index = {
                ("塞尔塔", "奥萨苏纳"): SourceMatch(1, "2026-08-28", "02:30", "塞尔塔", "奥萨苏纳", "-", False),
                ("阿拉维斯", "赫塔费"): SourceMatch(1, "2026-08-16", "01:30", "阿拉维斯", "赫塔费", "3-0", True),
                ("巴塞罗那", "毕尔巴鄂竞技"): SourceMatch(1, "2026-09-01", "03:00", "巴塞罗那", "毕尔巴鄂竞技", "-", False),
            }

            with mock.patch.dict(
                "update_five_leagues_schedule_times.LEAGUE_CONFIG",
                {"la_liga": {"label": "西甲", "source_url": "x", "file_path": md, "season_start_year": 2025}},
                clear=False,
            ), mock.patch(
                "update_five_leagues_schedule_times.build_source_index",
                return_value=fake_index,
            ):
                result = sync_postponed_league("la_liga", now=datetime(2026, 8, 20, 12, 0))

            self.assertEqual(len(result["postponed"]), 1)
            self.assertEqual(result["postponed"][0]["home"], "塞尔塔")
            text = md.read_text(encoding="utf-8")
            # 延期行已改期并打标记
            self.assertIn("| 2026-08-28 | 02:30 | 塞尔塔 | - | 奥萨苏纳 |", text)
            self.assertIn("延期改期：2026-08-17→2026-08-28", text)
            # 已完赛行与未来行原样保留
            self.assertIn("| 2026-08-16 | 01:30 | 阿拉维斯 | 3-0 | 赫塔费 | 预测:主胜 |", text)
            self.assertIn("| 2026-09-01 | 03:00 | 巴塞罗那 | - | 毕尔巴鄂竞技 | 未开赛 |", text)

    def test_sync_postponed_is_idempotent(self):
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第1轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-08-17 | 03:30 | 塞尔塔 | - | 奥萨苏纳 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞尔塔", "奥萨苏纳"): SourceMatch(1, "2026-08-28", "02:30", "塞尔塔", "奥萨苏纳", "-", False),
            }
            with mock.patch.dict(
                "update_five_leagues_schedule_times.LEAGUE_CONFIG",
                {"la_liga": {"label": "西甲", "source_url": "x", "file_path": md, "season_start_year": 2025}},
                clear=False,
            ), mock.patch(
                "update_five_leagues_schedule_times.build_source_index",
                return_value=fake_index,
            ):
                sync_postponed_league("la_liga", now=datetime(2026, 8, 20, 12, 0))
                # 第二次运行：日期已是 08-28（未来），不应再改写、标记不重复
                result2 = sync_postponed_league("la_liga", now=datetime(2026, 8, 20, 12, 0))

            self.assertEqual(len(result2["postponed"]), 0)
            self.assertEqual(md.read_text(encoding="utf-8").count("延期改期"), 1)


class SyncUpcomingScheduleLeagueTest(unittest.TestCase):
    """双向校时：把近端未开赛比赛对齐权威源，修正占位时间导致的静默漏检。"""

    def _write_md(self, tmp_path, body: str):
        league_dir = tmp_path / "la_liga"
        league_dir.mkdir(parents=True, exist_ok=True)
        md = league_dir / "teams_2026-27.md"
        md.write_text(body, encoding="utf-8")
        return md

    def _run(self, md, fake_index, now):
        with mock.patch.dict(
            "update_five_leagues_schedule_times.LEAGUE_CONFIG",
            {"la_liga": {"label": "西甲", "source_url": "x", "file_path": md, "season_start_year": 2025}},
            clear=False,
        ), mock.patch(
            "update_five_leagues_schedule_times.build_source_index",
            return_value=fake_index,
        ):
            return sync_upcoming_schedule_league("la_liga", now=now)

    def test_corrects_placeholder_time_earlier_than_placeholder(self):
        """核心场景：占位 09-13 23:00 比真实 09-12 03:00 更晚，仅延后通道救不了，本通道纠正。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第4轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-09-13 | 23:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(4, "2026-09-12", "03:00", "塞维利亚", "巴伦西亚", "-", False),
            }
            result = self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))

            self.assertEqual(len(result["corrected"]), 1)
            self.assertEqual(result["corrected"][0]["from"], "2026-09-13 23:00")
            self.assertEqual(result["corrected"][0]["to"], "2026-09-12 03:00")
            text = md.read_text(encoding="utf-8")
            self.assertIn("| 2026-09-12 | 03:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛 |", text)

    def test_preserves_remark_when_correcting(self):
        """行级改写只动日期/时间两列，预测备注等其余内容原样保留。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第4轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-09-13 | 23:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛；预测:主胜 2-1 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(4, "2026-09-12", "03:00", "塞维利亚", "巴伦西亚", "-", False),
            }
            self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            text = md.read_text(encoding="utf-8")
            self.assertIn("| 2026-09-12 | 03:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛；预测:主胜 2-1 |", text)

    def test_never_touches_finished_rows(self):
        """已完赛行（有比分）永不改写，即便权威源时间不同。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第4轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-09-12 | 23:00 | 塞维利亚 | 2-1 | 巴伦西亚 | 预测:主胜 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(4, "2026-09-12", "03:00", "塞维利亚", "巴伦西亚", "2-1", True),
            }
            result = self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            self.assertEqual(len(result["corrected"]), 0)
            text = md.read_text(encoding="utf-8")
            self.assertIn("| 2026-09-12 | 23:00 | 塞维利亚 | 2-1 | 巴伦西亚 | 预测:主胜 |", text)

    def test_skips_matches_beyond_horizon(self):
        """仅处理 [now, now+horizon] 内的比赛；远期暂定转播时间不搅动。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第10轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-11-01 | 23:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)
            # 权威源时间不同，但落在 8 天视野之外 -> 不改写。
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(10, "2026-11-01", "03:00", "塞维利亚", "巴伦西亚", "-", False),
            }
            result = self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            self.assertEqual(len(result["corrected"]), 0)
            self.assertIn("| 2026-11-01 | 23:00 |", md.read_text(encoding="utf-8"))

    def test_no_change_when_already_aligned(self):
        """md 与权威源日期/时间完全一致则不改写、幂等。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第4轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-09-12 | 03:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(4, "2026-09-12", "03:00", "塞维利亚", "巴伦西亚", "-", False),
            }
            original = md.read_text(encoding="utf-8")
            result = self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            self.assertEqual(len(result["corrected"]), 0)
            self.assertEqual(md.read_text(encoding="utf-8"), original)

    def test_is_idempotent_after_correction(self):
        """校时后再次运行不应再改写。"""
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            body = (
                "### 第4轮\n"
                "| 日期 | 时间 | 主队 | 比分 | 客队 | 备注 |\n"
                "|-----|------|-----|------|-----|------|\n"
                "| 2026-09-13 | 23:00 | 塞维利亚 | - | 巴伦西亚 | 未开赛 |\n"
            )
            md = self._write_md(tmp_path, body)
            fake_index = {
                ("塞维利亚", "瓦伦西亚"): SourceMatch(4, "2026-09-12", "03:00", "塞维利亚", "巴伦西亚", "-", False),
            }
            self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            result2 = self._run(md, fake_index, now=datetime(2026, 9, 11, 20, 0))
            self.assertEqual(len(result2["corrected"]), 0)


if __name__ == "__main__":
    unittest.main()
