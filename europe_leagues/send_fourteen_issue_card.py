#!/usr/bin/env python3
"""把足彩14场某期的预测结果推送为一张飞书汇总卡片。

默认重新抓取最新盘口/阵容快照（force_refresh_odds=True），
从 analyze_issue_as_json 拿到结构化结果后，构建一张紧凑的 14 场汇总卡片。

用法:
    source feishu_credentials.sh
    python3 send_fourteen_issue_card.py --issue 26116
"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import domain.fourteen_issue_prediction as fip

EUROPE_LEAGUES_ROOT = os.path.dirname(os.path.abspath(__file__))

def _build_rows(report: Dict[str, Any], *, base_dir=None, verified_trial=False) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for item in report.get("predictions", []):
        if not isinstance(item, dict):
            continue
        base = {
            "slot": item.get("slot"),
            "league": str(item.get("league_name") or "-"),
            "match": f"{item.get('home_team')} vs {item.get('away_team')}",
            "mode": str(item.get("mode") or "-"),
            "match_time": item.get("match_time") or "时间待核实",
        }
        if item.get("error"):
            base.update({"prediction": "抓取失败", "confidence": 0.0, "error": item["error"]})
            rows.append(base)
            continue
        from domain.publication import delivery_prediction
        source = item.get("result") if isinstance(item.get("result"), dict) else {}
        result = deepcopy(source) if verified_trial else delivery_prediction(source, base_dir=base_dir)
        base["match"] = f"{result.get('home_team') or item.get('home_team')} vs {result.get('away_team') or item.get('away_team')}"
        if result.get("prediction_blocked"):
            base.update(blocked=True, prediction="阻断", confidence=0.0,
                        blocked_reason=result.get("blocked_reason") or "publication_rejected")
            rows.append(base)
            continue
        probs = fip._final_probabilities(result)
        ou = fip._ou_detail(result)
        prediction = fip._prediction_label(result)
        confidence = fip._confidence_value(result)
        from feishu_prediction_layout import compact_risk_text, compact_score_text, compact_score_protection
        from domain.favorite_anomaly import display_lines
        experience = (result.get("paired_odds_adjustment") or {}).get("two_step_experience") or {}
        policy = result.get("selection_policy") or {}
        alert = result.get("important_upset_alert") or {}
        risk = result.get("upset_potential") or {}
        base.update(
            {
                "prediction": prediction,
                "confidence": confidence,
                "probs": probs,
                "ou": ou,
                "score": compact_score_text(result),
                "score_protection": compact_score_protection(result),
                "upset_level": alert.get("severity") or risk.get("level"),
                "upset_score": policy.get("risk_index", risk.get("index", 0)),
                "triple_cover": len(set(policy.get("required_cover_codes") or [])) == 3,
                "advice": fip._selection_advice(result),
                "blocked": bool(result.get("prediction_blocked")),
                "single_allowed": (result.get("selection_policy") or {}).get("single_allowed") is True,
                "risk_text": compact_risk_text(result),
                "experience_applied": bool(experience.get("applied")),
                "favorite_data_text": "\n".join(display_lines(result)),
            }
        )
        rows.append(base)
    rows.sort(key=lambda r: (r.get("slot") or 99))
    return rows


def _ou_text(ou: Dict[str, Any]) -> str:
    if not ou or not ou.get("available"):
        return "盘口缺失"
    line = ou.get("line")
    line_label = f"{float(line):g}" if isinstance(line, (int, float)) else "?"
    if ou.get("neutral"):
        return f"中性{line_label}，不下注"
    conf = float(ou.get("confidence") or 0.0)
    suffix = ("盘口权重" if ou.get("probability_semantics") == "price_implied_weight" else
              "复盘候选权重" if ou.get("probability_semantics") == "review_adjusted_stake_weight" else "概率")
    return f"{ou.get('direction')}{line_label}({suffix}{conf:.0%})"


def build_issue_card(report: Dict[str, Any], match_date: str, *, base_dir=None,
                     scope_date=None) -> Dict[str, Any]:
    trial = report.get("execution_policy") == "user_authorized_issue_market_trial_v1"
    if trial:
        from domain.fourteen_market_trial import verified_delivery_report
        report = verified_delivery_report(report, base_dir=base_dir or EUROPE_LEAGUES_ROOT,
                                          scope_date=scope_date)
    return _render_issue_card(report, match_date, base_dir=base_dir, verified_trial=trial)


def _render_issue_card(report, match_date, *, base_dir=None, verified_trial=False):
    """纯排版；正式发送入口必须先完成 build_issue_card 的时效与冻结复核。"""
    issue = report.get("issue")
    trial = verified_trial
    rows = _build_rows(report, base_dir=base_dir, verified_trial=trial)
    ok_rows = [r for r in rows if not r.get("error") and not r.get("blocked")]
    home_wins = sum(1 for r in ok_rows if r["prediction"] == "主胜")
    draws = sum(1 for r in ok_rows if r["prediction"] == "平局")
    away_wins = sum(1 for r in ok_rows if r["prediction"] == "客胜")
    elements: List[Dict[str, Any]] = []
    if trial:
        elements.append({"tag": "div", "text": {"tag": "lark_md", "content":
            "**授权盘口试运行 · 未完成生产验收**\n"
            f"采集批次：{str(report['generated_at']).replace('T', ' ')[:19]} · 三盘已复核"}})
        if report.get("delivery_scope"):
            elements.append({"tag": "div", "text": {"tag": "lark_md", "content":
                ("**发送范围**：指定北京夜间全部欧国联；其他日期及其他赛事不在本次范围。\n"
                 if str(report["delivery_scope"].get("match_date", "")).startswith("night:")
                 else "**发送范围**：已核验范围内全部未开赛场次；此前已开球场次排除。\n") +
                ("历史边界：前日同赛事核验复盘参与有界候选调整，尚未证明准确率改善。"
                 if any((item.get("result", {}).get("review_learning") or {}).get("applied")
                        for item in report["predictions"])
                 else "历史边界：本期仍为未校准盘口试运行，历史命中不用于调高本次概率。")}})
    elements.append(
        {
            "tag": "div",
            "fields": [
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": f"**首选分布**\n主 {home_wins} · 平 {draws} · 客 {away_wins}",
                    },
                },
                {
                    "is_short": True,
                    "text": {
                        "tag": "lark_md",
                        "content": "**三向保护**\n" + ("、".join(
                            f"#{r['slot']}" for r in sorted(ok_rows, key=lambda r: r.get("upset_score", 0), reverse=True)
                            if r.get("triple_cover")) or "按逐场保护"),
                    },
                },
            ],
            "padding": "12px 0",
            "background_style": "grey",
        }
    )

    # 逐场紧凑行
    from feishu_prediction_layout import short
    for r in rows:
        source_item = next((item for item in report.get("predictions", [])
                            if item.get("slot") == r["slot"]), {})
        date_label = str(source_item.get("match_date") or "")[5:]
        head = f"**第{r['slot']}场 {r['match']}**\n{r['league']} · {date_label} {r['match_time']}"
        if r.get("error"):
            elements.append(
                {
                    "tag": "div",
                    "text": {"tag": "lark_md", "content": f"{head}\n⚠️ 抓取失败：{short(r['error'], 160)}"},
                    "padding": "6px 0",
                }
            )
            continue
        if r.get("blocked"):
            elements.append({
                "tag": "div", "text": {"tag": "lark_md",
                "content": f"{head}\n⚠️ 预测阻断 · 禁止下注：{short(r['blocked_reason'], 160)}"},
                "padding": "6px 0"})
            continue
        line2 = (
            f"主/平/客 **{r['probs'].get('主胜', 0):.1%} / "
            f"{r['probs'].get('平局', 0):.1%} / {r['probs'].get('客胜', 0):.1%}**\n"
            f"首选 **{r['prediction']}**\n"
            f"比分 {r['score']}\n"
            f"大小球 {_ou_text(r.get('ou'))}"
            + ("\n" + r["score_protection"] if r.get("score_protection") else "")
            + (" · 含经验修正" if r.get("experience_applied") else "")
            + ("\n" + r["favorite_data_text"] if r.get("favorite_data_text") else "")
        )
        line3 = r["risk_text"]
        elements.append(
            {
                "tag": "div",
                "text": {"tag": "lark_md", "content": f"{head}\n{line2}\n{line3}"},
                "padding": "6px 0",
            }
        )

    elements.append(
        {
            "tag": "div",
            "text": {
                "tag": "lark_md",
                "content": (
                    "3主胜 · 1平局 · 0客胜；风险为评分。\n"
                    + ("胜平负未校准；新比分为未校准盘口分布全局前三，保护比分另列；旧模板仅供排名。大小球百分比为盘口权重。\n" if trial else "")
                    + "详细盘口、历史样本与修正量见配套报告。"
                ),
            },
            "padding": "12px 0 0 0",
        }
    )

    return {
        "config": {"wide_screen_mode": True, "enable_forward": True},
        "header": {
            "title": {"tag": "plain_text", "content": f"足彩14场 · 第{issue}期"},
            "subtitle": {"tag": "plain_text", "content": f"{match_date} · {len(rows)}场"},
            "template": "purple",
        },
        "elements": elements,
    }


def _trial_delivery_members(report):
    return sorted([
        {"slot": item["slot"], "match_id": item["match_id"],
         "decision_reference": deepcopy(item["decision_reference"])}
        for item in report["predictions"]
    ], key=lambda member: member["slot"])


def _trial_delivery_receipt(directory, destination_digest, scope_date):
    from storage.revisions import digest
    return directory / f"feishu_delivery_{destination_digest}_{digest(scope_date)}.json"


def deliver_trial_report(report, webhook, *, base_dir, match_date, scope_date=None):
    """回执绑定冻结成员及目的地；同run/目的地跨范围串行且未知请求不重投。"""
    from domain.fourteen_market_trial import (
        _atomic_write, check_delivery_deadlines, verified_delivery_report,
    )
    from domain.external_delivery import (
        DeliveryPreparationUnavailable, _encode_webhook_payload, _post_webhook, delivery_loop,
    )
    from storage.revisions import digest
    from domain.prediction_evidence import BEIJING

    report = deepcopy(report)
    directory = Path(report["evidence_dir"]).resolve()
    expected = Path(base_dir).resolve() / ".okooo-scraper/snapshots/runtime_only/trial_runs" / report["issue"]
    if directory.parent != expected or directory.name != report["run_id"]:
        raise ValueError("trial_delivery_evidence_directory_invalid")
    if scope_date and ("/" in scope_date or "\\" in scope_date):
        raise ValueError("trial_delivery_scope_invalid")
    if not isinstance(webhook, str) or not webhook:
        raise ValueError("trial_delivery_destination_missing")
    destination = digest(webhook)
    # Completion callers attach this mutable delivery outcome to the frozen report.
    report_digest = digest({key: value for key, value in report.items() if key != "feishu_delivery"})
    receipt = _trial_delivery_receipt(directory, destination, scope_date)
    with (directory / f"feishu_delivery_{destination}.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        accepted = {}
        uncertain = {}
        member_attempts = {}
        scope_attempts = 0
        previous_receipt = None
        exact_outcome = None
        for path in sorted(directory.glob("feishu_delivery*.json")):
            unknown = {"status": "UNKNOWN", "receipt_path": str(path),
                       "error": "trial_delivery_receipt_binding_invalid"}
            try:
                prior = json.loads(path.read_text(encoding="utf-8"))
                if (not isinstance(prior, dict)
                        or prior.get("schema") not in {
                            "fourteen_trial_delivery_v1", "fourteen_trial_delivery_v2"}
                        or not isinstance(prior.get("destination_digest"), str)
                        or len(prior["destination_digest"]) != 64
                        or "scope_date" not in prior
                        or path != _trial_delivery_receipt(
                            directory, prior["destination_digest"], prior["scope_date"])):
                    return unknown
                if prior["destination_digest"] != destination:
                    continue
                if (prior.get("run_id") != report["run_id"]
                        or prior.get("run_reference") != report.get("trial_run_reference")
                        or prior.get("report_digest") != report_digest):
                    return unknown
                validated_at = datetime.fromisoformat(prior["validated_at"])
                if validated_at.tzinfo is None or validated_at > datetime.now(BEIJING):
                    return unknown
                # Replay the already-validated report at its recorded validation time.
                # This verifies references/files, not current permission to send again.
                previous = verified_delivery_report(
                    report, base_dir=base_dir, now=validated_at, scope_date=prior["scope_date"])
                members = _trial_delivery_members(previous)
                if prior.get("members") != members or not members:
                    return unknown
                status = prior.get("status")
                if status not in {"accepted", "sending", "unknown", "retryable", "cancelled"}:
                    return unknown
                count = prior.get("attempt_count")
                if ("attempt_count" in prior and
                        (type(count) is not int or not 1 <= count <= 3)):
                    return unknown
                # An uncounted retryable request has no provable remaining budget.
                if status == "retryable" and count is None:
                    status = "unknown"
                elif prior["schema"] == "fourteen_trial_delivery_v2" and count is None:
                    return unknown
                # Counts belong to this receipt's POSTs, not a copied cross-scope total.
                for member in members:
                    key = digest(member)
                    member_attempts[key] = member_attempts.get(key, 0) + (count or 0)
                if path == receipt:
                    scope_attempts = count or 0
                    previous_receipt = path.read_text(encoding="utf-8")
                if prior["scope_date"] == scope_date and status in {"accepted", "cancelled"}:
                    exact_outcome = {"status": status.upper(), "receipt_path": str(path)}
                if prior["scope_date"] == scope_date and status in {"sending", "unknown"}:
                    exact_outcome = {"status": "UNKNOWN", "receipt_path": str(path)}
                target = accepted if status == "accepted" else uncertain
                if status in {"accepted", "sending", "unknown"}:
                    for member in members:
                        target[digest(member)] = str(path)
            except (KeyError, TypeError, ValueError, OSError):
                return unknown
        if exact_outcome:
            return exact_outcome

        validated_at = datetime.now(BEIJING)
        selected = verified_delivery_report(
            report, base_dir=base_dir, now=validated_at, scope_date=scope_date)
        members = _trial_delivery_members(selected)
        requested = {digest(member) for member in members}
        unknown_overlap = requested & uncertain.keys()
        accepted_overlap = requested & accepted.keys()
        overlap = unknown_overlap | accepted_overlap
        if overlap:
            references = sorted({(uncertain if key in uncertain else accepted)[key]
                                 for key in overlap})
            if not unknown_overlap and accepted_overlap == requested:
                return {"status": "ACCEPTED", "receipt_path": references[0],
                        "receipt_paths": references}
            return {"status": "UNKNOWN" if unknown_overlap else "BLOCKED",
                    "error": "trial_delivery_member_overlap", "receipt_path": references[0],
                    "receipt_paths": references,
                    "overlapping_slots": [member["slot"] for member in members
                                          if digest(member) in overlap],
                    "remaining_slots": [member["slot"] for member in members
                                        if digest(member) not in overlap]}

        def exhausted_outcome():
            return {"status": "BLOCKED", "error": "trial_delivery_attempts_exhausted",
                    **({"receipt_path": str(receipt)} if receipt.exists() else {}),
                    "exhausted_slots": [member["slot"] for member in members
                                        if member_attempts.get(digest(member), 0) >= 3]}

        if any(member_attempts.get(key, 0) >= 3 for key in requested):
            return exhausted_outcome()
        card = _render_issue_card(selected, match_date, base_dir=base_dir, verified_trial=True)
        payload = {"msg_type": "interactive", "card": card}
        _encode_webhook_payload(payload)
        binding = {"schema": "fourteen_trial_delivery_v2", "run_id": report["run_id"],
                   "destination_digest": destination,
                   "run_reference": report["trial_run_reference"],
                   "report_digest": report_digest, "scope_date": scope_date,
                   "members": members, "validated_at": validated_at.isoformat()}

        def attempt():
            nonlocal scope_attempts, previous_receipt
            if any(member_attempts.get(key, 0) >= 3 for key in requested):
                return exhausted_outcome()
            check_delivery_deadlines(selected)
            sending = {**binding, "status": "sending", "attempt_count": scope_attempts + 1}
            _atomic_write(receipt, json.dumps(sending))
            try:
                check_delivery_deadlines(selected)
            except ValueError:
                # No POST occurred: do not leave an uncertain reservation or consume budget.
                if previous_receipt is None:
                    receipt.unlink()
                else:
                    _atomic_write(receipt, previous_receipt)
                raise
            scope_attempts += 1
            for key in requested:
                member_attempts[key] = member_attempts.get(key, 0) + 1
            try:
                outcome = _post_webhook(webhook, payload)
            except DeliveryPreparationUnavailable:
                status, details = "retryable", {"error": "webhook_rate_limited"}
            except ValueError:
                status, details = "cancelled", {"error": "webhook_rejected"}
            except Exception:
                status, details = "unknown", {"error": "remote_acceptance_unknown"}
            else:
                if isinstance(outcome, dict) and outcome.get("accepted") is True:
                    status, details = "accepted", {"accepted": True, "confirmed": False,
                        "slots": [member["slot"] for member in members],
                        "sent_at": datetime.now().astimezone().isoformat()}
                else:
                    status, details = "unknown", {"error": "remote_acceptance_unknown"}
            final = json.dumps({**binding, "status": status,
                                "attempt_count": scope_attempts, **details})
            _atomic_write(receipt, final)
            previous_receipt = final
            return {"status": status.upper(), "receipt_path": str(receipt),
                    **({"error": details["error"]} if "error" in details else {})}

        return delivery_loop(attempt)


def main() -> int:
    parser = argparse.ArgumentParser(description="推送足彩14场某期预测汇总卡片到飞书")
    parser.add_argument("--issue", required=True, help="足彩14场期号，例如 26116")
    parser.add_argument("--match-date", default="", help="卡片副标题显示的日期，默认取当天")
    parser.add_argument("--scope-date", default="", help="试运行日期范围；remaining=全部未开赛；night:YYYY-MM-DD=该北京夜间全部欧国联（中午至次日中午）")
    parser.add_argument("--webhook", default="", help="飞书 webhook，默认取环境变量")
    parser.add_argument("--refresh", action="store_true", help="兼容旧参数；当前默认已强制重抓盘口")
    parser.add_argument("--issue-market-trial", action="store_true", help="发送本期用户授权盘口试运行")
    parser.add_argument("--report-path", default="", help="本次完整刷新试运行JSON，发送前复核冻结证据")
    parser.add_argument(
        "--no-refresh-odds",
        action="store_true",
        help="调试/离线回归用：复用本地盘口缓存，不能作为最新预测依据",
    )
    args = parser.parse_args()
    if args.report_path and not args.issue_market_trial:
        parser.error("--report-path 必须与 --issue-market-trial 配合")
    if args.issue_market_trial and args.no_refresh_odds:
        parser.error("授权试运行不能使用离线缓存")
    if args.scope_date and not args.issue_market_trial:
        parser.error("--scope-date 必须与 --issue-market-trial 配合")

    from domain.external_delivery import configured_webhook
    webhook = args.webhook or configured_webhook(EUROPE_LEAGUES_ROOT)
    if not webhook:
        print("❌ 缺少 webhook：请先 source feishu_credentials.sh 或传 --webhook")
        return 1

    force_refresh_odds = not bool(args.no_refresh_odds)
    match_date = ("全部未开赛场次" if args.scope_date == "remaining" else
                  args.scope_date or args.match_date or datetime.now().strftime("%Y-%m-%d"))
    if args.scope_date.startswith("night:"):
        match_date = args.scope_date[6:] + "夜间欧国联"
    if args.issue_market_trial:
        from domain.fourteen_market_trial import analyze_authorized_issue
        if args.report_path:
            report = json.loads(Path(args.report_path).read_text(encoding="utf-8"))
        else:
            report = analyze_authorized_issue(base_dir=EUROPE_LEAGUES_ROOT, issue=args.issue)
        if report.get("issue") != args.issue:
            raise ValueError("trial_delivery_issue_mismatch")
        outcome = deliver_trial_report(report, webhook, base_dir=EUROPE_LEAGUES_ROOT,
                                       match_date=match_date, scope_date=args.scope_date or None)
        if outcome["status"] != "ACCEPTED":
            print(f"飞书交付未完成：{outcome['status']}")
            return 1
        print("✅ 飞书Webhook已接受；接口不提供消息ID或已读回执。")
        return 0
    print(f"📊 生成第{args.issue}期结构化预测（强制刷新盘口={force_refresh_odds}）...")
    if not force_refresh_odds:
        print("⚠️ 当前为离线/调试模式：复用本地缓存，不能标记为最新预测。")
    report = fip.analyze_issue_as_json(
        base_dir=EUROPE_LEAGUES_ROOT,
        issue=args.issue,
        source="sfc",
        force_refresh_odds=force_refresh_odds,
        write_output=False,
    )
    print(
        f"✅ 结构化完成：成功{report.get('success_count')} / 阻断{report.get('blocked_count')} / 失败{report.get('error_count')}"
    )

    from domain.external_delivery import send_aggregate_card
    entries = []
    for item in report.get("predictions", []):
        source = item.get("result") or {
            "home_team": item.get("home_team"), "away_team": item.get("away_team"),
            "prediction_blocked": True, "blocked_reason": "market_fetch_failed"}
        entries.append({**item, "result": source})
    ok = send_aggregate_card(
        EUROPE_LEAGUES_ROOT, webhook, entries,
        metadata={"layout": "fourteen", "issue": args.issue, "match_date": match_date})
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
