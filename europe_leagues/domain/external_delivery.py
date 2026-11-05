"""预测卡片持久队列适配；Webhook接受不是消息收据，不自动重投不确定请求。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from domain.publisher import Publisher, DeliveryPreparationUnavailable
from storage.revisions import digest


def _post_webhook(webhook, payload):
    try:
        response = requests.post(webhook, json=payload,
                                 headers={"Content-Type": "application/json"}, timeout=30)
        response.raise_for_status()
        result = response.json()
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
        raise TimeoutError("remote_acceptance_unknown") from exc
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise ConnectionError("remote_acceptance_unknown") from exc
    if not isinstance(result, dict) or type(result.get("code")) is not int or result["code"] != 0:
        raise ValueError("webhook_rejected")
    return {"accepted": True, "confirmed": False}


def send_aggregate_card(base_dir, webhook, entries, *, metadata):
    """调用本函数代表调用方已获该外部通道授权；本函数不读取/打印凭证。"""
    if not entries:
        return False
    publisher = Publisher(base_dir)
    channel = "feishu_webhook:" + digest(webhook)
    # 同一目的地、版本集合和版式对应同一请求；时间戳展示不生成新请求。
    identities = []
    for entry in entries:
        source = entry.get("result") or {}
        reference = source.get("publication_record") or {}
        identities.append([entry.get("slot"), source.get("prediction_id") or source.get("run_id"),
                           source.get("publication_record_id") or reference.get("record_id"),
                           source.get("fixture_id"), source.get("home_team"), source.get("away_team"),
                           source.get("blocked_reason") if source.get("prediction_blocked") else None,
                           source.get("candidate_trial_refs")])
    key = digest([channel, metadata, identities])
    try:
        outbox = publisher.enqueue_aggregate(entries, channel=channel, key=key, metadata=metadata)

        def sender(target, aggregate, *, idempotency_key):
            if target != channel:
                raise ValueError("webhook_destination_mismatch")
            # 发送前最后重读全部成员，覆盖队列等待与卡片构建前的失效窗口。
            records = publisher.records.history("delivery_request", idempotency_key)
            payload = records[-1]["payload"]
            latest = publisher.aggregate_envelope(payload)
            if latest is None:
                raise ValueError("aggregate_publication_no_longer_current")
            meta = latest["metadata"]
            if meta.get("layout") == "screenshot":
                from presentation.prediction_html import render_delivery_card, render_html
                from feishu_image_sender import send_html_screenshot
                with TemporaryDirectory(prefix="prediction-delivery-") as temporary:
                    path = Path(temporary) / "prediction.html"
                    rows = latest["entries"]
                    cards = [render_delivery_card(item["result"], index, len(rows), base_dir=base_dir)
                             for index, item in enumerate(rows, 1)]
                    path.write_text(render_html(meta["league"], meta["match_date"], cards), encoding="utf-8")
                    ok, reason = send_html_screenshot(path, webhook,
                        publication_guard=lambda: publisher.aggregate_envelope(payload) is not None,
                        message_sender=lambda image_key: _post_webhook(
                            webhook, {"msg_type": "image", "content": {"image_key": image_key}}))
                    if not ok:
                        if reason != "publication_invalid":
                            raise DeliveryPreparationUnavailable("screenshot_preparation_unavailable")
                        raise ValueError("screenshot_delivery_unconfirmed")
                return {"accepted": True, "confirmed": False}
            elif meta.get("layout") == "fourteen":
                from send_fourteen_issue_card import build_issue_card
                report = {"issue": meta["issue"], "predictions": [
                    {**item, "home_team": item["result"].get("home_team"),
                     "away_team": item["result"].get("away_team")} for item in latest["entries"]]}
                card = build_issue_card(report, meta["match_date"], base_dir=base_dir)
            else:
                from feishu_enhanced_cards import FeishuEnhancedCardBuilder
                from feishu_card_sender import FeishuCardBuilder
                builder = (FeishuCardBuilder.build_prediction_card if meta.get("layout") == "standard"
                           else FeishuEnhancedCardBuilder.build_enhanced_prediction_card)
                card = builder(meta["match_date"], meta["league_name"],
                               [item["result"] for item in latest["entries"]], base_dir=base_dir)
            if publisher.aggregate_envelope(payload) is None:
                raise ValueError("aggregate_expired_during_render")
            return _post_webhook(webhook, {"msg_type": "interactive", "card": card})

        outcome = publisher.deliver(outbox, sender, authorized_channels={channel})
        return outcome["status"] in ("ACCEPTED", "DELIVERED")
    except Exception:
        return False
