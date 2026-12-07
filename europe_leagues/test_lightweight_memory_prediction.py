from copy import deepcopy
from datetime import date, timedelta
import unittest
from unittest.mock import patch
import subprocess

from domain.lightweight_prediction import (
    _apply_handicap_adjustment,
    _build_squad_context,
    _pick_top_scores,
    build_lightweight_prediction_result,
    capture_okooo_snapshot,
)


def confirmed_lineup(**overrides):
    lineup = {
        "found": True,
        "confirmed": True,
        "match_id": "1309999",
        "captured_at": "2026-05-11T23:00:00+08:00",
        "home_squad_value_wan": 30000.0,
        "away_squad_value_wan": 30000.0,
        "home_starting_value_wan": 20000.0,
        "away_starting_value_wan": 20000.0,
        "home_injury_count": 0,
        "away_injury_count": 0,
    }
    lineup.update(overrides)
    return {
        "match_id": "1309999",
        "as_of_time": "2026-05-12T02:00:00+08:00",
        "阵容": lineup,
    }


class LightweightMemoryPredictionTest(unittest.TestCase):
    def test_capture_rejects_wrong_fixture_proof_and_empty_team(self):
        import tempfile
        import json
        from pathlib import Path
        proof = {"match_id": "1332886", "league": "英冠", "status": "scheduled",
                 "home_team": "谢菲联", "away_team": "雷克斯",
                 "source_url": "https://m.okooo.com/saishi/18/",
                 "raw_text": "10-31 04:00 谢菲联 VS 雷克斯",
                 "kickoff_at": "2026-10-31T04:00:00+08:00"}
        base = {"match_id": "1332886", "match_date": "2026-10-31",
                "home_team": "谢菲联", "away_team": "雷克斯",
                "identity_verified": True, "identity_source": "independent_schedule",
                "identity_proof": proof}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "capture.json"
            for field, value in (("league", "德乙"), ("match_id", "999"),
                                 ("home_team", "雷克斯"),
                                 ("kickoff_at", "2026-11-01T04:00:00+08:00")):
                snapshot = deepcopy(base)
                snapshot["identity_proof"][field] = value
                path.write_text(json.dumps(snapshot))
                with self.subTest(field=field), patch(
                    "domain.lightweight_prediction.subprocess.run",
                    return_value=subprocess.CompletedProcess([], 0, str(path), "")):
                    with self.assertRaisesRegex(RuntimeError, "独立身份校验失败"):
                        capture_okooo_snapshot(base_dir=tmp, league_name="英冠",
                            home_team="谢菲联", away_team="雷克斯", match_date="2026-10-31",
                            match_time="04:00", match_id="1332886")
            snapshot = deepcopy(base)
            snapshot["home_team"] = ""
            path.write_text(json.dumps(snapshot))
            with patch("domain.lightweight_prediction.subprocess.run",
                       return_value=subprocess.CompletedProcess([], 0, str(path), "")):
                with self.assertRaisesRegex(RuntimeError, "独立身份校验失败"):
                    capture_okooo_snapshot(base_dir=tmp, league_name="英冠",
                        home_team="谢菲联", away_team="雷克斯", match_date="2026-10-31",
                        match_time="04:00", match_id="1332886")

    def test_capture_failure_retains_original_stderr(self):
        import tempfile
        import json
        with tempfile.TemporaryDirectory() as tmp, patch(
            "domain.lightweight_prediction.subprocess.run",
            side_effect=subprocess.CalledProcessError(
                1, ["capture"], output="", stderr="strict_match_identity_unverified: source_league"),
        ) as run:
            with self.assertRaises(RuntimeError) as caught:
                capture_okooo_snapshot(base_dir=tmp, league_name="英冠",
                    home_team="谢菲联", away_team="雷克斯", match_date="2026-10-31",
                    match_time="04:00", match_id="1332886")
            error = json.loads(str(caught.exception))
            self.assertEqual(error["status"], "fetch_failed")
            self.assertIn("source_league", error["stderr"])
            self.assertEqual(run.call_args.kwargs["timeout"], 900)

    def _snapshot(self):
        return {
            "match_id": "1309999",
            "欧赔": {
                "final": {"home": 1.76, "draw": 3.55, "away": 4.20},
                "initial": {"home": 1.90, "draw": 3.40, "away": 3.80},
            },
            "亚值": {
                "final": {"handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.58, "away_water": 2.53},
                "initial": {"handicap_text": "平/半", "handicap_value": -0.25, "home_water": 1.91, "away_water": 1.91},
            },
            "大小球": {
                "final": {"line": 2.75, "over": 1.95, "under": 1.85},
                "initial": {"line": 2.75, "over": 1.92, "under": 1.87},
            },
            "凯利": {"final": {"home": 0.95, "draw": 0.95, "away": 0.95}},
        }

    def _result(self, snapshot=None, archive=None):
        # 此组验证三盘和候选算法，盘链/制品终审由发布边界组独立覆盖。
        with patch("storage.archive.PredictionArchiveStore.load",
                   autospec=True, return_value=archive if archive is not None else {}) as load, patch(
                       "domain.publication.complete_risk_review",
                       side_effect=lambda result, **kwargs: result):
            result = build_lightweight_prediction_result(
                snapshot=self._snapshot() if snapshot is None else snapshot,
                league_name="英冠",
                league_code="championship",
                home_team="米尔沃尔",
                away_team="赫尔城",
                match_date="2026-05-12",
                match_time="03:00",
                match_id="1309999",
            )
            if result["market_quality_gate"]["passed"]:
                load.assert_called_once()
            else:
                load.assert_not_called()
        return result

    def _archive(self, stage, sample_count=30, day_count=3, league="championship"):
        # 合成冻结样本仅验证验收契约，不代表实战收益。
        archive = {}
        for index in range(sample_count):
            day = (date(2026, 5, 8) + timedelta(days=index % day_count)).isoformat()
            baseline = {"home_win": 0.4, "draw": 0.3, "away_win": 0.3}
            candidate = {"home_win": 0.6, "draw": 0.2, "away_win": 0.2}
            archive[str(index)] = {
                "league": league, "match_date": day, "actual_winner": "home",
                "prematch_prediction": {
                    "evidence_schema": 1,
                    "generated_at": f"{day}T18:00:00+08:00",
                    "recorded_at": f"{day}T18:01:00+08:00",
                    "kickoff_at": f"{day}T20:00:00+08:00",
                    "market_quality_gate": {"passed": True},
                    "final_probabilities": candidate,
                    "lightweight_adjustment_audit": {
                        "entries": [{"stage": stage, "before": baseline, "candidate": candidate}],
                    },
                },
            }
        return archive

    def test_build_lightweight_prediction_result_from_snapshot(self):
        result = self._result()

        self.assertEqual(result["league_code"], "championship")
        self.assertEqual(result["league_name"], "英冠")
        self.assertEqual(result["storage_mode"], "runtime_only")
        self.assertEqual(result["prediction"], "主胜")
        self.assertTrue(result["over_under"]["available"])
        self.assertEqual(result["over_under"]["line_source"], "snapshot_final")
        self.assertEqual(result["external_match_id"], "1309999")
        self.assertEqual(result["score_projection_status"], "complete")
        self.assertEqual(result["top_scores"],
                         [list(item) for item in result["score_projection"]["global_top3"]])
        self.assertTrue(all(0 < item[1] < 1 for item in result["top_scores"]))
        self.assertIn("轻量模式", result["retrieved_memory_explanation"])
        self.assertIn("home_win", result["final_probabilities"])
        self.assertTrue(result["market_quality_gate"]["passed"])
        raw = [1 / odd for odd in (1.76, 3.55, 4.20)]
        for key, value in zip(("home_win", "draw", "away_win"), raw):
            self.assertAlmostEqual(result["final_probabilities"][key], value / sum(raw))
        audit = result["lightweight_adjustment_audit"]
        self.assertEqual(audit["cutoff_exclusive"], "2026-05-12")
        self.assertEqual(audit["final"], result["final_probabilities"])
        self.assertEqual([entry["stage"] for entry in audit["entries"]],
                         ["handicap", "squad", "value_divergence"])
        for entry in audit["entries"]:
            self.assertFalse(entry["accepted"])
            self.assertFalse(entry["validation"]["enabled"])
            self.assertEqual(entry["after"], entry["before"])

    def test_score_fit_failure_is_visible_without_template_fallback(self):
        snapshot = self._snapshot()
        with patch("domain.lightweight_score_projection.project_lightweight_scores",
                   side_effect=ValueError("score_totals_fit_failed")) as fit:
            result = self._result(snapshot)
        fit.assert_called_once()
        self.assertEqual(result["score_projection_status"], "unavailable")
        self.assertEqual(result["top_scores"], [])
        self.assertEqual(result["predicted_scores"], [])
        self.assertEqual(result["score_protection"], {})
        self.assertEqual(result["score_projection"]["error"], "score_totals_fit_failed")
        self.assertIn("home_win", result["final_probabilities"])

    def test_missing_or_blocked_market_prevents_prediction(self):
        for market in ("欧赔", "亚值", "大小球"):
            for mode in ("missing", "blocked"):
                with self.subTest(market=market, mode=mode):
                    snapshot = self._snapshot()
                    if mode == "missing":
                        del snapshot[market]
                    else:
                        snapshot[market]["final"]["blocked"] = True
                    result = self._result(snapshot)
                    self.assertFalse(result["market_quality_gate"]["passed"])
                    self.assertEqual(result["market_quality_gate"]["missing_markets"], [market])
                    self.assertTrue(result["prediction_blocked"])
                    self.assertEqual(result["predicted_winner"], "blocked")
                    self.assertEqual(result["prediction"], "数据不完整")
                    self.assertEqual(result["final_probabilities"], {})
                    self.assertEqual(result["top_scores"], [])
                    self.assertFalse(result["over_under"]["available"])
                    self.assertEqual(result["recommended_market"], "")
                    self.assertEqual(result["staking"]["recommended"], {})

    def test_unvalidated_direction_shifts_are_shadow_candidates(self):
        snapshot = self._snapshot()
        snapshot.update(confirmed_lineup(away_injury_count=3))
        result = self._result(snapshot)
        audit = result["lightweight_adjustment_audit"]
        entries = {entry["stage"]: entry for entry in audit["entries"]}
        baseline = audit["baseline"]
        self.assertGreater(entries["handicap"]["candidate"]["home_win"], baseline["home_win"])
        self.assertGreater(entries["squad"]["candidate"]["home_win"], baseline["home_win"])
        self.assertGreater(entries["value_divergence"]["candidate"]["draw"], baseline["draw"])
        self.assertTrue(result["squad_context"]["lineup_quality"]["allowed"])
        for entry in entries.values():
            self.assertFalse(entry["accepted"])
            self.assertEqual(entry["reason"], "insufficient_certified_evidence")
            self.assertEqual(entry["after"], entry["before"])
        for key, value in baseline.items():
            self.assertAlmostEqual(result["final_probabilities"][key], value)

    def test_each_stage_enabled_only_with_improving_frozen_prior_windows(self):
        snapshot = self._snapshot()
        snapshot.update(confirmed_lineup(away_injury_count=3))
        for stage in ("handicap", "squad", "value_divergence"):
            with self.subTest(stage=stage):
                result = self._result(snapshot, self._archive(stage))
                entries = {entry["stage"]: entry
                           for entry in result["lightweight_adjustment_audit"]["entries"]}
                entry = entries[stage]
                validation = entry["validation"]
                self.assertTrue(validation["enabled"])
                self.assertEqual(validation["sample_count"], 30)
                self.assertEqual(validation["reason"], "certified_expanding_daily_improvement")
                for window in ("train", "holdout"):
                    self.assertGreaterEqual(validation[window]["sample_count"], 10)
                    self.assertLess(validation[window]["nll_delta"], 0)
                    self.assertLess(validation[window]["brier_delta"], 0)
                self.assertTrue(entry["accepted"])
                self.assertNotEqual(entry["after"], entry["before"])
                for other_stage, other in entries.items():
                    if other_stage != stage:
                        self.assertFalse(other["validation"]["enabled"])
                        self.assertFalse(other["accepted"])

    def test_sample_and_day_thresholds_keep_stages_shadow(self):
        for stage in ("handicap", "squad", "value_divergence"):
            for count, days in ((29, 3), (30, 2)):
                with self.subTest(stage=stage, count=count, days=days):
                    result = self._result(archive=self._archive(stage, count, days))
                    entry = next(entry for entry in result["lightweight_adjustment_audit"]["entries"]
                                 if entry["stage"] == stage)
                    self.assertEqual(entry["validation"]["sample_count"], count)
                    self.assertFalse(entry["validation"]["enabled"])
                    self.assertFalse(entry["accepted"])
                    self.assertEqual(entry["reason"], "insufficient_certified_evidence")

    def test_training_or_holdout_regression_keeps_stages_shadow(self):
        for stage in ("handicap", "squad", "value_divergence"):
            for window in ("train", "holdout"):
                with self.subTest(stage=stage, window=window):
                    archive = self._archive(stage)
                    for record in archive.values():
                        is_train = record["match_date"] == "2026-05-08"
                        if is_train == (window == "train"):
                            record["prematch_prediction"]["lightweight_adjustment_audit"]["entries"][0][
                                "candidate"] = {"home_win": 0.1, "draw": 0.4, "away_win": 0.5}
                    result = self._result(archive=archive)
                    entry = next(entry for entry in result["lightweight_adjustment_audit"]["entries"]
                                 if entry["stage"] == stage)
                    self.assertGreater(entry["validation"][window]["nll_delta"], 0)
                    self.assertGreater(entry["validation"][window]["brier_delta"], 0)
                    self.assertFalse(entry["validation"]["enabled"])
                    self.assertFalse(entry["accepted"])
                    self.assertEqual(entry["reason"], "no_stable_baseline_improvement")

    def test_wrong_league_same_day_postkickoff_and_replay_evidence_cannot_enable(self):
        for stage in ("handicap", "squad", "value_divergence"):
            for invalid in ("wrong_league", "same_day", "postkickoff", "replay"):
                with self.subTest(stage=stage, invalid=invalid):
                    archive = self._archive(stage)
                    for record in archive.values():
                        version = record["prematch_prediction"]
                        if invalid == "wrong_league":
                            record["league"] = "serie_a"
                        elif invalid == "same_day":
                            record["match_date"] = "2026-05-12"
                            for key in ("generated_at", "recorded_at", "kickoff_at"):
                                version[key] = "2026-05-12" + version[key][10:]
                        elif invalid == "postkickoff":
                            version["recorded_at"] = record["match_date"] + "T20:01:00+08:00"
                        else:
                            record["full_prediction"] = deepcopy(version)
                            del record["prematch_prediction"]
                    result = self._result(archive=archive)
                    for entry in result["lightweight_adjustment_audit"]["entries"]:
                        self.assertFalse(entry["validation"]["enabled"])
                        self.assertFalse(entry["accepted"])
                    for key, value in result["lightweight_adjustment_audit"]["baseline"].items():
                        self.assertAlmostEqual(result["final_probabilities"][key], value)

    def test_pick_top_scores_prefers_stronger_margin_for_deep_home_favorite(self):
        scores = _pick_top_scores(
            "主胜",
            probabilities={"home_win": 0.61, "draw": 0.22, "away_win": 0.17},
            handicap_value=-1.0,
            home_water=1.82,
            away_water=2.02,
            ou_line=3.0,
            over_prob=0.57,
            under_prob=0.43,
        )
        self.assertIn(scores[0][0], {"2-0", "3-1", "3-0"})
        self.assertNotEqual([item[0] for item in scores], ["1-0", "2-0", "2-1"])

    def test_pick_top_scores_prefers_narrow_away_win_for_low_total(self):
        scores = _pick_top_scores(
            "客胜",
            probabilities={"home_win": 0.24, "draw": 0.27, "away_win": 0.49},
            handicap_value=0.5,
            home_water=2.08,
            away_water=1.84,
            ou_line=2.25,
            over_prob=0.45,
            under_prob=0.55,
        )
        self.assertIn(scores[0][0], {"0-1", "0-2"})
        self.assertIn(scores[1][0], {"0-2", "1-2", "1-1"})

    def test_pick_top_scores_prefers_draw_templates_when_prediction_is_draw(self):
        scores = _pick_top_scores(
            "平局",
            probabilities={"home_win": 0.29, "draw": 0.39, "away_win": 0.32},
            handicap_value=0.0,
            home_water=1.95,
            away_water=1.95,
            ou_line=2.0,
            over_prob=0.44,
            under_prob=0.56,
        )
        self.assertIn(scores[0][0], {"0-0", "1-1"})
        self.assertTrue(all(score in {"0-0", "1-1", "1-0", "0-1", "2-0", "0-2", "2-2"} for score, _ in scores))

    def test_apply_handicap_adjustment_reduces_shallow_home_bias_with_risk_signals(self):
        adjusted = _apply_handicap_adjustment(
            {"home_win": 0.46, "draw": 0.29, "away_win": 0.25},
            -0.25,
            2.06,
            1.84,
            risk_summary={"factors": ["欧赔走弱主队，防平或客队不败", "平赔偏低，需保留平局容错"]},
        )
        self.assertLess(adjusted["home_win"], 0.46)
        self.assertGreater(adjusted["draw"], 0.29)
        self.assertGreater(adjusted["away_win"], 0.25)

    def test_pick_top_scores_rebalances_fragile_home_in_lightweight_mode(self):
        scores, diag = _pick_top_scores(
            "主胜",
            probabilities={"home_win": 0.45, "draw": 0.31, "away_win": 0.24},
            handicap_value=-0.25,
            home_water=2.04,
            away_water=1.84,
            ou_line=2.75,
            over_prob=0.52,
            under_prob=0.48,
            risk_summary={"factors": ["欧赔走弱主队，防平或客队不败", "平赔偏低，需保留平局容错"]},
            include_diag=True,
        )
        self.assertIn("lightweight-fragile-home-template-rebalance", diag["signals"])
        self.assertNotEqual(scores[0][0], "1-0")
        self.assertTrue(any(score in {"2-1", "1-1"} for score, _ in scores[:2]))


class LightweightSquadInjuryTest(unittest.TestCase):
    """轻量链消费 okooo 阵容页逐球员伤停（缺阵身价份额优先，无名单退回人数逻辑）。"""

    def _lineup(self, **overrides):
        return confirmed_lineup(**overrides)

    def test_found_without_confirmed_fresh_matching_evidence_has_no_shift(self):
        cases = [
            ({"confirmed": False}, "unverified_lineup"),
            ({"confirmed": False, "lineup_type": "predicted"}, "predicted_lineup"),
            ({"captured_at": None}, "missing_or_invalid_lineup_time"),
            ({"captured_at": "2026-05-11T19:00:00+08:00"}, "stale_lineup"),
            ({"captured_at": "2026-05-12T02:01:00+08:00"}, "future_lineup"),
            ({"match_id": "other-match"}, "lineup_match_mismatch"),
        ]
        for overrides, reason in cases:
            with self.subTest(reason=reason):
                ctx = _build_squad_context(self._lineup(away_injury_count=3, **overrides))
                self.assertTrue(ctx["available"])
                self.assertFalse(ctx["lineup_quality"]["allowed"])
                self.assertEqual(ctx["lineup_quality"]["reason"], reason)
                self.assertEqual(ctx["shift"], 0.0)

    def test_confirmed_lineup_freshness_boundary_allows_candidate_shift(self):
        for captured_at in ("2026-05-11T20:00:00+08:00", "2026-05-12T02:00:00+08:00"):
            with self.subTest(captured_at=captured_at):
                ctx = _build_squad_context(self._lineup(
                    away_injury_count=3, captured_at=captured_at,
                ))
                self.assertTrue(ctx["lineup_quality"]["allowed"])
                self.assertAlmostEqual(ctx["shift"], 0.02)

    def test_missing_lineup_has_no_candidate_shift(self):
        ctx = _build_squad_context({})
        self.assertFalse(ctx["available"])
        self.assertFalse(ctx["lineup_quality"]["allowed"])
        self.assertEqual(ctx["shift"], 0.0)

    def test_player_injury_value_share_favors_home_when_away_loses_star(self):
        ctx = _build_squad_context(self._lineup(
            away_injuries=[{"name": "客队核心", "value_wan": 6000, "status": "injured"}],
        ))
        self.assertTrue(ctx["available"])
        self.assertTrue(ctx["lineup_quality"]["allowed"])
        self.assertGreater(ctx["shift"], 0.0)  # 客队缺高价核心 → 利好主队
        self.assertAlmostEqual(ctx["away_injury_value_share"], 0.2, places=3)
        self.assertEqual(ctx["home_injury_value_share"], 0.0)
        self.assertTrue(any("身价缺阵" in f or "实力损失" in f for f in ctx["factors"]))

    def test_player_injury_doubtful_excluded(self):
        ctx = _build_squad_context(self._lineup(
            away_injuries=[{"name": "疑似出场", "value_wan": 6000, "status": "doubtful"}],
        ))
        # 疑似出场不计整场缺阵 → 未计入身价份额，无人数信号 → 该通道 shift 归零。
        self.assertEqual(ctx["away_injury_value_share"], 0.0)
        self.assertEqual(ctx["away_injury_counted"], 0)

    def test_player_injuries_take_priority_over_count(self):
        # 有逐球员名单时不再退回人数差逻辑：客队人数多但主队缺高价 → 应利好客队。
        ctx = _build_squad_context(self._lineup(
            home_injury_count=1, away_injury_count=3,
            home_injuries=[{"name": "主队核心", "value_wan": 9000, "status": "injured"}],
            away_injuries=[
                {"name": "客替补甲", "value_wan": 500, "status": "injured"},
                {"name": "客替补乙", "value_wan": 400, "status": "suspended"},
                {"name": "客替补丙", "value_wan": 300, "status": "injured"},
            ],
        ))
        self.assertLess(ctx["shift"], 0.0)  # 主队实力损失更重 → 利好客队
        self.assertGreater(ctx["home_injury_value_share"], ctx["away_injury_value_share"])

    def test_falls_back_to_count_logic_without_player_lists(self):
        ctx = _build_squad_context(self._lineup(home_injury_count=0, away_injury_count=3))
        self.assertGreater(ctx["shift"], 0.0)  # 客队伤停人数多 → 利好主队（原有零回归逻辑）
        self.assertNotIn("home_injury_value_share", ctx)

    def test_no_squad_value_falls_back_to_count(self):
        # 逐球员名单在但缺全队身价分母：不能算份额，退回人数逻辑（不静默丢弃信号）。
        ctx = _build_squad_context(self._lineup(
            home_squad_value_wan=None, away_squad_value_wan=None,
            home_injury_count=0, away_injury_count=2,
            away_injuries=[{"name": "某人", "value_wan": 1000, "status": "injured"}],
        ))
        self.assertNotIn("away_injury_value_share", ctx)
        self.assertGreater(ctx["shift"], 0.0)


if __name__ == "__main__":
    unittest.main()
