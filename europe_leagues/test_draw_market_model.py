"""Formal draw service: causal isolation, quote comparability, budget and output contracts."""

from copy import deepcopy
from datetime import date, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from domain.adjustment_ledger import AdjustmentLedger
from domain.actuarial_calibration import actuarial_display
from domain.draw_market_model import (VERSION, KEYS, DrawMarketModel,
                                      candidate, features, pattern)
from domain.prospective_validation import fingerprint


class TestDrawMarketModel(unittest.TestCase):
    def snapshot(self):
        asian = {"home_water": 1.8, "away_water": 2.0, "handicap_value": 0,
                 "format": "decimal"}
        total = {"over": 2., "under": 1.8, "line": 2.25, "format": "decimal"}
        euro = {"home": 2.6, "draw": 3.2, "away": 2.9}
        return {
            "match_id": "1234567",
            "欧赔": {"initial": euro, "final": euro,
                     "companies": [{"company": str(i), "initial": dict(euro),
                                    "final": {**euro, "draw": 3.1}} for i in range(4)]},
            "亚值": {"initial": asian, "final": asian,
                     "companies": [{"company": str(i), "initial": dict(asian),
                                    "final": {**asian, "home_water": 2.0}} for i in range(4)]},
            "大小球": {"initial": total, "final": total,
                       "companies": [{"company": str(i), "initial": dict(total),
                                      "final": dict(total)} for i in range(4)]},
        }

    def rows(self):
        rows = []
        for i in range(80):
            snapshot = self.snapshot()
            if i % 3:
                snapshot["大小球"]["final"] = {**snapshot["大小球"]["final"], "line": 3.}
                snapshot["欧赔"]["final"] = {"home": 1.6, "draw": 4., "away": 6.}
            market, values, _ = features(snapshot)
            rows.append({"id": str(i), "league": "la_liga",
                         "date": (date(2026, 8, 1)+timedelta(days=i//2)).isoformat(),
                         "features": values, "market": market, "y": 1 if i % 3 == 0 else 0})
        return rows

    def install(self, base):
        rows = self.rows()
        config = base/"config"
        config.mkdir()
        data = {"schema": VERSION, "available_from": "2026-10-28", "rows": rows,
                "rows_sha256": fingerprint(rows)}
        policy = {"enabled": True, "available_from": "2026-10-28",
                  "leagues": ["la_liga", "ligue_1"], "adjustment_leagues": ["la_liga"],
                  "training_sha256": data["rows_sha256"]}
        (config/"draw_market_training_2026-27.json").write_text(json.dumps(data))
        (config/"draw_market_model.json").write_text(json.dumps(policy))
        return policy, data

    def test_features_preserve_source_and_pair_same_company(self):
        snapshot = self.snapshot()
        before = deepcopy(snapshot)
        _, f, audit = features(snapshot)
        self.assertEqual(snapshot, before)
        self.assertAlmostEqual(f["favorite_water_change"], .2)
        self.assertGreater(f["paired_draw_change"], 0)
        self.assertEqual(audit["same_line_water_n"], 4)
        snapshot["亚值"]["companies"] *= 2
        self.assertEqual(features(snapshot)[2]["same_line_water_n"], 4)

    def test_features_do_not_compare_changed_lines_or_sign_crossings(self):
        snapshot = self.snapshot()
        for row in snapshot["亚值"]["companies"]:
            row["initial"]["handicap_value"] = -.25
            row["final"]["handicap_value"] = .25
        _, f, audit = features(snapshot)
        self.assertIsNone(f["favorite_water_change"])
        self.assertIsNone(f["handicap_retreat"])
        self.assertEqual(audit["paired_asian_line_n"], 0)
        for row in snapshot["亚值"]["companies"]:
            row["final"]["handicap_value"] = -.5
        self.assertIsNone(features(snapshot)[1]["favorite_water_change"])

    def test_unknown_format_and_insufficient_company_panel_stay_missing(self):
        snapshot = self.snapshot()
        for row in snapshot["亚值"]["companies"]:
            row["initial"].pop("format")
        self.assertIsNone(features(snapshot)[1]["favorite_water_change"])
        snapshot = self.snapshot()
        snapshot["亚值"]["companies"] = snapshot["亚值"]["companies"][:2]
        self.assertIsNone(features(snapshot)[1]["favorite_water_change"])

    def test_missing_three_markets_block_features(self):
        for key in ("欧赔", "亚值", "大小球"):
            snapshot = self.snapshot()
            snapshot.pop(key)
            with self.assertRaises(ValueError):
                features(snapshot)

    def test_candidate_excludes_same_day_future_and_other_league_labels(self):
        rows = self.rows()
        values = rows[0]["features"]
        kwargs = dict(league="la_liga", cutoff="2026-09-01", values=values,
                      baseline=[.40, .30, .30])
        before = candidate(rows, **kwargs)
        poisoned = deepcopy(rows)
        for row in poisoned:
            if row["date"] >= kwargs["cutoff"]:
                row.update(y=0, features=dict.fromkeys(KEYS, 999.))
        poisoned.extend({**row, "league": "ligue_1", "y": 0} for row in rows)
        self.assertEqual(before, candidate(poisoned, **kwargs))
        self.assertLess(before[1]["training_max_date"], kwargs["cutoff"])
        self.assertFalse(before[1]["artifact"]["class_weighting"])

    def test_candidate_budget_and_three_way_draw_rank_control_flip(self):
        rows = self.rows()
        p, diag = candidate(rows, league="la_liga", cutoff="2026-10-28",
                            values=rows[0]["features"], baseline=[.40, .30, .30])
        self.assertTrue(diag["allow_flip"])
        ledger = AdjustmentLedger(dict(zip(("home_win", "draw", "away_win"), [.40,.30,.30])))
        after, entry = ledger.apply(stage="draw_market_model",
                                    candidate=dict(zip(after_keys := ("home_win", "draw", "away_win"), p)),
                                    source_group="draw_market_model", allow_flip=diag["allow_flip"])
        self.assertLessEqual(ledger.migration_used, .10+1e-10)
        self.assertEqual(max(after_keys, key=after.__getitem__), entry["top_after"])
        self.assertAlmostEqual(after["home_win"]/after["away_win"], 4/3)

    def test_pattern_gate_requires_three_prior_errors_rate(self):
        rows = self.rows()
        for row in rows:
            row["y"] = max(range(3), key=row["market"].__getitem__)
        # Retain both classes, but only in a different pattern bucket.
        for row in rows[1::3]:
            row["y"] = 1
        _, diag = candidate(rows, league="la_liga", cutoff="2026-10-28",
                            values=rows[0]["features"], baseline=[.4,.3,.3])
        self.assertFalse(diag["adjustment_eligible"])
        self.assertEqual(diag["pattern_miss_rate"], 0)

    def test_budget_projection_cannot_change_draw_request_into_other_side(self):
        ledger = AdjustmentLedger({"home_win": .40, "draw": .22, "away_win": .38})
        before = dict(ledger.current)
        _, entry = ledger.apply(stage="draw_market_model",
                                candidate={"home_win": .10, "draw": .46, "away_win": .44},
                                source_group="draw_market_model", allow_flip=True,
                                allowed_flip_target="draw")
        self.assertFalse(entry["accepted"])
        self.assertEqual(entry["reason"], "budget_projected_flip_not_authorized")
        self.assertEqual(ledger.current, before)

    def test_service_formally_applies_and_cache_never_reuses_changed_inputs(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            self.install(base)
            model = DrawMarketModel(base)
            with patch("domain.prediction_evidence.certified_evaluation_entries", return_value=([], {})):
                kwargs = dict(league="la_liga", cutoff="2026-10-28",
                              snapshot=self.snapshot(), baseline=[.4,.3,.3])
                p, diag = model.candidate(**kwargs)
                self.assertIsNotNone(p)
                self.assertEqual(diag["status"], "formal_monitored")
                kwargs["baseline"] = [.3,.3,.4]
                other, _ = model.candidate(**kwargs)
                self.assertNotEqual(p, other)

    def test_service_blocks_before_availability_disabled_and_identity_conflicts(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            policy, _ = self.install(base)
            model = DrawMarketModel(base)
            kwargs = dict(league="la_liga", cutoff="2026-10-27",
                          snapshot=self.snapshot(), baseline=[.4,.3,.3])
            self.assertEqual(model.candidate(**kwargs)[1]["reason"], "before_model_availability")
            kwargs["cutoff"] = "2026-10-28"
            kwargs["snapshot"]["match_date"] = "2026-10-29"
            self.assertEqual(model.candidate(**kwargs)[1]["reason"], "market_date_mismatch")
            policy["enabled"] = False
            (base/"config/draw_market_model.json").write_text(json.dumps(policy))
            self.assertEqual(model.candidate(**kwargs)[1]["reason"], "disabled_by_policy")

    def test_service_rejects_training_tampering(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            _, data = self.install(base)
            data["rows"][0]["y"] = 0
            (base/"config/draw_market_training_2026-27.json").write_text(json.dumps(data))
            p, diag = DrawMarketModel(base).candidate(
                league="la_liga", cutoff="2026-10-28", snapshot=self.snapshot(), baseline=[.4,.3,.3])
            self.assertIsNone(p)
            self.assertEqual(diag["reason"], "training_integrity_mismatch")

    @patch("domain.publication.delivery_prediction",
           side_effect=lambda value, **_kw: {**value, "prediction_blocked": False})
    def test_formal_display_both_cards_html_and_frozen_archive(self, delivery):
        from result_manager import ResultManager
        from scripts.build_league_daily_html import render_card
        from feishu_enhanced_cards import FeishuEnhancedCardBuilder
        from feishu_card_sender import FeishuCardBuilder
        model = {"version": VERSION, "available": True, "draw_probability": .52,
                 "applied": True, "advice": "防平兼顾冷负", "important_note": "正式启用实验模型"}
        prediction = {
            "home_team": "主队", "away_team": "客队", "match_date": "2026-10-29",
            "match_time": "03:00", "prediction": "平局", "confidence": .4,
            "final_probabilities": {"home_win": .3, "draw": .4, "away_win": .3},
            "all_probabilities": {"主胜": .3, "平局": .4, "客胜": .3},
            "top_scores": [["1-1", .1]], "over_under": {"line": 2.5},
            "draw_market_model": model}
        self.assertIn("独立平局模型：52.0%", actuarial_display(prediction))
        self.assertIn("独立平局模型", render_card("la_liga", prediction, "03:00", None))
        for builder, method in ((FeishuEnhancedCardBuilder, "build_enhanced_prediction_card"),
                                (FeishuCardBuilder, "build_prediction_card")):
            card = getattr(builder, method)(match_date="2026-10-29", league_name="西甲", matches=[prediction])
            self.assertIn("独立平局模型", json.dumps(card, ensure_ascii=False))
        fallback = deepcopy(prediction)
        fallback["draw_market_model"].update(
            version="formal_draw_joint_v2", selected_model=VERSION,
            selected_draw_probability=.36, joint_applied=False)
        for text in (actuarial_display(fallback), render_card("la_liga", fallback, "03:00", None)):
            self.assertIn("独立平局模型：52.0%（未调整综合概率）", text)
            self.assertIn("原盘口平局模型：36.0%（已调整综合概率）", text)
        for builder, method in ((FeishuEnhancedCardBuilder, "build_enhanced_prediction_card"),
                                (FeishuCardBuilder, "build_prediction_card")):
            card = getattr(builder, method)(match_date="2026-10-29", league_name="西甲", matches=[fallback])
            self.assertIn("原盘口平局模型：36.0%（已调整综合概率）", json.dumps(card, ensure_ascii=False))
        frozen = ResultManager._prediction_version_snapshot(prediction)
        self.assertEqual(frozen["draw_market_model"], model)
        prediction["draw_market_model"]["draw_probability"] = .9
        self.assertEqual(frozen["draw_market_model"]["draw_probability"], .52)
        self.assertEqual(delivery.call_count, 6)


if __name__ == "__main__":
    unittest.main()
