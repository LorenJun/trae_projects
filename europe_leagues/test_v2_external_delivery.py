"""外部发送边界的隔离回归；不连接 webhook。"""
import json
import unittest
from datetime import timedelta
from unittest.mock import Mock, patch

import requests

from send_fourteen_issue_card import build_issue_card
import test_v2_delivery_operations as fixtures
from domain.external_delivery import deliver_prediction_completion, send_aggregate_card, _post_webhook


class ExternalDeliveryTest(unittest.TestCase):
    setUp = fixtures.DeliveryOperationsTest.setUp
    source = fixtures.DeliveryOperationsTest.source
    publication = fixtures.DeliveryOperationsTest.publication

    def test_chinese_payload_fits_wire_budget_without_ascii_expansion(self):
        payload = {"msg_type": "text", "content": {"text": "风控" * 2000}}
        self.assertGreater(len(json.dumps(payload).encode()), 20 * 1024)
        response = Mock(spec=requests.Response)
        response.json.return_value = {"code": 0}
        with patch("domain.external_delivery.requests.post", return_value=response) as post:
            self.assertTrue(_post_webhook("https://fixture.invalid", payload)["accepted"])
        body = post.call_args.kwargs["data"]
        self.assertLessEqual(len(body), 20 * 1024)
        self.assertEqual(json.loads(body), payload)

    def test_oversize_payload_rejected_before_network(self):
        with patch("domain.external_delivery.requests.post") as post:
            with self.assertRaisesRegex(ValueError, "webhook_payload_too_large"):
                _post_webhook("https://fixture.invalid",
                              {"content": {"text": "风控" * 4000}})
        post.assert_not_called()

    def test_completion_retries_rate_limit_on_same_outbox_and_reuses_acceptance(self):
        _, reference = self.publication()
        response = Mock()
        response.json.return_value = {"code": 0}
        source = self.entries(reference)[0]["result"]
        module = "domain.external_delivery"
        with patch(module + ".configured_webhook", return_value="https://fixture.invalid"), \
                patch(module + ".time.sleep"), \
                patch(module + ".requests.post", side_effect=[Mock(status_code=429), response]) as post:
            outcomes = [deliver_prediction_completion(self.root, source) for _ in range(2)]
        self.assertEqual([x["status"] for x in outcomes], ["ACCEPTED", "ACCEPTED"])
        self.assertEqual(outcomes[0]["outbox_id"], outcomes[1]["outbox_id"])
        self.assertEqual(post.call_count, 2)
        self.assertEqual(post.call_args_list[0].kwargs["data"], post.call_args_list[1].kwargs["data"])

    def test_blocked_issue_and_local_only_commands_do_not_resolve_webhook(self):
        with patch("domain.external_delivery.configured_webhook") as webhook:
            self.assertEqual(deliver_prediction_completion(self.root, {
                "success_count": 0, "match_count": 14, "blocked_count": 14}, issue=True)["status"], "SKIPPED")
            self.assertEqual(deliver_prediction_completion(self.root, {}, disabled=True)["status"], "SKIPPED")
        webhook.assert_not_called()

    def test_boolean_success_cannot_certify_message_receipt(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue(reference, channel="feishu_card", key="bool-receipt")
        calls = []

        def sender(channel, envelope, *, idempotency_key):
            calls.append(idempotency_key)
            return True

        result = publisher.deliver(outbox, sender, authorized_channels={"feishu_card"}, now=self.clock)
        self.assertEqual(result["status"], "CANCELLED")
        self.assertEqual(calls, [outbox])
        self.assertIsNone(self.records.list_records("delivery_event")[-1]["payload"]["receipt"])

    def test_fourteen_blocked_row_cannot_expose_shadow_conclusions(self):
        card = build_issue_card({"issue": "fixture-only", "predictions": [{
            "slot": 1, "league_name": "test", "home_team": "A", "away_team": "B",
            "result": {"prediction_blocked": True, "blocked_reason": "publication_expired",
                       "prediction": "主胜", "confidence": .99,
                       "final_probabilities": {"home_win": .99, "draw": .005, "away_win": .005},
                       "predicted_scores": ["8-7"]}}]}, "2099-01-01")
        body = json.dumps(card, ensure_ascii=False)
        self.assertNotIn("99.0%", body)
        self.assertNotIn("8-7", body)
        self.assertNotIn("强胆候选", body)
        self.assertIn("publication_expired", body)

    def entries(self, reference):
        return [{"slot": 1, "league_name": "test", "result": {
            **self.source(), "publication_record": reference}}]

    def test_webhook_accepted_once_has_no_fabricated_receipt(self):
        _, reference = self.publication()
        response = Mock(spec=requests.Response)
        response.json.return_value = {"code": 0}
        with patch("domain.external_delivery.requests.post", return_value=response) as post:
            for _ in range(2):
                self.assertTrue(send_aggregate_card(self.root, "https://fixture.invalid",
                    self.entries(reference), metadata={"layout": "enhanced", "match_date": "2099-01-01",
                                                       "league_name": "test"}))
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs["data"].decode("utf-8")
        self.assertNotIn("预测阻断", body)
        event = self.records.list_records("delivery_event")[-1]["payload"]
        self.assertEqual(event["status"], "ACCEPTED")
        self.assertEqual(event["receipt"], {"accepted": True, "confirmed": False})

    def test_render_reuses_projection_but_revocation_before_network_still_blocks(self):
        publisher, reference = self.publication()
        from feishu_enhanced_cards import FeishuEnhancedCardBuilder
        original = FeishuEnhancedCardBuilder._render_verified_prediction_card.__func__
        def render(cls, *args):
            card = original(cls, *args)
            publisher.revoke(reference["prediction_id"], reason="during_card_render")
            return card
        # display modules normally reload in long-running jobs; pin this test's injected renderer.
        with patch("importlib.reload", side_effect=lambda module: module), \
             patch.object(FeishuEnhancedCardBuilder, "_render_verified_prediction_card",
                          classmethod(render)), \
             patch("domain.external_delivery.requests.post") as post:
            outcome = send_aggregate_card(self.root, "https://fixture.invalid",
                self.entries(reference),
                metadata={"layout": "enhanced", "match_date": "2099-01-01", "league_name": "test"},
                return_outcome=True)
        self.assertEqual(outcome["status"], "CANCELLED")
        post.assert_not_called()

    def test_card_send_projects_aggregate_twice_without_builder_revalidation(self):
        publisher, reference = self.publication()
        from domain.publisher import Publisher
        original = Publisher.aggregate_envelope
        calls = []
        def project(instance, *args, **kwargs):
            calls.append(1)
            return original(instance, *args, **kwargs)
        response = Mock(spec=requests.Response)
        response.json.return_value = {"code": 0}
        with patch.object(Publisher, "aggregate_envelope", project), \
             patch("domain.external_delivery.requests.post", return_value=response):
            self.assertTrue(send_aggregate_card(self.root, "https://fixture.invalid",
                self.entries(reference),
                metadata={"layout": "enhanced", "match_date": "2099-01-01", "league_name": "test"}))
        self.assertEqual(len(calls), 2)

    def test_final_recomputation_crossing_deadline_prevents_network(self):
        _, reference = self.publication()
        from domain.publisher import Publisher
        original = Publisher.aggregate_envelope
        calls = []
        def project(instance, *args, **kwargs):
            envelope = original(instance, *args, **kwargs)
            calls.append(1)
            if len(calls) == 2:
                envelope["entries"][0]["result"]["expires_at"] = (
                    self.clock - timedelta(seconds=1)).isoformat()
            return envelope
        with patch.object(Publisher, "aggregate_envelope", project), \
             patch("domain.external_delivery.requests.post") as post:
            outcome = send_aggregate_card(self.root, "https://fixture.invalid",
                self.entries(reference),
                metadata={"layout": "enhanced", "match_date": "2099-01-01", "league_name": "test"},
                return_outcome=True)
        self.assertEqual(outcome["status"], "CANCELLED")
        post.assert_not_called()

    def test_timeout_is_unknown_and_cannot_automatically_repost(self):
        _, reference = self.publication()
        with patch("domain.external_delivery.requests.post",
                   side_effect=requests.exceptions.Timeout("private-token")) as post:
            for _ in range(2):
                self.assertFalse(send_aggregate_card(self.root, "https://fixture.invalid",
                    self.entries(reference), metadata={"layout": "standard", "match_date": "2099-01-01",
                                                       "league_name": "test"}))
        self.assertEqual(post.call_count, 1)
        events = self.records.list_records("delivery_event")
        self.assertEqual(events[-1]["payload"]["status"], "UNKNOWN")
        self.assertNotIn("private-token", json.dumps(events))

    def test_structured_resume_pins_unknown_request_despite_new_prediction_identity(self):
        _, reference = self.publication()
        prepared = []
        meta = {"layout": "standard", "match_date": "2099-01-01", "league_name": "test"}
        with patch("domain.external_delivery.requests.post",
                   side_effect=requests.exceptions.Timeout("private")) as post:
            first = send_aggregate_card(self.root, "https://fixture.invalid",
                self.entries(reference), metadata=meta, return_outcome=True,
                on_prepared=prepared.append)
            self.assertEqual(first["status"], "UNKNOWN")
            self.assertEqual(prepared, [first["outbox_id"]])
            # A newer identity must not create another request during recovery.
            second = send_aggregate_card(self.root, "https://fixture.invalid",
                [{"result": {"run_id": "new-reference"}}], metadata=meta,
                return_outcome=True, resume_outbox_id=prepared[0])
        self.assertEqual(second["status"], "UNKNOWN")
        self.assertEqual(first["outbox_id"], second["outbox_id"])
        post.assert_called_once()

    def test_checkpoint_failure_prevents_any_remote_attempt(self):
        _, reference = self.publication()
        with patch("domain.external_delivery.requests.post") as post:
            result = send_aggregate_card(self.root, "https://fixture.invalid",
                self.entries(reference),
                metadata={"layout": "standard", "match_date": "2099-01-01", "league_name": "test"},
                return_outcome=True, on_prepared=Mock(side_effect=OSError("disk")))
        self.assertEqual(result["status"], "CANCELLED")
        post.assert_not_called()

    def test_aggregate_revocation_cancels_before_sender(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue_aggregate(self.entries(reference), channel="fixture", key="bundle",
                                            metadata={}, now=self.clock)
        publisher.revoke(reference["prediction_id"], reason="changed", now=self.clock)
        sender = Mock()
        outcome = publisher.deliver(outbox, sender, authorized_channels={"fixture"}, now=self.clock)
        self.assertEqual(outcome["status"], "CANCELLED")
        sender.assert_not_called()

    def test_aggregate_expiry_cancels_before_sender(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue_aggregate(self.entries(reference), channel="fixture", key="bundle",
                                            metadata={}, now=self.clock)
        sender = Mock()
        outcome = publisher.deliver(outbox, sender, authorized_channels={"fixture"},
                                    now=self.clock + timedelta(minutes=11))
        self.assertEqual(outcome["status"], "CANCELLED")
        sender.assert_not_called()

    def test_blocked_only_bundle_sends_reason_without_shadow_and_deduplicates(self):
        entries = [{"slot": 1, "league_name": "test", "result": {
            "home_team": "A", "away_team": "B", "prediction_blocked": True,
            "blocked_reason": "market_chain_unverified", "confidence": .99, "prediction": "主胜"}}]
        response = Mock(spec=requests.Response)
        response.json.return_value = {"code": 0}
        with patch("domain.external_delivery.requests.post", return_value=response) as post:
            for _ in range(2):
                self.assertTrue(send_aggregate_card(self.root, "https://fixture.invalid", entries,
                    metadata={"layout": "fourteen", "issue": "fixture", "match_date": "2099-01-01"}))
        self.assertEqual(post.call_count, 1)
        body = post.call_args.kwargs["data"].decode("utf-8")
        self.assertIn("market_chain_unverified", body)
        self.assertNotIn("99.0%", body)
        self.assertNotIn("强胆候选", body)

    def test_crashed_webhook_lease_requires_reconciliation(self):
        publisher, reference = self.publication()
        outbox = publisher.enqueue_aggregate(self.entries(reference), channel="fixture", key="bundle",
                                            metadata={}, now=self.clock)
        with self.records.transaction() as connection:
            connection.execute("UPDATE outbox SET status='SENDING',lease_until=? WHERE id=?",
                               ((self.clock - timedelta(minutes=1)).isoformat(), outbox))
        sender = Mock()
        result = publisher.deliver(outbox, sender, authorized_channels={"fixture"}, now=self.clock)
        self.assertEqual(result["status"], "UNKNOWN")
        sender.assert_not_called()

    def test_screenshot_revocation_during_render_prevents_upload_and_message(self):
        publisher, reference = self.publication()

        def render(*args, **kwargs):
            publisher.revoke(reference["prediction_id"], reason="during_render")
            return True

        with patch.dict("os.environ", {"FEISHU_APP_ID": "fixture", "FEISHU_APP_SECRET": "fixture"}), \
                patch("feishu_image_sender.get_tenant_access_token", return_value="fixture"), \
                patch("feishu_image_sender.screenshot_html", side_effect=render) as screenshot, \
                patch("feishu_image_sender.upload_image") as upload, \
                patch("domain.external_delivery.requests.post") as post:
            result = send_aggregate_card(self.root, "https://fixture.invalid", self.entries(reference),
                metadata={"layout": "screenshot", "league": "test", "match_date": "2099-01-01"})
        self.assertFalse(result)
        screenshot.assert_called_once()
        upload.assert_not_called()
        post.assert_not_called()
        self.assertEqual(self.records.list_records("delivery_event")[-1]["payload"]["status"], "CANCELLED")

    def test_screenshot_revocation_during_upload_prevents_webhook(self):
        publisher, reference = self.publication()

        def upload(*args, **kwargs):
            publisher.revoke(reference["prediction_id"], reason="during_upload")
            return "fixture-image"

        with patch.dict("os.environ", {"FEISHU_APP_ID": "fixture", "FEISHU_APP_SECRET": "fixture"}), \
                patch("feishu_image_sender.get_tenant_access_token", return_value="fixture"), \
                patch("feishu_image_sender.screenshot_html", return_value=True), \
                patch("feishu_image_sender.upload_image", side_effect=upload) as upload_call, \
                patch("domain.external_delivery.requests.post") as post:
            self.assertFalse(send_aggregate_card(self.root, "https://fixture.invalid", self.entries(reference),
                metadata={"layout": "screenshot", "league": "test", "match_date": "2099-01-01"}))
        upload_call.assert_called_once()
        post.assert_not_called()

    def test_screenshot_preparation_can_retry_without_duplicating_remote_message(self):
        _, reference = self.publication()
        metadata = {"layout": "screenshot", "league": "test", "match_date": "2099-01-01"}
        with patch.dict("os.environ", {}, clear=True), patch("domain.external_delivery.requests.post") as post:
            self.assertFalse(send_aggregate_card(self.root, "https://fixture.invalid",
                                                self.entries(reference), metadata=metadata))
        post.assert_not_called()
        self.assertEqual(self.records.list_records("delivery_event")[-1]["payload"]["status"], "RETRYABLE")
        response = Mock(spec=requests.Response)
        response.json.return_value = {"code": 0}
        with patch.dict("os.environ", {"FEISHU_APP_ID": "fixture", "FEISHU_APP_SECRET": "fixture"}), \
                patch("feishu_image_sender.get_tenant_access_token", return_value="fixture"), \
                patch("feishu_image_sender.screenshot_html", return_value=True), \
                patch("feishu_image_sender.upload_image", return_value="fixture-image"), \
                patch("domain.external_delivery.requests.post", return_value=response) as post:
            for _ in range(2):
                self.assertTrue(send_aggregate_card(self.root, "https://fixture.invalid",
                                                   self.entries(reference), metadata=metadata))
        self.assertEqual(post.call_count, 1)
        self.assertEqual(json.loads(post.call_args.kwargs["data"])["msg_type"], "image")
        self.assertEqual(self.records.list_records("delivery_event")[-1]["payload"]["status"], "ACCEPTED")


if __name__ == "__main__":
    unittest.main()
