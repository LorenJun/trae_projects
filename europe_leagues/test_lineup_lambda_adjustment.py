"""okooo 阵容(form.php) 首发身价 + 缺阵 → λ 调整链路回归测试。

覆盖两段：
1. extract_current_odds 把快照「阵容」块归一化并透传（found→available）。
2. MatchIntelligenceEngine._derive_lineup_edge 的单调性、截断、缺失兜底。
"""
import unittest
from datetime import datetime
from unittest.mock import patch

from okooo_live_snapshot import extract_current_odds
from domain.intelligence import MatchIntelligenceEngine as E
from domain.prediction_evidence import BEIJING
from scripts.build_world_cup_daily_html import _lineup_block, _validated_lineup


AS_OF_TIME = "2026-06-15T18:00:00+08:00"
MATCH_ID = "1"


def _lineup(hv, av, hin=0, ain=0, hiv=0, aiv=0, found=True):
    return {
        "found": found,
        "confirmed": True,
        "lineup_type": "confirmed",
        "captured_at": "2026-06-15T17:00:00+08:00",
        "match_id": MATCH_ID,
        "home_starting_value_wan": hv,
        "away_starting_value_wan": av,
        "home_injury_count": hin,
        "away_injury_count": ain,
        "home_injury_value_wan": hiv,
        "away_injury_value_wan": aiv,
        "home_starting_xi": [{"number": 1, "name": "甲", "position": "门将", "value_wan": 100}],
        "away_starting_xi": [{"number": 1, "name": "乙", "position": "门将", "value_wan": 50}],
    }


class LineupTransmitTest(unittest.TestCase):
    def test_extract_current_odds_transmits_lineup(self):
        snap = {"match_id": "1", "阵容": _lineup(8937.5, 1345, ain=2, aiv=160)}
        out = extract_current_odds(snap)
        self.assertIn("阵容", out)
        ln = out["阵容"]
        self.assertTrue(ln.get("available"))
        self.assertEqual(ln.get("home_starting_value_wan"), 8937.5)
        self.assertEqual(ln.get("away_injury_count"), 2)
        self.assertEqual(len(ln.get("home_starting_xi")), 1)

    def test_extract_current_odds_skips_unfound_lineup(self):
        snap = {"match_id": "1", "阵容": {"found": False}}
        out = extract_current_odds(snap)
        self.assertEqual(out.get("阵容"), {})

    def test_extract_current_odds_missing_lineup_is_empty(self):
        out = extract_current_odds({"match_id": "1"})
        self.assertEqual(out.get("阵容"), {})

    def test_world_cup_lineup_preserves_partial_starting_xi(self):
        partial_home = [
            {"number": 1, "name": "诺伊尔", "position": "门将", "value_wan": 400},
            {"number": 2, "name": "吕迪格", "position": "后卫", "value_wan": 900},
            {"number": 6, "name": "基米希", "position": "后卫", "value_wan": 4000},
            {"number": 7, "name": "格纳布里", "position": "前锋", "value_wan": 2000},
        ]
        partial_away = [
            {"number": 2, "name": "Gustavo Velásquez", "position": "后卫", "value_wan": 40},
            {"number": 3, "name": "奥马尔·阿尔德雷特", "position": "后卫", "value_wan": 1500},
            {"number": 4, "name": "Juan Cáceres", "position": "后卫", "value_wan": 500},
            {"number": 7, "name": "米格爾·艾馬朗", "position": "中场", "value_wan": 800},
        ]
        d = {
            "home_team": "德国",
            "away_team": "巴拉圭",
            "match_id": MATCH_ID,
            "as_of_time": AS_OF_TIME,
            "market_snapshot": {
                "阵容": {
                    **_lineup(7300, 2840),
                    "available": True,
                    "home_starting_xi": partial_home,
                    "away_starting_xi": partial_away,
                }
            },
        }
        rosters = {"德国": partial_home, "巴拉圭": partial_away}
        with patch(
            "scripts.build_world_cup_daily_html._team_roster",
            side_effect=rosters.get,
        ) as roster:
            lineup, meta = _validated_lineup(d)
            display = _lineup_block(d)
        roster.assert_any_call("德国")
        roster.assert_any_call("巴拉圭")
        self.assertEqual(len(lineup["home_starting_xi"]), 4)
        self.assertEqual(len(lineup["away_starting_xi"]), 4)
        self.assertEqual(lineup["home_starting_xi"], partial_home)
        self.assertEqual(lineup["away_starting_xi"], partial_away)
        for side in ("home", "away"):
            self.assertFalse(meta[f"{side}_completed"])
            self.assertFalse(meta[f"{side}_fallback"])
            self.assertEqual(lineup[f"{side}_lineup_warning"], "okooo_lineup_partial")
            self.assertTrue(all("_source" not in p for p in lineup[f"{side}_starting_xi"]))
        self.assertTrue(meta["lineup_quality"]["allowed"])
        self.assertEqual(meta["lineup_quality"], lineup["lineup_quality"])
        self.assertIn("已确认且在有效时间内", display)
        self.assertIn("保留实际采集人数", display)

    def test_world_cup_lineup_does_not_fake_missing_lineup_page(self):
        d = {"home_team": "德国", "away_team": "巴拉圭", "market_snapshot": {"阵容": {}}}
        lineup, meta = _validated_lineup(d)
        self.assertEqual(lineup, {})
        self.assertFalse(meta.get("home_fallback"))
        self.assertFalse(meta.get("away_fallback"))
        self.assertFalse(meta.get("home_completed"))
        self.assertFalse(meta.get("away_completed"))
        self.assertEqual(_lineup_block(d), "")

    def test_world_cup_lineup_discards_mismatched_players_without_fabrication(self):
        wrong_home = [{"number": i, "name": f"wrong-player-{i}"} for i in range(1, 5)]
        actual_away = [{"number": i, "name": f"away-player-{i}"} for i in range(1, 5)]
        src = _lineup(5000, 1000, hin=2)
        src.update(home_starting_xi=wrong_home, away_starting_xi=actual_away)
        d = {
            "home_team": "home", "away_team": "away",
            "match_id": MATCH_ID, "as_of_time": AS_OF_TIME,
            "market_snapshot": {"阵容": src},
        }
        rosters = {
            "home": [{"name": f"home-player-{i}"} for i in range(1, 12)],
            "away": actual_away,
        }
        with patch(
            "scripts.build_world_cup_daily_html._team_roster",
            side_effect=rosters.get,
        ) as roster:
            lineup, meta = _validated_lineup(d)
            display = _lineup_block(d)
        roster.assert_any_call("home")
        roster.assert_any_call("away")
        self.assertEqual(lineup["home_starting_xi"], [])
        self.assertIsNone(lineup["home_starting_value_wan"])
        self.assertIsNone(lineup["home_injury_count"])
        self.assertEqual(lineup["home_lineup_warning"], "okooo_lineup_identity_mismatch")
        self.assertEqual(lineup["away_starting_xi"], actual_away)
        self.assertEqual(src["home_starting_xi"], wrong_home)
        for side in ("home", "away"):
            self.assertFalse(meta[f"{side}_completed"])
            self.assertFalse(meta[f"{side}_fallback"])
        self.assertNotIn("wrong-player", display)
        self.assertNotIn("home-player", display)
        for player in actual_away:
            self.assertIn(player["name"], display)

    def test_world_cup_unverified_lineup_display_is_observation_only(self):
        src = _lineup(5000, 1000)
        src.pop("confirmed")
        src.pop("lineup_type")
        d = {
            "home_team": "home", "away_team": "away",
            "match_id": MATCH_ID, "as_of_time": AS_OF_TIME,
            "market_snapshot": {"阵容": src},
        }
        lineup, meta = _validated_lineup(d)
        self.assertFalse(meta["lineup_quality"]["allowed"])
        self.assertEqual(meta["lineup_quality"]["reason"], "unverified_lineup")
        self.assertEqual(lineup["home_starting_xi"], src["home_starting_xi"])
        display = _lineup_block(d)
        self.assertIn("未通过首发确认或时效校验，仅供观察", display)
        self.assertNotIn("已确认且在有效时间内", display)


class LineupEdgeTest(unittest.TestCase):
    @staticmethod
    def _edge(lineup):
        return E._derive_lineup_edge({
            "阵容": lineup, "as_of_time": AS_OF_TIME, "match_id": MATCH_ID,
        })

    def test_equal_value_no_edge(self):
        e = self._edge(_lineup(2000, 2000))
        self.assertTrue(e["available"])
        self.assertEqual(e["home_edge"], 0.0)
        self.assertEqual(e["away_edge"], -0.0)

    def test_home_stronger_positive_edge(self):
        e = self._edge(_lineup(5000, 1000))
        self.assertGreater(e["home_edge"], 0.0)
        self.assertAlmostEqual(e["home_edge"], -e["away_edge"], places=4)

    def test_away_stronger_negative_edge(self):
        e = self._edge(_lineup(1000, 5000))
        self.assertLess(e["home_edge"], 0.0)

    def test_value_edge_monotonic_and_clipped(self):
        small = self._edge(_lineup(1200, 1000))["value_edge"]
        big = self._edge(_lineup(5000, 1000))["value_edge"]
        extreme = self._edge(_lineup(100000, 1))["value_edge"]
        self.assertLess(small, big)
        self.assertLessEqual(extreme, 0.06)  # 身价分量上限
        self.assertGreaterEqual(extreme, -0.06)
        self.assertEqual(extreme, 0.06)
        self.assertEqual(self._edge(_lineup(1, 100000))["value_edge"], -0.06)

    def test_injury_favors_opponent(self):
        # 客队缺阵 → 利好主队（home_edge 比无缺阵更高）
        base = self._edge(_lineup(2000, 2000))["home_edge"]
        away_hurt = self._edge(_lineup(2000, 2000, ain=3, aiv=600))["home_edge"]
        self.assertGreater(away_hurt, base)
        # 主队缺阵 → 利好客队
        home_hurt = self._edge(_lineup(2000, 2000, hin=3, hiv=600))["home_edge"]
        self.assertLess(home_hurt, base)

    def test_injury_edge_clipped(self):
        e = self._edge(_lineup(2000, 2000, ain=11, aiv=99999))
        self.assertLessEqual(e["injury_edge"], 0.05)
        self.assertEqual(e["injury_edge"], 0.05)
        self.assertEqual(
            self._edge(_lineup(2000, 2000, hin=11, hiv=99999))["injury_edge"], -0.05,
        )

    def test_unavailable_lineup_no_edge(self):
        self.assertFalse(self._edge({"available": False})["available"])
        # found 只代表采集成功，确认、时间及比赛身份仍必须通过校验。
        self.assertTrue(self._edge(_lineup(2000, 2000, found=True))["available"])

    def test_confirmation_flag_or_type_allows_fresh_matching_lineup(self):
        for confirmation in ("confirmed", "lineup_type"):
            with self.subTest(confirmation=confirmation):
                lineup = _lineup(5000, 1000)
                lineup.pop("lineup_type" if confirmation == "confirmed" else "confirmed")
                edge = self._edge(lineup)
                self.assertTrue(edge["available"])
                self.assertEqual(edge["lineup_quality"]["reason"], "confirmed_fresh")
                self.assertGreater(edge["home_edge"], 0.0)

    def test_lineup_quality_blocks_invalid_evidence(self):
        cases = [
            ("predicted", {"confirmed": False, "lineup_type": "predicted"}, [], "predicted_lineup"),
            ("unknown", {"confirmed": False, "lineup_type": "unknown"}, [], "unverified_lineup"),
            ("found_only", {}, ["confirmed", "lineup_type"], "unverified_lineup"),
            ("stale", {"captured_at": "2026-06-15T11:59:59+08:00"}, [], "stale_lineup"),
            ("future", {"captured_at": "2026-06-15T18:00:01+08:00"}, [], "future_lineup"),
            ("wrong_id", {"match_id": "other-match"}, [], "lineup_match_mismatch"),
            ("missing_id", {}, ["match_id"], "lineup_match_mismatch"),
            ("missing_time", {}, ["captured_at"], "missing_or_invalid_lineup_time"),
            ("invalid_time", {"captured_at": "not-a-time"}, [], "missing_or_invalid_lineup_time"),
        ]
        for name, updates, removed, reason in cases:
            with self.subTest(scenario=name):
                lineup = _lineup(5000, 1000, ain=3, aiv=600)
                lineup.update(updates)
                for key in removed:
                    lineup.pop(key)
                edge = self._edge(lineup)
                self.assertFalse(edge["available"])
                self.assertFalse(edge["lineup_quality"]["allowed"])
                self.assertEqual(edge["lineup_quality"]["reason"], reason)
                self.assertEqual(edge["home_edge"], 0.0)
                self.assertEqual(edge["away_edge"], 0.0)
                self.assertNotIn("value_edge", edge)
                self.assertNotIn("injury_edge", edge)
                self.assertTrue(any(reason in signal for signal in edge["signals"]))

    def test_lineup_freshness_includes_zero_and_six_hours(self):
        for captured_at in (AS_OF_TIME, "2026-06-15T12:00:00+08:00"):
            with self.subTest(captured_at=captured_at):
                lineup = _lineup(5000, 1000)
                lineup["captured_at"] = captured_at
                self.assertTrue(self._edge(lineup)["available"])

    def test_missing_as_of_time_uses_beijing_clock(self):
        now = datetime(2026, 6, 15, 18, tzinfo=BEIJING)
        with patch("domain.lineup_quality.datetime", wraps=datetime) as clock:
            clock.now.return_value = now
            fresh = E._derive_lineup_edge({"阵容": _lineup(5000, 1000), "match_id": MATCH_ID})
            stale_lineup = _lineup(5000, 1000)
            stale_lineup["captured_at"] = "2026-06-15T11:59:59+08:00"
            stale = E._derive_lineup_edge({"阵容": stale_lineup, "match_id": MATCH_ID})
        self.assertEqual(clock.now.call_count, 2)
        clock.now.assert_called_with(BEIJING)
        self.assertTrue(fresh["available"])
        self.assertGreater(fresh["home_edge"], 0.0)
        self.assertFalse(stale["available"])
        self.assertEqual(stale["lineup_quality"]["reason"], "stale_lineup")
        self.assertEqual(stale["home_edge"], 0.0)
        self.assertEqual(stale["away_edge"], 0.0)

    def test_missing_or_zero_values_safe(self):
        self.assertFalse(E._derive_lineup_edge({})["available"])
        self.assertFalse(E._derive_lineup_edge(None)["available"])
        self.assertFalse(self._edge(_lineup(0, 1000))["available"])

    def test_real_czech_south_africa_edge(self):
        # 真实快照口径：捷克 8937.5万 vs 南非 1345万 + 南非缺阵2人/160万
        e = self._edge(_lineup(8937.5, 1345, ain=2, aiv=160))
        self.assertTrue(e["available"])
        self.assertEqual(e["value_edge"], 0.06)        # 6.6x 打满上限
        self.assertGreater(e["injury_edge"], 0.0)       # 南非缺阵利好捷克
        self.assertGreater(e["home_edge"], 0.06)        # 身价 + 缺阵叠加


class FavColdDrawRiskTest(unittest.TestCase):
    """升盘升水（庄家加深让球却抬热门水位）→ 独立平局风险标志，不被净额对冲抹平。"""

    @staticmethod
    def _odds(h_i, h_f, hcp_i, hcp_f, hw_i, hw_f, aw_i, aw_f):
        return {
            "欧赔": {"initial": {"home": h_i, "draw": 4.0, "away": 5.0},
                     "final": {"home": h_f, "draw": 4.2, "away": 6.0}},
            "亚值": {"initial": {"handicap_value": hcp_i, "home_water": hw_i, "away_water": aw_i},
                     "final": {"handicap_value": hcp_f, "home_water": hw_f, "away_water": aw_f}},
            "大小球": {"initial": {"line": 2.5, "over": 1.92, "under": 1.94},
                       "final": {"line": 2.5, "over": 1.91, "under": 1.95}},
        }

    def test_deepen_with_rising_fav_water_flags_cold_draw(self):
        # 比利时vs埃及形态：欧赔收紧(1.62->1.51) + 盘口加深(-1->-1.25) + 主水反升(2.00->2.24)
        odds = self._odds(1.62, 1.51, -1.0, -1.25, 2.00, 2.24, 1.83, 1.73)
        bp = E()._build_market_intelligence(odds)["bookmaker_psychology"]
        self.assertGreater(bp["fav_cold_draw_risk"], 0.0)

    def test_deepen_without_water_rise_no_flag(self):
        # 盘口加深但主水下降（庄家真信热门）→ 不应触发冷平标志
        odds = self._odds(1.62, 1.51, -1.0, -1.25, 2.10, 1.90, 1.83, 1.95)
        bp = E()._build_market_intelligence(odds)["bookmaker_psychology"]
        self.assertEqual(bp["fav_cold_draw_risk"], 0.0)

    def test_no_deepen_no_flag(self):
        # 盘口未加深 → 不触发
        odds = self._odds(1.62, 1.51, -1.0, -1.0, 2.00, 2.24, 1.83, 1.73)
        bp = E()._build_market_intelligence(odds)["bookmaker_psychology"]
        self.assertEqual(bp["fav_cold_draw_risk"], 0.0)

    def test_flag_lifts_draw_probability_without_flipping_argmax(self):
        # 软提升端到端：触发升盘升水时平局概率应高于无该信号的同强度对照，
        # 但不把热门主胜翻成平局（argmax 不变）。
        import tempfile
        from enhanced_prediction_workflow import EnhancedPredictor

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        predictor = EnhancedPredictor(base_dir=folder.name)
        trap = self._odds(1.62, 1.51, -1.0, -1.25, 2.00, 2.24, 1.83, 1.73)
        # 对照：同样欧赔收紧但盘口不加深、主水不升（庄家真信热门）
        calm = self._odds(1.62, 1.51, -1.0, -1.0, 2.10, 1.95, 1.83, 1.90)

        def draw_p(odds):
            r = predictor.predict_match(
                home_team="AAA", away_team="BBB", league_code="world_cup",
                match_date="2026-06-15", current_odds=odds, match_id="t",
                force_refresh_odds=False, persist=False,
            )
            self.assertTrue(r["prediction_blocked"])
            self.assertEqual(r["final_probabilities"], {})
            return r["blocked_shadow_prediction"]["final_probabilities"]

        fp_trap = draw_p(trap)
        fp_calm = draw_p(calm)
        self.assertGreater(fp_trap["draw"], fp_calm["draw"])
        # 软提升不应把主胜热门翻成平局
        self.assertGreaterEqual(fp_trap["home_win"], fp_trap["draw"])


if __name__ == "__main__":
    unittest.main()
