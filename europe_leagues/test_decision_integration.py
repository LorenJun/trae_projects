"""Selection receipt consumption and actual-input freeze admission."""
from copy import deepcopy
from datetime import datetime, timedelta
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from domain.prediction_evidence import BEIJING
from domain.selection_decision import candidate, seal, verified, finalize_formal
from domain.selection_policy import build_selection_policy
from domain.football_pool import _policy_row
from domain.prematch_freeze import freeze_prematch
from domain.freeze_evaluation import evaluate, evaluate_queue
from domain.publication import public_prediction
from storage.revisions import RevisionRepository
from test_selection_policy import _complete_market
import test_league_clean_shot_runtime as clean_fixture


def market():
    snapshot = _complete_market()
    snapshot.update(match_id="100", league_code="la_liga", home_team="A", away_team="B",
                    match_date="2026-11-08", match_time="22:00",
                    captured_at="2026-11-08T21:03:00+08:00")
    snapshot["大小球"]["final"]["line"] = 3.0
    return snapshot


def result():
    snapshot = market()
    return {"match_id": "100", "league_code": "la_liga", "league_name": "西甲",
            "home_team": "A", "away_team": "B", "match_date": "2026-11-08",
            "match_time": "22:00", "expires_at": "2026-11-08T22:00:00+08:00",
            "market_snapshot": snapshot,
            "final_probabilities": {"home_win": .65, "draw": .24, "away_win": .11}}


class DecisionConsumptionTest(unittest.TestCase):
    def test_recorded_choices_are_not_replaced_by_old_secondary(self):
        source = result()
        source["selection_policy"] = build_selection_policy(source)
        source["selection_policy"]["secondary"] = "客胜"
        source["important_upset_alert"] = {"required_cover_codes": ["0"]}
        seal(source)
        with patch("domain.football_pool.build_selection_policy", side_effect=AssertionError("recomputed")):
            row = _policy_row({"slot": 1, "result": source})
        self.assertEqual(row["selections"], source["selection_policy"]["selection_codes"])
        self.assertNotIn("0", row["selections"])
        self.assertEqual(row["decision_consumption"], "verified_record")

    def test_probability_or_policy_tamper_is_rejected(self):
        source = finalize_formal(result())
        for field in ("selection_policy", "final_probabilities"):
            damaged = deepcopy(source)
            damaged[field]["tamper"] = 1
            with self.assertRaisesRegex(ValueError, "integrity"):
                verified(damaged)
            self.assertEqual(_policy_row({"result": damaged}), {})

    def test_candidate_cannot_enter_formal_tickets_even_when_unblocked(self):
        source = result()
        source["production_qualified"] = False
        source["selection_policy"] = build_selection_policy(source)
        seal(source, scope="candidate_observation")
        self.assertEqual(_policy_row({"result": source}), {})

    def test_missing_three_markets_rejects_sealed_ticket(self):
        source = result()
        source["market_snapshot"].pop("大小球")
        source["selection_policy"] = build_selection_policy(source)
        seal(source)
        self.assertEqual(_policy_row({"result": source}), {})

    def test_legacy_reconstruction_is_explicit(self):
        source = result()
        source["selection_policy"] = build_selection_policy(source)
        self.assertEqual(_policy_row({"result": source})["decision_consumption"],
                         "legacy_explicit_rebuild")

    def test_final_alert_covers_are_frozen_once(self):
        source = result()
        source["important_upset_alert"] = {"forbid_single": True, "required_cover_codes": ["0"]}
        finalize_formal(source)
        self.assertIn("0", source["selection_policy"]["selection_codes"])
        self.assertFalse(source["selection_policy"]["single_allowed"])
        self.assertNotIn("可单选", source["selection_policy"]["advice"])
        self.assertIn("0", source["selection_policy"]["advice"])
        self.assertIn("客胜", source["selection_policy"]["selection_constraints"]["mandatory_labels"])
        # Existing provenance survives final alert materialization.
        source["selection_policy"]["tail_audit"]["model_runner_up_protection"] = True
        source["selection_policy"]["tail_audit"]["model_only_source"] = "verified_model_receipt"
        finalize_formal(source)
        self.assertTrue(source["selection_policy"]["tail_audit"]["model_runner_up_protection"])
        self.assertEqual(source["selection_policy"]["tail_audit"]["model_only_source"], "verified_model_receipt")
        self.assertEqual(_policy_row({"result": source})["selections"],
                         source["selection_policy"]["selection_codes"])


class CandidateContextTest(unittest.TestCase):
    def test_candidate_adapter_uses_shares_rest_and_paired_company(self):
        with TemporaryDirectory() as folder:
            source = result()
            review = {"paired_euro": [{"company": "A", "initial": [.4, .3, .3],
                                       "final": [.5, .25, .25]}],
                      "paired_ah": [{"company": "A", "home_support_line_change": -.25}]}
            row = RevisionRepository(folder).append("league_market_inference_receipt", "fixture", {
                "inputs": {"snapshot": source["market_snapshot"], "as_of": "2026-11-08T21:04:00+08:00"},
                "calculated": {"state": {"home": {"rest_days_league_only": 3}},
                               "target": {"kickoff": source["expires_at"]}}})
            source.update(candidate_delivery_status="complete", production_qualified=False,
                          prediction_blocked=True,
                          candidate_trial_refs={"direction": {"record_id": row["record_id"],
                                                             "payload_hash": row["payload_hash"]}},
                          market_review_snapshot=review,
                          over_under={"line": 3., "distributions": {
                              "over": {"nonpush_stake_share": .65},
                              "under": {"nonpush_stake_share": .35}}})
            original = deepcopy(source["final_probabilities"])
            adapted = candidate(folder, source)
            self.assertTrue(adapted["prediction_blocked"])
            self.assertFalse(adapted["production_qualified"])
            self.assertEqual(adapted["final_probabilities"], original)
            self.assertTrue(adapted["selection_policy"]["short_rest"])
            self.assertEqual(adapted["selection_policy"]["totals_line"], 3.)
            self.assertEqual(adapted["market_review_snapshot"]["alignment"], "euro_asian_divergence")
            self.assertTrue(adapted["selection_policy"]["tail_audit"]["divergence_draw_protection"])
            self.assertFalse(adapted["selection_policy"]["tail_audit"]["model_runner_up_protection"])
            self.assertEqual(verified(adapted)["scope"], "candidate_observation")
            changed = deepcopy(adapted)
            changed["market_snapshot"]["欧赔"]["final"]["home"] = 1.1
            with self.assertRaisesRegex(ValueError, "snapshot_conflict"):
                candidate(folder, changed)

    def test_large_total_mean_divergence_forbids_single_without_changing_probabilities(self):
        with TemporaryDirectory() as folder:
            source = result()
            source["market_snapshot"]["大小球"]["companies"] = [{
                "company": "Bet365",
                "final": {"line": 3.0, "over": 1.93, "under": 1.84, "format": "decimal"},
            }]
            row = RevisionRepository(folder).append("league_market_inference_receipt", "fixture", {
                "inputs": {"snapshot": source["market_snapshot"],
                           "as_of": "2026-11-08T21:04:00+08:00"},
                "calculated": {"state": {}, "target": {"kickoff": source["expires_at"]}},
            })
            source.update(
                candidate_delivery_status="complete",
                production_qualified=False,
                prediction_blocked=True,
                candidate_trial_refs={"direction": {
                    "record_id": row["record_id"], "payload_hash": row["payload_hash"]}},
                market_review_snapshot={},
                over_under={
                    "line": 3.0,
                    "total_lambda": 1.5,
                    "distributions": {
                        "over": {"nonpush_stake_share": .15},
                        "under": {"nonpush_stake_share": .85},
                    },
                },
            )
            probabilities = deepcopy(source["final_probabilities"])
            adapted = candidate(folder, source)
            audit = adapted["selection_context"]["totals"]["market_mean_divergence"]
            self.assertTrue(audit["triggered"])
            self.assertGreaterEqual(audit["absolute_delta"], .75)
            self.assertFalse(adapted["selection_policy"]["single_allowed"])
            self.assertTrue(adapted["selection_policy"]["forbid_single"])
            self.assertTrue(adapted["selection_policy"]["market_avoid"])
            self.assertTrue(adapted["market_avoid"])
            self.assertTrue(adapted["important_upset_alert"]["forbid_single"])
            self.assertIn("禁止单选", adapted["important_upset_alert"]["totals_mean_warning"])
            from feishu_prediction_layout import compact_risk_text
            from domain.public_schema import nested_public_value
            self.assertIn("真实盘口反解", compact_risk_text(adapted))
            self.assertEqual(nested_public_value(adapted["selection_context"])["totals"]
                             ["market_mean_divergence"]["model_total_lambda"], 1.5)
            self.assertEqual(verified(adapted)["scope"], "candidate_observation")
            self.assertEqual(adapted["final_probabilities"], probabilities)


class CandidatePublicationTest(clean_fixture.TestCleanDelivery):
    def test_public_candidate_replays_receipts_and_displays_observation(self):
        projected = public_prediction({**self.source, "_artifact_base_dir": str(self.root)},
                                      now=self.clock)
        self.assertEqual(projected["candidate_delivery_status"], "complete")
        self.assertTrue(projected["selection_policy"]["observation_only"])
        self.assertEqual(verified(projected)["scope"], "candidate_observation")
        from feishu_prediction_layout import trial_elements
        self.assertIn("观察选项", str(trial_elements(projected)))


class FreezeAdmissionTest(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.kickoff = datetime(2026, 11, 8, 22, tzinfo=BEIJING)
        self.since = self.kickoff - timedelta(minutes=58)
        self.now = self.kickoff - timedelta(minutes=55)
        owner = self
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return owner.now
        patcher = patch("domain.prematch_freeze.datetime", Clock)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.source = finalize_formal(result())
        self.match = {"league": "la_liga", "home_team": "A", "away_team": "B",
                      "match_date": "2026-11-08", "match_time": "22:00", "match_id": "internal100",
                      "external_match_id": "100", "kickoff": self.kickoff}

    def freeze(self):
        path = freeze_prematch(self.base, self.match, "ok", "", self.source, self.since)
        return json.loads(path.read_text())

    def test_actual_input_survives_later_disk_overwrite(self):
        path = self.base / ".okooo-scraper/snapshots/la_liga/AvsB.json"
        path.parent.mkdir(parents=True)
        later = market()
        later["captured_at"] = "2026-11-08T21:04:00+08:00"
        later["欧赔"]["final"]["home"] = 1.1
        path.write_text(json.dumps(later))
        frozen = self.freeze()
        self.assertEqual(frozen["snapshot"], self.source["market_snapshot"])
        self.assertTrue(frozen["input_binding"]["bound"])
        self.assertTrue(evaluate(frozen, minimum_minutes=50, maximum_minutes=60)["eligible"])

    def test_wrong_match_identity_fails_closed(self):
        for field, value in (("home_team", "B"), ("match_id", "wrong"), ("league_code", "serie_a"),
                             ("match_time", "23:00")):
            with self.subTest(field=field):
                source = deepcopy(self.source)
                source["market_snapshot"][field] = value
                with self.assertRaisesRegex(ValueError, "identity_conflict"):
                    freeze_prematch(self.base, self.match, "ok", "", source, self.since)
        source = deepcopy(self.source)
        source["market_snapshot"]["match_date"] = "2026-11-09"
        self.assertIsNone(freeze_prematch(self.base, self.match, "ok", "", source, self.since))

    def test_t1h_cannot_pass_t30_protocol(self):
        frozen = self.freeze()
        checked = evaluate(frozen, minimum_minutes=25, maximum_minutes=35)
        self.assertFalse(checked["eligible"])
        self.assertIn("actual_freeze_window_conflict", checked["errors"])
        self.assertEqual(checked["actual_minutes_to_kickoff"], 55)

    def test_nested_or_raw_tamper_and_old_schema_are_rejected(self):
        frozen = self.freeze()
        for field in ("decision", "snapshot"):
            changed = deepcopy(frozen)
            changed[field]["tamper"] = True
            self.assertFalse(evaluate(changed, minimum_minutes=50, maximum_minutes=60)["eligible"])
        changed = deepcopy(frozen)
        changed["schema_version"] = "prematch_decision_v2"
        self.assertIn("legacy_schema_not_admitted",
                      evaluate(changed, minimum_minutes=50, maximum_minutes=60)["errors"])

    def test_duplicate_targets_are_not_silently_selected(self):
        frozen = self.freeze()
        self.assertEqual(evaluate_queue([frozen, frozen], minimum_minutes=50,
                                       maximum_minutes=60)["eligible"], 0)

    def test_invalid_record_does_not_abort_queue(self):
        checked = evaluate_queue([[], {"decision": {"result": []}}, self.freeze()],
                                 minimum_minutes=50, maximum_minutes=60)
        self.assertEqual(checked["total"], 3)
        self.assertEqual(checked["eligible"], 1)
        with self.assertRaisesRegex(ValueError, "window_invalid"):
            evaluate_queue([], minimum_minutes=60, maximum_minutes=50)

    def test_blocked_diagnostic_preserves_reasons_without_probabilities(self):
        from daily_auto_predict import _blocked_diagnostic
        source = self.source | {"prediction_blocked": True, "blocked_reason": "missing_lineup"}
        cleaned = _blocked_diagnostic(source)
        self.assertNotIn("final_probabilities", cleaned)
        frozen = json.loads(freeze_prematch(self.base, self.match, "blocked", "missing_lineup",
                                           cleaned, self.since).read_text())
        self.assertEqual(frozen["decision"]["result"]["blocked_reason"], "missing_lineup")
        self.assertIsNone(frozen["probabilities"])
        self.assertFalse(evaluate(frozen, minimum_minutes=50, maximum_minutes=60)["eligible"])


if __name__ == "__main__":
    unittest.main()
