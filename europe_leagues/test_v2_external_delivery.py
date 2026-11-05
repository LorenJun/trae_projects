"""外部发送边界的隔离回归；不连接 webhook。"""
import json
import unittest
from datetime import timedelta
from unittest.mock import Mock, patch

import requests

from send_fourteen_issue_card import build_issue_card
import test_v2_delivery_operations as fixtures
from domain.external_delivery import send_aggregate_card


class ExternalDeliveryTest(unittest.TestCase):
    setUp = fixtures.DeliveryOperationsTest.setUp
    source = fixtures.DeliveryOperationsTest.source
    publication = fixtures.DeliveryOperationsTest.publication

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
        body = json.dumps(post.call_args.kwargs["json"], ensure_ascii=False)
        self.assertNotIn("预测阻断", body)
        event = self.records.list_records("delivery_event")[-1]["payload"]
        self.assertEqual(event["status"], "ACCEPTED")
        self.assertEqual(event["receipt"], {"accepted": True, "confirmed": False})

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
        body = json.dumps(post.call_args.kwargs["json"], ensure_ascii=False)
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
        self.assertEqual(post.call_args.kwargs["json"]["msg_type"], "image")
        self.assertEqual(self.records.list_records("delivery_event")[-1]["payload"]["status"], "ACCEPTED")


if __name__ == "__main__":
    unittest.main()
