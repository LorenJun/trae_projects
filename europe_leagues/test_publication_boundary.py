"""发布边界回归：时间失败不伪装抓取失败，公开阻断不泄漏推理。"""
import json
import unittest
from datetime import datetime, timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch

from app.cli import build_json_result
from domain.prediction_evidence import BEIJING, enforce_persistence_time_gate
from domain.publication import complete_risk_review, public_prediction, validate_for_publication
from domain.betting_decision import SCHEMA_VERSION
from domain.persistence import PredictionPersistenceService
from test_v2_contracts import qualified_fixture, isolate_acceptance_dependency, write_fixture_artifacts


class PublicationBoundaryTest(unittest.TestCase):
    def test_review_feedback_is_visible_sealed_and_hidden_when_blocked(self):
        self.result["review_learning"] = {
            "policy": "prior_day_competition_trial_residual_v1", "eligible_count": 9,
            "actual_draw_shift": .005, "actual_over_weight_shift": -.02,
            "production_qualified": False, "audit_secret": "internal-secret"}
        self.result["over_under"] = {
            "available": True, "line": 3.25, "over": .48, "under": .52,
            "ou_neutral": True, "probability_semantics": "review_adjusted_stake_weight",
            "market_price_weights": {"over": .5, "under": .5}}
        validate_for_publication(self.result, now=self.clock)
        public = public_prediction(self.result, now=self.clock)
        self.assertEqual(public["review_learning"]["eligible_count"], 9)
        self.assertNotIn("audit_secret", public["review_learning"])
        self.assertTrue(public["over_under"]["ou_neutral"])
        self.assertEqual(public["over_under"]["market_price_weights"]["over"], .5)
        self.result["review_learning"]["actual_draw_shift"] = .1
        blocked = public_prediction(self.result, now=self.clock)
        self.assertTrue(blocked["prediction_blocked"])
        self.assertNotIn("review_learning", blocked)

    def setUp(self):
        self.acceptance_verifier = isolate_acceptance_dependency(self)
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.artifact_root = temporary.name
        self.clock = datetime(2030, 1, 1, 18, tzinfo=BEIJING)
        self.result = {
            "match_date": "2030-01-01", "match_time": "20:00",
            "timestamp": self.clock.isoformat(), "home_team": "A", "away_team": "B",
            "prediction": "平局", "final_probabilities": {"home_win": 0.3, "draw": 0.4, "away_win": 0.3},
            "betting_decision": {"schema_version": SCHEMA_VERSION, "action": "shadow"},
            "market_snapshot": {
                "captured_at": self.clock.isoformat(), "identity_verified": True,
                "欧赔": {"final": {"home": 2.5, "draw": 3.1, "away": 2.7}},
                "亚值": {"final": {"handicap_value": 0, "home_water": 1.9, "away_water": 1.9}},
                "大小球": {"final": {"line": 2.5, "over": 1.9, "under": 1.9}},
            },
        }
        snapshot, policy, manifest = qualified_fixture(self.clock)
        write_fixture_artifacts(manifest, self.artifact_root)
        self.result.update(market_snapshot=snapshot, market_chain_policy=policy,
                           model_manifest=manifest, league_code="test_league",
                           run_as_of=self.clock.isoformat(), _artifact_base_dir=self.artifact_root)

    def test_preview_core_gates_pass_and_hold_keeps_probabilities(self):
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["publication_gate"]["status"], "HOLD")
        self.assertEqual(public_prediction(self.result, now=self.clock)["final_probabilities"]["draw"], 0.4)
        self.assertTrue(self.acceptance_verifier.called)

    def test_market_score_metadata_survives_publication_and_is_sealed(self):
        from domain.lightweight_score_projection import project_lightweight_scores
        projection = project_lightweight_scores(
            self.result["final_probabilities"], 2.5, .5, league_code="test_league")
        self.result.update(score_projection=projection, score_projection_status="complete",
                           score_probability_semantics=projection["schema"],
                           score_protection={"客胜": ["0-1", .1]})
        validate_for_publication(self.result, now=self.clock)
        public = public_prediction(self.result, now=self.clock)
        self.assertEqual(public["score_projection"]["global_top3"],
                         [list(item) for item in projection["global_top3"]])
        self.assertEqual(public["score_projection"]["projected_marginals"], projection["projected_marginals"])
        self.assertFalse(public["score_projection"]["calibrated"])
        self.assertEqual(public["score_protection"], {"客胜": ["0-1", .1]})
        self.assertEqual(public["score_probability_semantics"], projection["schema"])
        self.result["score_protection"]["客胜"][1] = .9
        blocked = public_prediction(self.result, now=self.clock)
        self.assertTrue(blocked["prediction_blocked"])
        self.assertEqual(blocked["blocked_reason"], "sealed_decision_modified")
        self.assertNotIn("score_projection", blocked)
        self.assertNotIn("score_protection", blocked)

    def test_market_score_metadata_is_cleared_by_both_blocking_paths(self):
        from copy import deepcopy
        from domain.market_quality import block_prediction, enforce_full_real_market_gate
        self.result.update(score_projection={"global_top3": [["1-1", .2]]},
                           score_protection={"客胜": ["0-1", .1]},
                           score_projection_status="complete")
        for path in ("risk", "market"):
            with self.subTest(path=path):
                result = deepcopy(self.result)
                if path == "risk":
                    block_prediction(result, "risk_review_unavailable")
                else:
                    result["market_snapshot"]["大小球"] = {}
                    enforce_full_real_market_gate(result)
                self.assertEqual(result["score_projection"], {})
                self.assertEqual(result["score_protection"], {})
                self.assertEqual(result["score_projection_status"], "blocked")
                self.assertIn("score_projection", result["blocked_shadow_prediction"])

    def test_publisher_reuses_frozen_selection_after_logic_changes(self):
        from domain.publisher import Publisher
        from domain.selection_policy import build_selection_policy
        self.result["selection_policy"] = build_selection_policy(self.result)
        self.result["selection_policy"]["internal_secret"] = "must-not-be-published"
        self.result["prediction_id"] = "selection-integration"
        self.result["run_id"] = "selection-integration-run"
        self.result["fixture_id"] = "selection-integration-fixture"
        publisher = Publisher(self.artifact_root)
        saved = publisher.freeze(self.result, key="selection-v1", now=self.clock)
        self.assertTrue(saved["published"])
        first = publisher.envelope("selection-integration", now=self.clock)
        self.assertNotIn("must-not-be-published", json.dumps(first))
        with patch("domain.selection_decision.finalize_formal",
                   side_effect=AssertionError("must not reselect frozen publication")):
            second = publisher.envelope("selection-integration", now=self.clock)
        self.assertEqual(first["selection_decision"], second["selection_decision"])
        self.assertEqual(first["selection_policy"], second["selection_policy"])
        self.assertEqual(first["final_probabilities"], second["final_probabilities"])
        publisher.revoke("selection-integration", reason="test", now=self.clock)
        blocked = publisher.envelope("selection-integration", now=self.clock)
        self.assertTrue(blocked["prediction_blocked"])
        self.assertNotIn("selection_decision", blocked)

    def test_nested_public_fields_drop_unknown_audit_and_keep_probabilities(self):
        self.result["over_under"] = {
            "available": True, "line": 2.5, "over": .45, "under": .55,
            "audit_secret": {"model_manifest": {"token": "internal-secret"}},
        }
        self.result["betting_decision"]["credentials"] = {"password": "internal-secret"}
        payload = public_prediction(self.result, now=self.clock)
        self.assertEqual(payload["over_under"]["over"], .45)
        self.assertNotIn("internal-secret", json.dumps(payload))
        self.assertNotIn("audit_secret", payload["over_under"])
        self.assertNotIn("credentials", payload["betting_decision"])

    def test_sealed_formal_projection_retains_version_and_safe_context(self):
        from domain.selection_decision import finalize_formal, verified
        from copy import deepcopy
        self.result["selection_context"] = {"totals": {"line": 2.5, "over": .45, "under": .55},
                                           "private_token": "private-context"}
        self.result["prematch_context"] = {"available": True, "credentials": "private-context"}
        self.result["betting_decision"]["credentials"] = "private-risk"
        finalize_formal(self.result)
        original = deepcopy(self.result)
        with patch("domain.selection_decision.finalize_formal", side_effect=AssertionError("reselected")):
            payload = public_prediction(self.result, now=self.clock)
        receipt = verified(payload)
        self.assertEqual(receipt["logic_sha256"], original["selection_decision"]["logic_sha256"])
        self.assertEqual(receipt["adapter"]["source_decision_sha256"],
                         original["selection_decision"]["sha256"])
        self.assertEqual(payload["final_probabilities"], original["final_probabilities"])
        self.assertEqual(payload["selection_policy"], original["selection_policy"])
        self.assertEqual(payload["selection_context"]["totals"]["over"], .45)
        self.assertNotIn("private-context", json.dumps(payload))
        self.assertNotIn("private-risk", json.dumps(payload))
        self.assertEqual(self.result, original)
        payload["selection_context"]["totals"]["over"] = .5
        with self.assertRaisesRegex(ValueError, "integrity"):
            verified(payload)

    def test_enhanced_card_projects_each_match_once(self):
        from feishu_enhanced_cards import FeishuEnhancedCardBuilder
        from unittest.mock import Mock
        payload = public_prediction(self.result, now=self.clock)
        payload["prediction"] = "平局"
        deliver = Mock(return_value=payload)
        with patch("domain.publication.delivery_prediction", deliver):
            card = FeishuEnhancedCardBuilder.build_enhanced_prediction_card(
                "2030-01-01", "测试联赛", [self.result])
        deliver.assert_called_once_with(self.result, base_dir=None, channel="feishu_card")
        self.assertIn("平局", json.dumps(card, ensure_ascii=False))

    def test_html_real_delivery_blocks_unqualified_scores(self):
        from scripts.build_league_daily_html import render_card
        result = {**self.result, "model_manifest": None, "top_scores": [["9-8", .99]]}
        card = render_card("la_liga", result, "20:00", None)
        self.assertIn("预测阻断", card)
        self.assertNotIn("9-8", card)
        self.assertNotIn('class="chip"', card)

    def test_public_draw_diagnostic_is_explicitly_projected(self):
        self.result["draw_market_model"] = {
            "version": "fixture-only", "available": True, "draw_probability": .52,
            "applied": False, "advice": "防平", "internal_secret": "private-model-artifact",
        }
        payload = public_prediction(self.result, now=self.clock)
        self.assertEqual(payload["draw_market_model"]["draw_probability"], .52)
        self.assertNotIn("private-model-artifact", json.dumps(payload))

    def test_unsealed_or_mutated_public_result_fails_closed(self):
        unqualified = dict(self.result)
        unqualified.pop("model_manifest")
        self.assertNotIn("final_probabilities", public_prediction(unqualified, now=self.clock))
        validate_for_publication(self.result, now=self.clock)
        self.result["final_probabilities"]["draw"] = .9
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["blocked_reason"], "sealed_decision_modified")

    def test_missing_optional_contract_chain_keeps_basic_prediction(self):
        self.result["market_snapshot"]["欧赔"].pop("latest_as_of")
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["publication_gate"]["status"], "HOLD")
        self.assertFalse(self.result["market_chain_gate"]["contract_verified"])
        self.assertNotIn("market_fetch_failure", self.result)

    def test_missing_future_identity_supplement_does_not_block(self):
        self.result["fixture_identity_gate"] = {"passed": False, "reason": "fixture_mapping_missing"}
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["publication_gate"]["status"], "HOLD")

    def test_current_fixture_conflict_still_blocks(self):
        self.result["fixture_identity_gate"] = {
            "passed": False, "reason": "fixture_mapping_identity_or_status_conflict"}
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["blocked_reason"], "fixture_mapping_identity_or_status_conflict")

    def test_missing_real_totals_still_blocks_without_contract(self):
        self.result["market_snapshot"].pop("大小球")
        validate_for_publication(self.result, now=self.clock)
        self.assertTrue(self.result["prediction_blocked"])
        self.assertIn("大小球", self.result["market_quality_gate"]["missing_markets"])

    def test_preview_crossing_kickoff_is_blocked(self):
        validate_for_publication(self.result, now=self.clock + timedelta(hours=2))
        self.assertEqual(self.result["blocked_reason"], "prediction_crossed_kickoff")
        self.assertNotIn("final_probabilities", public_prediction(self.result))

    def test_delivery_after_expiry_rechecks(self):
        self.result["expires_at"] = (self.clock + timedelta(minutes=1)).isoformat()
        validate_for_publication(self.result, now=self.clock)
        validate_for_publication(self.result, now=self.clock + timedelta(minutes=1))
        self.assertEqual(self.result["blocked_reason"], "publication_expired")

    def test_missing_risk_review_fails_closed(self):
        self.result.pop("betting_decision")
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["risk_decision"]["status"], "VETO")
        self.assertNotIn("final_probabilities", public_prediction(self.result))

    def test_risk_exception_fails_closed(self):
        with patch("domain.betting_decision.apply_betting_decision", side_effect=RuntimeError("offline")):
            complete_risk_review(self.result)
        self.assertTrue(self.result["prediction_blocked"])
        self.assertEqual(self.result["blocked_reason"], "risk_review_unavailable")

    def test_pending_consumption_is_not_terminally_reviewed_before_receipt(self):
        original = dict(self.result["final_probabilities"])
        self.result["inference_consumption_gate"] = {
            "passed": False, "reason": "inference_consumption_pending"}
        complete_risk_review(self.result, defer_publication=True)
        self.assertEqual(self.result["final_probabilities"], original)
        self.assertNotIn("publication_gate", self.result)
        validate_for_publication(self.result, now=self.clock)
        self.assertTrue(self.result["prediction_blocked"])
        self.assertEqual(self.result["blocked_reason"], "inference_consumption_unqualified")

    def test_deferred_risk_review_keeps_real_failures_blocked(self):
        with patch("domain.betting_decision.apply_betting_decision",
                   side_effect=RuntimeError("offline")):
            complete_risk_review(self.result, defer_publication=True)
        self.assertTrue(self.result["prediction_blocked"])
        self.assertEqual(self.result["blocked_reason"], "risk_review_unavailable")

    def test_unverified_identity_cannot_publish(self):
        self.result["market_snapshot"]["identity_verified"] = False
        validate_for_publication(self.result, now=self.clock)
        self.assertEqual(self.result["blocked_reason"], "unverified_market_identity")

    def test_invalid_input_cannot_reach_storage_or_cache(self):
        class Storage:
            def save_prediction_from_enhanced(self, *args):
                raise AssertionError("未合格输入不应进入归档")
        class Cache:
            def set(self, *args):
                raise AssertionError("未合格输入不应写缓存")
        with TemporaryDirectory() as directory:
            service = PredictionPersistenceService(directory, Cache(), Storage())
            result = {"prediction": "主胜", "home_team": "A", "away_team": "B"}
            service.persist_prediction("predict_match", {}, result, "premier_league")
            self.assertFalse(result["persisted"]["archived"])

    def test_nested_batch_blocked_result_is_projected(self):
        response = build_json_result("predict-fourteen-issue", {
            "predictions": [{"result": {"prediction_blocked": True, "blocked_reason": "missing",
                                       "model": {"prediction": "秘密方向"}}}]})
        self.assertNotIn("秘密方向", json.dumps(response, ensure_ascii=False))

    def test_temporal_rejection_keeps_market_failure_separate(self):
        now = datetime.now(BEIJING)
        result = {
            "match_date": now.date().isoformat(),
            "match_time": (now - timedelta(minutes=1)).strftime("%H:%M:%S"),
            "timestamp": (now - timedelta(minutes=2)).isoformat(),
            "market_snapshot": {"captured_at": (now - timedelta(minutes=3)).isoformat()},
        }
        enforce_persistence_time_gate(result)
        self.assertTrue(result["prediction_blocked"])
        self.assertEqual(result["blocked_reason"], "prediction_crossed_kickoff")
        self.assertNotIn("实时盘口刷新", result["market_quality_gate"]["missing_markets"])
        self.assertNotIn("market_fetch_failure", result)

    def test_blocked_public_json_drops_nested_inference_and_logs(self):
        result = {
            "prediction_blocked": True, "blocked_reason": "missing_full_real_market:大小球",
            "home_team": "A", "away_team": "B",
            "blocked_shadow_prediction": {"final_probabilities": {"draw": 0.314159}},
            "model_fusion_analysis": {"nested": {"prediction": "秘密方向"}},
            "candidate_execution_failure": {
                "provider": "fotmob", "status": "transient_error", "retryable": True,
                "error_type": "ConnectTimeout", "raw": "秘密方向 0.314159",
            },
        }
        payload = build_json_result(
            "predict-match", result, captured_stdout="秘密方向 0.314159",
            captured_stderr="model draw=0.314159",
        )
        text = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("0.314159", text)
        self.assertNotIn("秘密方向", text)
        self.assertNotIn("blocked_shadow_prediction", text)
        self.assertEqual(payload["data"]["home_team"], "A")
        self.assertEqual(payload["data"]["candidate_execution_failure"], {
            "provider": "fotmob", "status": "transient_error",
            "retryable": True, "error_type": "ConnectTimeout"})

    def test_non_prediction_command_preserves_diagnostic_payload(self):
        payload = build_json_result("health-check", {"components": ["storage"]}, "ready")
        self.assertEqual(payload["data"], {"components": ["storage"]})
        self.assertEqual(payload["captured_stdout"], "ready")


if __name__ == "__main__":
    unittest.main()
