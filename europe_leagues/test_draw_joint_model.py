"""Real-history identity, temporal isolation and formal all-league draw routing."""

from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from domain.draw_history import (real_history, season_start, DrawHistoryProvider,
                                ADAPTIVE_PACE_VERSION)
from domain.draw_joint_model import (PROFILES, RANK_PROFILES, qualification, prior_validation,
                                    version_for_league)
from domain.draw_market_model import DrawMarketModel, KEYS
from domain.prospective_validation import fingerprint


class TestDrawJointModel(unittest.TestCase):
    def complete_audit(self):
        return {"availability": {"goal": True, "xg": True},
                "adaptive_pace": {"version": ADAPTIVE_PACE_VERSION, "available": True}}

    def history(self):
        fixtures, matches = [], []
        for day, gf, ga in (("2026-06-01", 9, 9), ("2026-08-01", 1, 0),
                            ("2026-08-08", 2, 1), ("2026-08-15", 1, 1),
                            ("2026-10-28", 9, 0), ("2026-10-29", 0, 9)):
            fixtures.append({"date": day, "home": "主", "away": "客", "hg": gf, "ag": ga})
            matches.append({"date": day, "opponent": "客", "h_a": "h",
                            "scored": gf, "missed": ga, "xg_for": 1.4, "xga": .8,
                            "source_id": day, "identity_verified": True})
        payload = {"season": "2026", "schema": "identity_checked_xg_v1",
                   "date_timezone": "Asia/Shanghai", "source_sha256": "trusted",
                   "teams": {"主": {"matches": matches}}}
        return fixtures, payload

    def test_current_season_same_day_and_future_are_excluded(self):
        fixtures, payload = self.history()
        goals, xgs, audit = real_history(fixtures, payload, cutoff="2026-10-28")
        self.assertEqual(len(goals["主"]), 3)
        self.assertEqual(len(xgs["客"]), 3)
        self.assertEqual(audit["xg_fixtures"], 3)
        mutated = deepcopy(payload)
        for row in mutated["teams"]["主"]["matches"]:
            if not "2026-07-01" <= row["date"] < "2026-10-28":
                row.update(xg_for=999., xga=999.)
        self.assertEqual((goals, xgs, audit), real_history(fixtures, mutated, cutoff="2026-10-28"))
        self.assertEqual(season_start("2027-01-01"), "2026-07-01")

    def test_xg_requires_identity_scores_source_and_finite_values(self):
        fixtures, payload = self.history()
        for key, value in (("opponent", "错队"), ("scored", 99),
                           ("identity_verified", False), ("source_id", ""),
                           ("xg_for", float("nan")), ("xga", -1)):
            with self.subTest(key=key):
                changed = deepcopy(payload)
                changed["teams"]["主"]["matches"][1][key] = value
                self.assertEqual(len(real_history(fixtures, changed, cutoff="2026-10-28")[1]["主"]), 2)

    def test_conflicting_sot_and_xg_duplicates_are_quarantined(self):
        fixtures, payload = self.history()
        fixtures.append({**fixtures[1], "hg": 3})
        self.assertEqual(len(real_history(fixtures, payload, cutoff="2026-10-28")[1]["主"]), 2)
        fixtures, payload = self.history()
        payload["teams"]["主"]["matches"].append({
            **payload["teams"]["主"]["matches"][1], "xg_for": 3.4})
        self.assertEqual(len(real_history(fixtures, payload, cutoff="2026-10-28")[1]["主"]), 2)

    def test_untrusted_envelope_retains_goals_without_xg_proxy(self):
        fixtures, payload = self.history()
        for key in ("schema", "source_sha256", "date_timezone", "season"):
            changed = deepcopy(payload)
            changed.pop(key)
            goals, xgs, audit = real_history(fixtures, changed, cutoff="2026-10-28")
            self.assertEqual(len(goals["主"]), 3)
            self.assertFalse(xgs)
            self.assertEqual(audit["untrusted_xg_envelope"], 1)

    def test_provider_reads_real_sot_and_preserves_missing_pace(self):
        fixtures, payload = self.history()
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base/"la_liga").mkdir()
            (base/"la_liga"/"teams_2026-27.md").write_text("\n".join(
                f'| {r["date"]} | 03:00 | {r["home"]} | {r["hg"]}-{r["ag"]} | {r["away"]} | |'
                for r in fixtures) + "\n| 2026-08-22 | 03:00 | 主 | 9-0 | 客 | 进行中 |")
            payload["retrieved_at"] = "2026-10-27T00:00:00+00:00"
            source = base/"la_liga"/"team_xg_understat.json"
            source.write_text(json.dumps(payload))
            values, audit = DrawHistoryProvider(base).features(
                league="la_liga", home="主", away="客", cutoff="2026-10-28")
            self.assertEqual(audit["availability"], {"goal": True, "xg": True})
            self.assertEqual(audit["history"]["goal"]["home"]["n"], 3)
            self.assertAlmostEqual(values["goal_total"], 2.)
            self.assertAlmostEqual(values["xg_total"], 2.2)
            self.assertIsNone(values["goal_pace_change"])
            payload["retrieved_at"] = "2099-01-01T00:00:00+00:00"
            source.write_text(json.dumps(payload))
            _, unavailable = DrawHistoryProvider(base).features(
                league="la_liga", home="主", away="客", cutoff="2026-10-28")
            self.assertFalse(unavailable["availability"]["xg"])

    def test_joint_gate_rejects_recall_gain_with_damage(self):
        rows = [{"date": "2026-10-01", "y": 1, "reference": [.6,.2,.2],
                 "market": [.6,.2,.2], "joint": [.2,.6,.2]} for _ in range(20)]
        self.assertTrue(qualification(rows)["passed"])
        rows.append({"date": "2026-10-02", "y": 0, "reference": [.6,.2,.2],
                     "market": [.6,.2,.2], "joint": [.2,.6,.2]})
        self.assertFalse(qualification(rows)["passed"])
        self.assertEqual(qualification(rows)["damaged"], 1)

    def test_joint_gate_requires_probability_scores_and_samples(self):
        rows = [{"date": "2026-10-01", "y": 1, "reference": [.4,.3,.3],
                 "market": [.1,.8,.1], "joint": [.3,.4,.3]} for _ in range(20)]
        self.assertFalse(qualification(rows)["passed"])
        self.assertFalse(qualification(rows[:19])["passed"])
        self.assertFalse(qualification([])["passed"])

    def install(self, base):
        from test_draw_market_model import TestDrawMarketModel
        helper = TestDrawMarketModel()
        policy, data = helper.install(base)
        rows = []
        for league in PROFILES:
            for source in data["rows"]:
                row = deepcopy(source)
                row.update(league=league, id=league+row["id"], baseline=[.4,.3,.3],
                           history_audit=self.complete_audit())
                row["features"].update(goal_total=2., goal_gap=.1, recent_draw_rate=.3,
                                       rest_gap=1., xg_total=2., xg_gap=.1,
                                       goal_pace_adaptive=.1, xg_pace_adaptive=.1)
                rows.append(row)
        data.update(rows=rows, rows_sha256=fingerprint(rows),
                    history_version="current_season_draw_history_v1",
                    adaptive_pace_version=ADAPTIVE_PACE_VERSION,
                    feature_profiles={k: list(v) for k,v in PROFILES.items()})
        policy.update(joint_model_enabled=True, leagues=list(PROFILES),
                      adaptive_pace_version=ADAPTIVE_PACE_VERSION,
                      adjustment_leagues=list(PROFILES), training_sha256=data["rows_sha256"])
        (base/"config"/"draw_market_training_2026-27.json").write_text(json.dumps(data))
        (base/"config"/"draw_market_model.json").write_text(json.dumps(policy))
        return helper.snapshot(), data

    def test_all_leagues_execute_joint_features_before_qualification(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot, _ = self.install(base)
            for league in PROFILES:
                with self.subTest(league=league), patch(
                    "domain.draw_history.DrawHistoryProvider.features",
                    return_value=({"goal_total": 2., "goal_gap": .1, "xg_total": 2., "xg_gap": .1},
                                  self.complete_audit())) as provider, patch(
                    "domain.draw_joint_model.prior_validation",
                    return_value=({"passed": False, "reason": "not_passed"}, [])), patch(
                    "domain.prediction_evidence.certified_evaluation_entries", return_value=([], {})):
                    p, diag = DrawMarketModel(base).candidate(
                        league=league, home="主", away="客", cutoff="2026-10-28",
                        snapshot=snapshot, baseline=[.4,.3,.3])
                    provider.assert_called_once()
                    self.assertEqual(diag["version"], version_for_league(league))
                    self.assertEqual(diag["input_feature_profile"], list(PROFILES[league]))
                    self.assertEqual(diag["feature_profile"], list(RANK_PROFILES[league]))
                    self.assertTrue(diag["available"])
                    self.assertTrue(diag["artifact"]["market_offset"])
                    self.assertAlmostEqual(diag["draw_probability"],
                                           diag["joint_probabilities"]["draw"])
                    self.assertEqual(diag["joint_probabilities"],
                                     diag["residual_ranking"]["probabilities"])
                    if league != "la_liga":
                        self.assertIsNone(p)
                    else:
                        self.assertEqual(diag["selected_model"], "formal_draw_market_v1")
                        self.assertFalse(diag["joint_applied"])
                        self.assertAlmostEqual(diag["selected_draw_probability"],
                                               diag["selected_probabilities"]["draw"])
                        self.assertEqual(diag["selected_artifact"]["features"], list(KEYS))

    def test_passed_gate_allows_all_league_budget_candidate(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot, _ = self.install(base)
            with patch("domain.draw_history.DrawHistoryProvider.features",
                       return_value=({"goal_total": 2., "xg_total": 2.},
                                     self.complete_audit())), patch(
                "domain.draw_joint_model.prior_validation",
                return_value=({"passed": True, "reason": "passed"}, [])), patch(
                "domain.prediction_evidence.certified_evaluation_entries", return_value=([], {})):
                for league in PROFILES:
                    p, diag = DrawMarketModel(base).candidate(
                        league=league, home="主", away="客", cutoff="2026-10-28",
                        snapshot=snapshot, baseline=[.4,.3,.3])
                    self.assertIsNotNone(p)
                    self.assertEqual(diag["selected_model"], version_for_league(league))
                    self.assertAlmostEqual(sum(p.values()), 1.)

    def test_prior_validation_never_uses_query_day_or_future(self):
        with tempfile.TemporaryDirectory() as folder:
            _, data = self.install(Path(folder))
            rows = data["rows"]
            before = prior_validation(rows, league="bundesliga", cutoff="2026-09-01")
            altered = deepcopy(rows)
            for r in altered:
                if r["date"] >= "2026-09-01" or r["league"] != "bundesliga":
                    r.update(y=1, features=dict.fromkeys(r["features"], 999.))
            self.assertEqual(before, prior_validation(altered, league="bundesliga", cutoff="2026-09-01"))

    def test_old_training_schema_blocks_only_the_new_pace_leagues(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot, _ = self.install(base)
            path = base/"config"/"draw_market_model.json"
            policy = json.loads(path.read_text())
            policy.pop("adaptive_pace_version")
            path.write_text(json.dumps(policy))
            for league in ("bundesliga", "ligue_1"):
                p, diag = DrawMarketModel(base).candidate(
                    league=league, home="主", away="客", cutoff="2026-10-28",
                    snapshot=snapshot, baseline=[.4, .3, .3])
                self.assertIsNone(p)
                self.assertEqual(diag["reason"], "adaptive_pace_training_schema_mismatch")

    def test_passed_gate_cannot_replace_missing_short_history(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            snapshot, _ = self.install(base)
            audit = self.complete_audit()
            audit["adaptive_pace"]["available"] = False
            with patch("domain.draw_history.DrawHistoryProvider.features",
                       return_value=({"goal_total": 2., "xg_total": 2.}, audit)), patch(
                "domain.draw_joint_model.prior_validation",
                return_value=({"passed": True, "reason": "passed"}, [])), patch(
                "domain.prediction_evidence.certified_evaluation_entries", return_value=([], {})):
                p, diag = DrawMarketModel(base).candidate(
                    league="bundesliga", home="主", away="客", cutoff="2026-10-28",
                    snapshot=snapshot, baseline=[.4, .3, .3])
                self.assertIsNone(p)
                self.assertEqual(diag["reason"], "missing_early_season_pace")


if __name__ == "__main__":
    unittest.main()
