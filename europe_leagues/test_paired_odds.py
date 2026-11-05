"""Prior-day exact prices and immutable delivery regression."""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain import paired_odds as paired
from domain import paired_odds_trial as overlay
from domain import paired_asian as asian
from domain import league_trial_delivery as trial
from domain.prediction_evidence import BEIJING
from storage._jsonio import atomic_write_json
from storage import frozen_inputs
import test_league_totals_water as fixtures
from scripts.refresh_paired_odds import build, refresh


def snapshot(date="2026-11-05", captured="2026-11-05T10:00:00+08:00"):
    price = {"home": 1.44, "draw": 3.5, "away": 5.0}
    return {"match_id": "future", "match_date": date, "captured_at": captured,
            "欧赔": {"final": price, "companies": [{"company": "A", "final": price}]},
            "亚值": {"final": {"handicap_value": -.75, "home_water": .9,
                               "away_water": .9, "format": "hong_kong"}},
            "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"},
                      "companies": [{"company": "A", "final":
                          {"line": 2.5, "over": 1.9, "under": 1.9, "format": "decimal"}}]}}


def history():
    rows = []
    for i in range(100):
        day = (datetime(2026, 1, 1, tzinfo=BEIJING) + timedelta(days=i)).date().isoformat()
        pair = i % 5 < 2
        rows.append({"match_id": str(i), "league": "premier_league", "date": day,
                     "captured_at": day + "T10:00:00+08:00", "kickoff_at": day + "T20:00:00+08:00",
                     "result_available_at": day + "T23:00:00+08:00", "three_markets": True,
                     "actual": "away" if pair else "home",
                     "quotes": [{"company": "A", "prices": ["1.44" if pair else "1.45", "3.50", "5.00"]}]})
    return {"schema": paired.SCHEMA, "policy": paired.POLICY, "rows": rows}


def movement_snapshot():
    market = snapshot()
    market["欧赔"]["companies"][0]["initial"] = {"home": 1.60, "draw": 3.5, "away": 5.0}
    market["亚值"]["companies"] = [{
        "company": "A",
        "initial": {"handicap_value": -.75, "home_water": .9, "away_water": .9, "format": "hong_kong"},
        "final": {"handicap_value": -1.25, "home_water": 1.05, "away_water": .8, "format": "hong_kong"},
    }]
    market["亚值"]["final"] = deepcopy(market["亚值"]["companies"][0]["final"])
    return market


class TestPairedAsianMovement(unittest.TestCase):
    def test_deepen_high_water_is_risk_not_probability_migration(self):
        p = dict(zip(paired.KEYS, (.65, .2, .15)))
        after, diagnostic = paired.candidate(p, movement_snapshot(), "premier_league",
                                            "2026-11-05", "2026-11-05T11:00+08:00", {"rows": []})
        self.assertEqual(after, p)
        risk = diagnostic["asian_movement"]
        self.assertTrue(risk["applied_to_risk"])
        self.assertFalse(risk["probability_adjustment"])
        item = risk["comparisons"][0]
        self.assertEqual(item["signal"], "deepen_shorten_high_water")
        self.assertEqual(item["upper_water_change"], "rise")
        self.assertEqual(item["history_matches"], 0)
        self.assertIn("小胜不穿盘", item["message"])

    def test_away_upper_and_lower_quoted_side_use_actual_upper_euro(self):
        market = movement_snapshot()
        market["欧赔"]["companies"][0] = {
            "company": "A", "initial": {"home": 3.35, "draw": 3.5, "away": 1.9},
            "final": {"home": 3.55, "draw": 3.5, "away": 1.8}}
        market["亚值"]["companies"][0].update(
            initial={"handicap_value": .25, "home_water": .9, "away_water": .9},
            final={"handicap_value": .5, "home_water": .8, "away_water": 1.1})
        item = asian.assess(market, [])["comparisons"][0]
        self.assertEqual(item["orientation"], "lower")
        self.assertEqual(item["upper_side"], "away")
        self.assertEqual(item["upper_euro_change"], "shorten")
        self.assertEqual(item["upper_line_change"], "deepen")
        self.assertEqual(item["signal"], "deepen_shorten_high_water")
        result = asian.history_observations(market, [1, 1])["observations"][0]
        self.assertEqual(result["lower_settlement"], "full_win")
        self.assertEqual(result["upper_settlement"], "full_loss")

    def test_known_aliases_join_but_foreign_company_and_conflicts_do_not(self):
        market = movement_snapshot()
        market["欧赔"]["companies"][0]["company"] = "b365"
        market["亚值"]["companies"][0]["company"] = "Bet365"
        self.assertEqual(asian.observations(market)["observations"][0]["company"], "Bet365")
        market["亚值"]["companies"][0]["company"] = "B"
        self.assertEqual(asian.observations(market)["observations"], [])
        market = movement_snapshot()
        market["亚值"]["companies"].append(deepcopy(market["亚值"]["companies"][0]))
        market["亚值"]["companies"][1]["final"]["handicap_value"] = -.5
        self.assertEqual(asian.observations(market)["observations"], [])

    def test_raw_sign_text_conflict_and_favorite_receiving_never_flip(self):
        market = movement_snapshot()
        market["亚值"]["companies"][0]["_matched_line"] = "A 0.90受让半/一0.90 1.05受让一/球半0.80"
        self.assertEqual(asian.observations(market)["observations"], [])
        market = movement_snapshot()
        market["亚值"]["companies"][0]["final"]["handicap_value"] = 1.25
        item = asian.assess(market, [])["comparisons"][0]
        self.assertEqual(item["signal"], "direction_review_required")
        self.assertEqual(item["quoted_handicap"], 1.25)
        self.assertNotIn("upper_settlements", item)

    def test_zero_missing_initial_and_sign_crossing_do_not_create_movement(self):
        for line, missing, initial in ((0., False, -.75), (-1.25, True, -.75), (-1.25, False, .75)):
            market = movement_snapshot()
            market["亚值"]["companies"][0]["final"]["handicap_value"] = line
            market["亚值"]["companies"][0]["initial"]["handicap_value"] = initial
            if missing:
                market["欧赔"]["companies"][0].pop("initial")
            result = asian.assess(market, [])
            self.assertFalse(result["applied_to_risk"])
            self.assertEqual(result["comparisons"][0]["signal"], "movement_unavailable")

    def test_all_quarter_line_settlements_and_inverse(self):
        for score, line, expected in (
            (0, .25, "half_win"), (0, -.25, "half_loss"),
            (1, -.75, "half_win"), (1, -1.25, "half_loss"),
            (1, -1, "push"), (-1, 1.25, "half_win"),
            (2, -1.5, "full_win"), (1, -1.5, "full_loss")):
            self.assertEqual(asian.settlement(score, line), expected)
            inverse = dict(zip(asian.SETTLEMENTS, reversed(asian.SETTLEMENTS)))
            self.assertEqual(asian.settlement(-score, -line), inverse[expected])

    def test_only_qualified_same_company_line_movement_history_counts(self):
        market = movement_snapshot()
        row = history()["rows"][0] | {
            "asian_movement": asian.history_observations(market, [2, 1])}
        # One-goal win loses half at -1.25; two repeated quoted sides are one event.
        row["asian_movement"]["observations"] *= 2
        wrong_company = deepcopy(row) | {"match_id": "foreign_company"}
        wrong_company["asian_movement"]["observations"][0]["company"] = "B"
        wrong_company["asian_movement"]["observations"][1]["company"] = "B"
        invalid = [
            row | {"match_id": "same_day", "date": "2026-11-05"},
            row | {"match_id": "wrong_league", "league": "la_liga"},
            row | {"match_id": "postmatch", "captured_at": row["kickoff_at"]},
            row | {"match_id": "future_result", "result_available_at": "2026-11-06T01:00+08:00"},
            row | {"match_id": "no_three", "three_markets": False},
            row | {"match_id": "unenriched", "asian_movement": {}}, wrong_company]
        _, diagnostic = paired.candidate(dict(zip(paired.KEYS, (.65, .2, .15))), market,
                                         "premier_league", "2026-11-05",
                                         "2026-11-05T11:00+08:00", {"rows": [row, *invalid]})
        comparison = diagnostic["asian_movement"]["comparisons"][0]
        self.assertEqual(comparison["history_matches"], 1)
        self.assertEqual(comparison["exact_price_matches"], 1)
        self.assertEqual(comparison["upper_settlements"]["half_loss"], 1)
        self.assertEqual(comparison["lower_settlements"]["half_win"], 1)
        self.assertFalse(comparison["weight_eligible"])

    def test_missing_or_bad_history_still_displays_current_risk(self):
        with TemporaryDirectory() as directory:
            atomic_write_json(Path(directory) / paired.DATA, {"schema": "broken"})
            _, diagnostic = paired.evaluate(directory, dict(zip(paired.KEYS, (.65, .2, .15))),
                movement_snapshot(), "premier_league", "2026-11-05", "2026-11-05T11:00+08:00")
            self.assertEqual(diagnostic["reason"], "history_unavailable")
            self.assertTrue(diagnostic["asian_movement"]["applied_to_risk"])

    def test_archive_and_shared_card_include_same_settlements_and_strategy(self):
        from feishu_prediction_layout import paired_odds_lines
        from domain.fourteen_issue_prediction import _render_detailed_analysis
        _, diag = paired.candidate(dict(zip(paired.KEYS, (.65, .2, .15))), movement_snapshot(),
                                  "premier_league", "2026-11-05", "2026-11-05T11:00+08:00", {"rows": []})
        result = {"paired_odds_adjustment": diag}
        report = {"predictions": [{"slot": 1, "mode": "market_trial", "league_name": "英超",
                                   "home_team": "A", "away_team": "B", "result": result}]}
        text = _render_detailed_analysis(report)
        for line in paired_odds_lines(result):
            self.assertIn(line, text)
        self.assertIn("此联动观察未迁移胜平负概率", text)

    def test_formal_public_projection_keeps_display_but_redacts_private_audit(self):
        from domain.publication import public_prediction
        from domain.reporting import PredictionReportService
        from feishu_prediction_layout import paired_odds_lines
        _, diag = paired.candidate(dict(zip(paired.KEYS, (.65, .2, .15))), movement_snapshot(),
                                  "premier_league", "2026-11-05", "2026-11-05T11:00+08:00", {"rows": []})
        source = {
            "home_team": "A", "away_team": "B", "prediction": "主胜", "confidence": .65,
            "prediction_blocked": False, "all_probabilities": {"主胜": .65, "平局": .2, "客胜": .15},
            "over_under": {"available": False},
            "realtime": {"context_applied": {"paired_odds_adjustment": diag}},
        }
        with patch("domain.publication.validate_for_publication"):
            public = public_prediction(source)
            report = PredictionReportService({"premier_league": {"name": "英超"}}).format_report(
                "premier_league", "2026-11-05", [source])
        self.assertNotIn("history_fingerprint", public["paired_odds_adjustment"])
        self.assertNotIn("history_match_ids", public["paired_odds_adjustment"]["asian_movement"]["comparisons"][0])
        self.assertEqual(paired_odds_lines(public), paired_odds_lines(source))
        for line in paired_odds_lines(source):
            self.assertIn(line, report)
        with patch("domain.publication.validate_for_publication"):
            blocked = public_prediction(source | {"prediction_blocked": True})
        self.assertNotIn("paired_odds_adjustment", blocked)


class TestPairedOdds(unittest.TestCase):
    def setUp(self):
        self.p = dict(zip(paired.KEYS, (.6, .2, .2)))
        self.as_of = "2026-11-05T11:00:00+08:00"

    def test_exact_prices_never_round_or_admit_average_rows(self):
        for value in ("1.441", "1.435", "NaN", "Infinity", "1", "2.00", "1.45"):
            self.assertIsNone(paired.exact_price(value, True))
        self.assertEqual(paired.exact_price(1.44, True), "1.44")
        data = snapshot()
        data["欧赔"]["companies"] += [
            {"company": "平均", "final": {"home": 1.66, "draw": 3.5, "away": 5.}},
            {"company": "A", "final": {"home": 1.66, "draw": 3.5, "away": 5.}}]
        self.assertEqual(paired.quotes(data), [])

    def test_rows_exclude_same_day_future_labels_other_league_and_conflicts(self):
        rows = history()["rows"]
        good = rows[0]
        rejected = [
            good | {"match_id": "same_day", "date": "2026-11-05", "kickoff_at": "2026-11-05T01:00+08:00"},
            good | {"match_id": "foreign", "league": "la_liga"},
            good | {"match_id": "late", "captured_at": good["kickoff_at"]},
            good | {"match_id": "unknown", "result_available_at": None},
            good | {"match_id": "future_label", "result_available_at": "2026-11-06T12:00+08:00"},
            good | {"match_id": "incomplete", "three_markets": False},
            good | {"match_id": "conflict"}, good | {"match_id": "conflict", "actual": "home"}]
        selected = paired.eligible_rows({"rows": [good, deepcopy(good), *rejected]},
                                        "premier_league", "2026-11-05", self.as_of, "future")
        self.assertEqual(selected, [good])

    def test_stable_correction_shrinks_caps_and_conserves_probability(self):
        before = deepcopy(history())
        p, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                   self.as_of, before)
        self.assertTrue(diag["applied"])
        self.assertLess(p["home_win"], self.p["home_win"])
        self.assertAlmostEqual(sum(p.values()), 1)
        self.assertLessEqual(sum(abs(p[k]-self.p[k]) for k in p)/2, .02000000001)
        self.assertEqual(diag["comparisons"][0]["pair_matches"], 40)
        self.assertEqual(before, history())

    def test_missing_evidence_and_date_half_reversal_leave_probabilities_unchanged(self):
        for data in ({"rows": []}, history()):
            if len(data["rows"]) == 100:
                for row in data["rows"][50:]:
                    row["actual"] = "home" if row["quotes"][0]["prices"][0] == "1.44" else "away"
            p, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                       self.as_of, data)
            self.assertEqual(p, self.p)
            self.assertFalse(diag["applied"])

    def test_small_samples_apply_directly_with_strong_shrinkage(self):
        data = {"rows": history()["rows"][:10]}
        after, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                       self.as_of, data)
        self.assertTrue(diag["applied"])
        evidence = diag["comparisons"][0]
        self.assertEqual(evidence["pair_matches"], 4)
        self.assertEqual(evidence["control_matches"], 6)
        self.assertEqual(evidence["sample_mode"], "small_sample_shrunk")
        self.assertFalse(evidence["statistical_validation"])
        self.assertLess(after["home_win"], self.p["home_win"])
        self.assertAlmostEqual(sum(after.values()), 1)
        self.assertLessEqual(sum(abs(after[k] - self.p[k]) for k in after) / 2, .00500000001)

    def test_one_pair_and_one_control_are_not_blocked_by_old_thresholds(self):
        rows = history()["rows"]
        after, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                       self.as_of, {"rows": [rows[0], rows[2]]})
        self.assertTrue(diag["applied"])
        self.assertEqual(diag["comparisons"][0]["pair_matches"], 1)
        self.assertEqual(diag["comparisons"][0]["control_matches"], 1)
        self.assertAlmostEqual(diag["comparisons"][0]["shrinkage"], 1 / 81)
        self.assertLess(after["home_win"], self.p["home_win"])

    def test_three_markets_and_capture_time_are_mandatory(self):
        for changed in (snapshot() | {"大小球": {}},
                        snapshot(captured="2026-11-05T12:00:00+08:00")):
            p, diag = paired.candidate(self.p, changed, "premier_league", "2026-11-05",
                                       self.as_of, history())
            self.assertEqual(p, self.p)
            self.assertFalse(diag["applied"])

    def test_many_companies_do_not_inflate_match_denominator(self):
        row = history()["rows"][0]
        row["quotes"] *= 30
        observation = paired.observation(row, 0, "1.44")
        self.assertAlmostEqual(observation["expected"], (1/1.44)/(1/1.44+1/3.5+1/5.))
        p, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                   self.as_of, {"rows": [row]})
        self.assertEqual(diag["comparisons"][0]["pair_matches"], 1)
        self.assertFalse(diag["applied"])

    def row(self, i, market, score):
        home, away = score
        return history()["rows"][i] | {
            "actual": "home" if home > away else "away" if home < away else "draw",
            "quotes": paired.quotes(market),
            "asian_movement": asian.history_observations(market, score)}

    def evaluate(self, pair_score, control_score, extra=()):
        market = movement_snapshot()
        other = deepcopy(market)
        other["亚值"]["companies"][0]["initial"]["handicap_value"] = -1.25
        rows = [self.row(0, market, pair_score), self.row(1, other, control_score), *extra]
        p = dict(zip(paired.KEYS, (.6, .25, .15)))
        after, diag = paired.candidate(p, market, "premier_league", "2026-11-05",
                                       "2026-11-05T11:00+08:00", {"rows": rows})
        return p, after, diag

    def test_lower_half_win_does_not_become_opponent_outright_win(self):
        before, after, diag = self.evaluate([2, 1], [1, 1])
        movement = diag["asian_movement"]
        item = movement["comparisons"][0]
        self.assertEqual(item["lower_settlements"]["half_win"], 1)
        self.assertEqual(item["direction_pair_matches"], 1)
        self.assertEqual(item["direction_control_matches"], 1)
        self.assertTrue(movement["probability_adjustment"])
        self.assertTrue(item["weight_eligible"])
        self.assertGreater(after["home_win"], before["home_win"])
        self.assertAlmostEqual(after["away_win"], before["away_win"])
        self.assertAlmostEqual(sum(after.values()), 1)
        self.assertLessEqual(sum(abs(after[k] - before[k]) for k in after) / 2, .00500000001)

    def test_draw_and_opponent_win_residuals_remain_distinct(self):
        for pair_score, key in (([1, 1], "draw"), ([0, 2], "away_win")):
            before, after, diag = self.evaluate(pair_score, [2, 0])
            self.assertTrue(diag["applied"])
            self.assertLess(after["home_win"], before["home_win"])
            self.assertGreater(after[key], before[key])
            other = "away_win" if key == "draw" else "draw"
            self.assertAlmostEqual(after[other], before[other])

    def test_cross_league_same_day_and_postmatch_cannot_supply_controls(self):
        market = movement_snapshot()
        other = deepcopy(market)
        other["亚值"]["companies"][0]["initial"]["handicap_value"] = -1.25
        pair, control = self.row(0, market, [1, 1]), self.row(1, other, [2, 0])
        bad = [control | {"match_id": "foreign", "league": "la_liga"},
               control | {"match_id": "same_day", "date": "2026-11-05"},
               control | {"match_id": "late", "captured_at": control["kickoff_at"]}]
        before = dict(zip(paired.KEYS, (.6, .25, .15)))
        after, diag = paired.candidate(before, market, "premier_league", "2026-11-05",
                                       "2026-11-05T11:00+08:00", {"rows": [pair, *bad]})
        self.assertEqual(after, before)
        self.assertFalse(diag["asian_movement"]["probability_adjustment"])
        self.assertEqual(diag["asian_movement"]["comparisons"][0]["direction_control_matches"], 0)

    def test_formal_public_output_preserves_requested_and_actual_weight(self):
        from domain.publication import public_prediction
        from feishu_prediction_layout import paired_odds_lines
        before, after, diag = self.evaluate([1, 1], [2, 0])
        source = {"paired_odds_adjustment": diag, "prediction": "主胜",
                  "prediction_blocked": False, "all_probabilities": after}
        with patch("domain.publication.validate_for_publication"):
            public = public_prediction(source)
        self.assertEqual(paired_odds_lines(public), paired_odds_lines(source))
        text = "\n".join(paired_odds_lines(public))
        self.assertIn("欧亚方向残差", text)
        self.assertIn("真实胜平负残差参与综合调权", text)
        self.assertNotIn("此联动观察未迁移", text)

    def test_rejected_ledger_does_not_report_asian_migration_as_applied(self):
        from feishu_prediction_layout import paired_odds_lines
        before, _, diag = self.evaluate([1, 1], [2, 0])
        paired.record_actual(diag, before, accepted=False)
        self.assertFalse(diag["applied"])
        self.assertFalse(diag["asian_movement"]["probability_adjustment"])
        self.assertTrue(diag["asian_movement"]["requested_probability_adjustment"])
        self.assertEqual(diag["delta_pp"], dict.fromkeys(paired.KEYS, 0.))
        text = "\n".join(paired_odds_lines({"paired_odds_adjustment": diag}))
        self.assertIn("此联动观察未迁移", text)
        self.assertNotIn("真实胜平负残差参与综合调权", text)

    def test_control_matches_never_include_matches_quoting_paired_price(self):
        data = history()
        for row in data["rows"]:
            if row["quotes"][0]["prices"][0] == "1.44":
                row["quotes"].append({"company": "B", "prices": ["1.45", "3.50", "5.00"]})
        _, diag = paired.candidate(self.p, snapshot(), "premier_league", "2026-11-05",
                                    self.as_of, data)
        self.assertEqual(diag["comparisons"][0]["control_matches"], 60)

    def test_frozen_history_is_consumed_without_reading_mutable_file(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / paired.DATA
            atomic_write_json(path, history())
            saved = path.read_text()
            frozen = {"record_id": "isolated", "snapshot": {"run_as_of": self.as_of,
                "files": {"paired": {"source_path": str(path), "text": saved}}}}
            frozen_inputs.bind_snapshot(frozen)
            self.addCleanup(frozen_inputs.release_snapshot)
            path.write_text("{}")
            self.assertEqual(paired.load(directory), history())
            self.assertEqual(frozen_inputs.snapshot_state()["gaps"], [])

    def test_missing_or_malformed_history_cannot_change_probabilities(self):
        with TemporaryDirectory() as directory:
            p, diag = paired.evaluate(directory, self.p, snapshot(), "premier_league",
                                       "2026-11-05", self.as_of)
            self.assertEqual(p, self.p)
            self.assertFalse(diag["applied"])
            atomic_write_json(Path(directory) / paired.DATA, {"schema": "unknown"})
            p, diag = paired.evaluate(directory, self.p, snapshot(), "premier_league",
                                       "2026-11-05", self.as_of)
            self.assertEqual(p, self.p)
            self.assertEqual(diag["reason"], "history_unavailable")

    def test_posterior_reports_actual_change_after_ledger_budget(self):
        from types import SimpleNamespace
        from dataclasses import fields
        from domain.inference_posterior import PosteriorInputs, arbitrate_posterior
        class ReachedLiveStage(Exception):
            pass
        captured = {}
        def live(**kwargs):
            captured.update(kwargs)
            raise ReachedLiveStage()
        service = SimpleNamespace(
            base_dir=".", MARKET_TEAM_ATTRIBUTE_ROUTE_LEAGUES=set(),
            postprocess_service=SimpleNamespace(
                build_model_fusion_analysis=lambda *args: {},
                rank_outcomes=lambda p: sorted(p.items(), key=lambda item: -item[1])),
            odds_reference=SimpleNamespace(find_similar_matches=lambda **kwargs: {}),
            apply_live_outcome_adjustment=live)
        values = {field.name: {} for field in fields(PosteriorInputs)}
        realtime = {"context_applied": {}}
        values.update(final_prob=self.p, league_code="premier_league", match_date="2026-11-05",
                      current_odds={"match_id": "future"}, realtime=realtime,
                      league_strategy_policy={"outcome_migration_budget": .01})
        requested = dict(zip(paired.KEYS, (.58, .21, .21)))
        diagnostic = {"applied": True, "before": self.p, "after": requested,
                      "reason": "stable_prior_residual"}
        with patch.object(paired, "evaluate", return_value=(requested, diagnostic)):
            with self.assertRaises(ReachedLiveStage):
                arbitrate_posterior(service, PosteriorInputs(**values))
        actual = captured["final_prob"]
        self.assertAlmostEqual(actual["home_win"], .59)
        self.assertEqual(diagnostic["after"], actual)
        self.assertAlmostEqual(diagnostic["delta_pp"]["home_win"], -1.)


class TestPairedHistory(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.registry = self.root / ".okooo-scraper/runtime/result_sync_registry.json"
        self.path = self.root / ".okooo-scraper/snapshots/runtime_only/premier_league/event.json"
        self.result = {"status": "completed", "external_match_id": "future",
                       "league_code": "premier_league", "match_date": "2026-01-01",
                       "home_team": "A", "away_team": "B", "actual_score": "2-0",
                       "kickoff_at": "2026-01-01T20:00:00+08:00", "match_time": "20:00",
                       "result_synced_at": "2026-01-01T23:00:00+08:00"}
        self.market = snapshot("2026-01-01", "2026-01-01T10:00:00+08:00") | {
            "league": "英超", "home_team": "A", "away_team": "B"}
        atomic_write_json(self.root / "okooo_team_aliases.json", {})
        atomic_write_json(self.registry, {"event": self.result})
        atomic_write_json(self.path, self.market)

    def test_latest_prematch_runtime_snapshot_is_picked_and_refreshed_atomically(self):
        atomic_write_json(self.path.with_name("latest.json"), self.market | {
            "captured_at": "2026-01-01T19:00:00+08:00"})
        atomic_write_json(self.path.with_name("after.json"), self.market | {
            "captured_at": "2026-01-01T21:00:00+08:00"})
        value = build(self.root)
        self.assertEqual(len(value["rows"]), 1)
        self.assertIn("19:00", value["rows"][0]["captured_at"])
        self.assertEqual(value["audit"]["at_or_after_kickoff"], 1)
        self.assertEqual(value["rows"][0]["actual"], "home")
        self.assertEqual(refresh(self.root)["matches"], 1)
        self.assertEqual(len(paired.load(self.root)["rows"]), 1)
        self.assertFalse(list(self.registry.parent.glob("*.tmp.*")))

    def test_identity_time_quality_and_conflicting_results_are_excluded(self):
        for changes in ({"home_team": "B", "away_team": "A"}, {"league": "西甲"},
                        {"match_date": "2026-01-02"}, {"大小球": {}},
                        {"match_time": "21:00"}):
            with self.subTest(changes=changes):
                atomic_write_json(self.path, self.market | changes)
                self.assertEqual(build(self.root)["rows"], [])
        atomic_write_json(self.path, self.market)
        atomic_write_json(self.registry, {"event": self.result,
            "conflicting": self.result | {"actual_score": "1-1"}})
        self.assertEqual(build(self.root)["rows"], [])

    def test_result_known_time_must_be_later_than_kickoff(self):
        atomic_write_json(self.registry, {"event": self.result | {
            "result_synced_at": "2026-01-01T10:00:00+08:00"}})
        self.assertEqual(build(self.root)["rows"], [])

    def test_history_builder_preserves_native_movements_and_quarter_settlement(self):
        market = movement_snapshot() | {
            "match_date": "2026-01-01", "captured_at": "2026-01-01T10:00:00+08:00",
            "league": "英超", "home_team": "A", "away_team": "B"}
        atomic_write_json(self.path, market)
        atomic_write_json(self.registry, {"event": self.result | {"actual_score": "2-1"}})
        value = build(self.root)
        self.assertEqual(value["asian_movement_schema"], asian.SCHEMA)
        item = value["rows"][0]["asian_movement"]["observations"][0]
        self.assertEqual(item["upper_initial_handicap"], -.75)
        self.assertEqual(item["upper_handicap"], -1.25)
        self.assertEqual(item["upper_settlement"], "half_loss")
        self.assertEqual(item["lower_settlement"], "half_win")

    def test_other_competitions_and_runtime_names_use_separate_history_pools(self):
        for code, name, expected in (
            ("champions_league", "欧冠", "champions_league"),
            ("championship", "英冠", "championship"),
            ("runtime_only", "德乙", "bundesliga_2"),
            ("runtime_only", "亚精英", "competition_name:亚精英"),
            ("runtime_only", "亚冠二", "competition_name:亚冠二"),
        ):
            with self.subTest(name=name):
                atomic_write_json(self.registry, {"event": self.result | {
                    "league_code": code, "league_name": name}})
                atomic_write_json(self.path, self.market | {"league": name})
                self.assertEqual(build(self.root)["rows"][0]["league"], expected)
                atomic_write_json(self.path, self.market | {"league": "欧联"})
                self.assertEqual(build(self.root)["rows"], [])

    def test_unknown_runtime_identity_and_fallback_kickoff_cannot_enter_history(self):
        for changes in ({"league_code": "runtime_only", "league_name": ""},
                        {"kickoff_source": "fallback_end_of_day"}):
            with self.subTest(changes=changes):
                atomic_write_json(self.registry, {"event": self.result | changes})
                self.assertEqual(build(self.root)["rows"], [])


class TestOtherCompetitionPairedRoutes(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.market = snapshot("2026-11-06", "2026-11-05T00:00:00+08:00") | {
            "home_team": "A", "away_team": "B", "match_time": "20:00"}

    def predict(self, code, name, rows):
        from domain.lightweight_prediction import build_lightweight_prediction_result
        atomic_write_json(self.root / paired.DATA, history() | {"rows": rows})
        with patch("domain.publication.complete_risk_review"):
            return build_lightweight_prediction_result(
                snapshot=self.market | {"league": name}, league_name=name, league_code=code,
                home_team="A", away_team="B", match_date="2026-11-06", match_time="20:00",
                match_id="future", base_dir=str(self.root), defer_publication=True)

    def test_actual_lightweight_and_issue_market_entry_consumes_qualified_evidence(self):
        from domain.fourteen_market_trial import build_lightweight_prediction_result as issue_entry
        from domain.lightweight_prediction import build_lightweight_prediction_result
        self.assertIs(issue_entry, build_lightweight_prediction_result)
        for code, name, key in (
            ("champions_league", "欧冠", "champions_league"),
            ("championship", "英冠", "championship"),
            ("coppa_italia", "意大利杯", "coppa_italia"),
            ("runtime_only", "亚精英", "competition_name:亚精英"),
        ):
            with self.subTest(name=name):
                result = self.predict(code, name, [r | {"league": key} for r in history()["rows"]])
                diag = result["paired_odds_adjustment"]
                self.assertTrue(diag["applied"])
                self.assertEqual(diag["competition"], key)
                self.assertEqual(diag["eligible_history_matches"], 100)
                self.assertAlmostEqual(sum(result["final_probabilities"].values()), 1)
                self.assertLess(result["final_probabilities"]["home_win"], diag["before"]["home_win"])
                for k in paired.KEYS:
                    self.assertAlmostEqual(result["final_probabilities"][k], diag["after"][k])
                    self.assertAlmostEqual(diag["delta_pp"][k],
                        (diag["after"][k] - diag["before"][k]) * 100)
                entries = result["lightweight_adjustment_audit"]["entries"]
                self.assertEqual(entries[-1]["stage"], "paired_odds")
                self.assertTrue(entries[-1]["accepted"])
                expected_pick = max(result["all_probabilities"], key=result["all_probabilities"].get)
                self.assertEqual(result["prediction"], expected_pick)
                self.assertEqual(result["score_probability_semantics"], "heuristic_rank_only")

    def test_other_cup_and_five_league_samples_do_not_change_asian_cup_probabilities(self):
        result = self.predict("runtime_only", "亚冠二", history()["rows"] +
                              [r | {"league": "competition_name:亚精英"} for r in history()["rows"]])
        self.assertFalse(result["paired_odds_adjustment"]["applied"])
        self.assertEqual(result["paired_odds_adjustment"]["eligible_history_matches"], 0)
        self.assertEqual(result["final_probabilities"], result["lightweight_adjustment_audit"]["baseline"])
        self.assertIsNone(paired.competition_key("runtime_only", ""))

    def test_frozen_as_of_excludes_later_result_availability_in_lightweight_route(self):
        with patch("storage.frozen_inputs.snapshot_state",
                   return_value={"run_as_of": "2026-01-01T12:00:00+08:00"}):
            result = self.predict("championship", "英冠",
                                  [r | {"league": "championship"} for r in history()["rows"]])
        self.assertFalse(result["paired_odds_adjustment"]["applied"])
        self.assertEqual(result["paired_odds_adjustment"]["reason"], "target_time_conflict")

    def test_archive_and_card_share_accepted_delta_and_reference_reason(self):
        from feishu_prediction_layout import paired_odds_lines
        from domain.fourteen_issue_prediction import _render_detailed_analysis
        result = self.predict("championship", "英冠",
                              [r | {"league": "championship"} for r in history()["rows"]])
        report = {"predictions": [{"slot": 1, "mode": "market_trial", "league_name": "英冠",
                                   "home_team": "A", "away_team": "B", "result": result}]}
        markdown = _render_detailed_analysis(report)
        for line in paired_odds_lines(result):
            self.assertIn(line, markdown)
        self.assertIn("概率变化：", markdown)


class TestPairedTrial(fixtures.TestTrialDelivery):
    def prepare_paired(self):
        data = movement_snapshot() | {
            "match_date": self.clock.date().isoformat(),
            "captured_at": (self.clock-timedelta(seconds=5)).isoformat()}
        self.snapshot.update(data)
        old = trial.receipt(self.records, self.source["candidate_trial_refs"]["direction"],
                            "league_market_inference_receipt")
        direction = self.records.append(old["kind"], old["entity"],
            old["payload"] | {"inputs": old["payload"]["inputs"] | {"snapshot": self.snapshot}})
        self.source["candidate_trial_refs"]["direction"] = trial.score.reference(direction)
        projected = trial.score.calculate(self.root, self.model, self.calculated)
        scores = self.records.append("league_score_inference_receipt", old["entity"], {
            "direction_receipt": trial.score.reference(direction), "route": self.score_route,
            "as_of": self.clock.isoformat(), "score_projection": projected})
        self.source["candidate_trial_refs"]["score"] = trial.score.reference(scores)
        auth = trial.receipt(self.records, self.source["candidate_trial_refs"]["authorization"],
                             "league_trial_delivery_route")
        new_auth = self.records.append(auth["kind"], auth["entity"],
                                       auth["payload"] | {"paired_odds_enabled": True})
        self.source["candidate_trial_refs"]["authorization"] = trial.score.reference(new_auth)
        atomic_write_json(self.root / paired.DATA, history())
        source = {"league_code": self.league, "candidate_execution_status": "complete",
                  "candidate_receipt": trial.score.reference(direction),
                  "candidate_score_receipt": trial.score.reference(scores)}
        attached = overlay.attach(self.root, source)
        self.source["candidate_trial_refs"]["paired_odds"] = attached["candidate_paired_odds_receipt"]

    def test_frozen_overlay_replay_keeps_scores_totals_and_redelivery_consistent(self):
        self.prepare_paired()
        first = trial.project(self.root, self.source, now=self.clock)
        self.assertTrue(first["paired_odds_adjustment"]["applied"])
        self.assertTrue(first["paired_odds_adjustment"]["asian_movement"]["applied_to_risk"])
        scores = first["candidate_score_projection"]
        self.assertLess(scores["maximum_marginal_error"], 1e-10)
        self.assertEqual(scores["target_marginals"], list(first["final_probabilities"].values()))
        self.assertAlmostEqual(scores["matrix_mean"], first["over_under"]["total_lambda"])
        self.assertAlmostEqual(first["over_under"]["total_lambda"], 2.7)
        atomic_write_json(self.root / paired.DATA, history() | {"rows": []})
        self.assertEqual(first, trial.project(self.root, self.source, now=self.clock))

    def test_missing_or_misbound_paired_receipt_blocks_delivery(self):
        self.prepare_paired()
        refs = deepcopy(self.source)
        refs["candidate_trial_refs"]["paired_odds"] = None
        with self.assertRaisesRegex(ValueError, "receipt_invalid"):
            trial.project(self.root, refs, now=self.clock)
        reference = self.source["candidate_trial_refs"]["paired_odds"]
        old = trial.receipt(self.records, reference, "paired_odds_inference_receipt")
        modified = self.records.append(old["kind"], old["entity"],
                                       old["payload"] | {"as_of": "2020-01-01T00:00+08:00"})
        refs["candidate_trial_refs"]["paired_odds"] = trial.score.reference(modified)
        with self.assertRaisesRegex(ValueError, "binding_conflict"):
            trial.project(self.root, refs, now=self.clock)


if __name__ == "__main__":
    unittest.main()
