"""预测卡片持久队列适配；Webhook接受不是消息收据，不自动重投不确定请求。"""
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory

import requests

from domain.publisher import Publisher, DeliveryPreparationUnavailable
from domain.prediction_evidence import BEIJING, parse_time
from storage.revisions import digest


def configured_webhook(base_dir):
    """使用与调度 wrapper 相同的本机凭证，不向日志输出。"""
    configured = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
    if configured:
        return configured
    credentials = Path(base_dir) / "feishu_credentials.sh"
    if not credentials.is_file():
        return ""
    try:
        process = subprocess.run(
            ["/bin/bash", "-c", '. "$1" >/dev/null && printf "%s" "$FEISHU_WEBHOOK_URL"',
             "prediction-delivery", str(credentials)],
            capture_output=True, text=True, timeout=5, check=False)
        return process.stdout.strip() if process.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def delivery_loop(attempt):
    """仅重试已确认可重试的状态，始终复用同一个交付请求。"""
    for index in range(3):
        outcome = attempt()
        if outcome["status"] != "RETRYABLE" or index == 2:
            return outcome
        time.sleep(2 ** index)


def _encode_webhook_payload(payload):
    """飞书自定义机器人请求不超过20KB；编码字节与网络请求完全一致。"""
    body = json.dumps(payload, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")
    if len(body) > 20 * 1024:
        raise ValueError("webhook_payload_too_large")
    return body


def _post_webhook(webhook, payload):
    body = _encode_webhook_payload(payload)
    try:
        response = requests.post(webhook, data=body,
                                 headers={"Content-Type": "application/json"}, timeout=30)
        if getattr(response, "status_code", None) == 429:
            raise DeliveryPreparationUnavailable("webhook_rate_limited")
        response.raise_for_status()
        result = response.json()
    except (requests.exceptions.Timeout, requests.exceptions.ConnectionError) as exc:
        raise TimeoutError("remote_acceptance_unknown") from exc
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise ConnectionError("remote_acceptance_unknown") from exc
    if not isinstance(result, dict) or type(result.get("code")) is not int or result["code"] != 0:
        raise ValueError("webhook_rejected")
    return {"accepted": True, "confirmed": False}


def deliver_prediction_completion(base_dir, result, *, issue=False, disabled=False):
    """手动 CLI 交付入口。只消费本次预测，不在发送阶段重跑模型。"""
    if disabled:
        return {"status": "SKIPPED", "error": "delivery_disabled"}
    try:
        from domain.publication import delivery_prediction

        trial = result.get("execution_policy") == "user_authorized_issue_market_trial_v1"
        if issue:
            entries = result.get("predictions") or []
            if not (result.get("success_count") == result.get("match_count") == len(entries) == 14
                    and not result.get("blocked_count") and not result.get("error_count")
                    and result.get("state", "complete") == "complete"
                    and not result.get("pending_slots") and not result.get("resume_requested")):
                return {"status": "SKIPPED", "error": "issue_not_complete_and_fresh"}
            dates = sorted({item["match_date"] for item in entries if item.get("match_date")})
            metadata = {"layout": "fourteen", "issue": result["issue"], "match_date": "、".join(dates)}
        else:
            entries = [{"result": result}]
            metadata = {"layout": "standard", "match_date": result.get("match_date"),
                        "league_name": result.get("league_name") or result.get("league_code")}
        if not trial:
            for entry in entries:
                current = delivery_prediction(entry["result"], base_dir=base_dir)
                if current.get("candidate_delivery_status") == "complete":
                    continue
                if (current.get("prediction_blocked") or not current.get("publication_record_id")
                        or current.get("is_current") is not True):
                    return {"status": "SKIPPED", "error": "no_current_deliverable_prediction"}
        webhook = configured_webhook(base_dir)
        if not webhook:
            return {"status": "CANCELLED", "error": "feishu_webhook_missing"}
        if trial:
            from send_fourteen_issue_card import deliver_trial_report
            return deliver_trial_report(result, webhook, base_dir=base_dir, match_date=metadata["match_date"])
        outbox = None

        def attempt():
            nonlocal outbox
            outcome = send_aggregate_card(base_dir, webhook, entries, metadata=metadata,
                                          return_outcome=True, resume_outbox_id=outbox)
            outbox = outcome.get("outbox_id") or outbox
            return outcome

        return delivery_loop(attempt)
    except Exception as exc:
        return {"status": "CANCELLED", "error": type(exc).__name__}


def send_aggregate_card(base_dir, webhook, entries, *, metadata,
                        return_outcome=False, on_prepared=None, resume_outbox_id=None):
    """调用本函数代表调用方已获该外部通道授权；本函数不读取/打印凭证。"""
    def finish(outcome):
        return outcome if return_outcome else outcome["status"] in ("ACCEPTED", "DELIVERED")
    if not entries:
        return finish({"status": "CANCELLED", "error": "empty_entries"})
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
        if resume_outbox_id:
            history = publisher.records.history("delivery_request", resume_outbox_id)
            if not history or history[-1]["payload"].get("channel") != channel:
                raise ValueError("delivery_resume_destination_mismatch")
            outbox = resume_outbox_id
        else:
            outbox = publisher.enqueue_aggregate(entries, channel=channel, key=key, metadata=metadata)
        if on_prepared:
            on_prepared(outbox)

        def sender(target, aggregate, *, idempotency_key):
            if target != channel:
                raise ValueError("webhook_destination_mismatch")
            # deliver已重读全部成员；排版消费该次投影，网络前仍复核。
            records = publisher.records.history("delivery_request", idempotency_key)
            payload = records[-1]["payload"]
            latest = aggregate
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
                # 长轮次可能跨过排版更新；仅刷新显示模块，不重载模型或预测回执。
                from importlib import reload
                import feishu_prediction_layout
                import feishu_enhanced_cards
                reload(feishu_prediction_layout)
                reload(feishu_enhanced_cards)
                from feishu_enhanced_cards import FeishuEnhancedCardBuilder
                # standard入口同样使用增强版式；保留公共builder的独立验证契约。
                builder = FeishuEnhancedCardBuilder._render_verified_prediction_card
                card = builder(meta["match_date"], meta["league_name"],
                               [item["result"] for item in latest["entries"]])
            final = publisher.aggregate_envelope(payload)
            if final is None:
                raise ValueError("aggregate_expired_during_render")
            # 完整复算自身也可能跨过开球；在网络前用真实时钟补查冻结期限。
            clock = datetime.now(BEIJING)
            for item in final["entries"]:
                result = item["result"]
                if result.get("prediction_blocked") and result.get("candidate_delivery_status") != "complete":
                    continue
                expiry = parse_time(result.get("expires_at") or result.get("deadline"))
                if expiry and clock >= expiry:
                    raise ValueError("aggregate_expired_during_final_validation")
            return _post_webhook(webhook, {"msg_type": "interactive", "card": card})

        outcome = publisher.deliver(outbox, sender, authorized_channels={channel})
        return finish({**outcome, "outbox_id": outbox})
    except Exception as exc:
        return finish({"status": "CANCELLED", "error": type(exc).__name__})
