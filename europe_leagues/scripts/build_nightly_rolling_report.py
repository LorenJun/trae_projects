"""Register a future night or review all registered candidate nights."""
import argparse
from datetime import datetime
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.nightly_validation import KIND, OUTPUT, coverage, register, render, review
from domain.prediction_evidence import BEIJING, parse_time
from scripts.build_evidence_daily_report import atomic_write
from storage.revisions import RevisionRepository, digest


def notify(repository, report):
    if parse_time(report["evaluated_at"]) < parse_time(report["window"]["end_exclusive"]):
        return "waiting_matches"
    summary = {k: report[k] for k in ("night", "status", "schedule_n", "prediction_n",
                                    "scored_n", "status_counts", "metrics", "league_metrics")}
    key = digest([report["preregistration_reference"], summary])
    if repository.history("candidate_night_notification", key):
        return "already_accepted"
    webhook = os.environ.get("FEISHU_WEBHOOK_URL")
    if not webhook:
        return "webhook_missing"
    from feishu_enhanced_cards import FeishuEnhancedSender
    m = report["metrics"]
    n = m["n"]
    text = f"按逐场实际开球时间临场预测 · {report['status']}\n赛程{report['schedule_n']}场 / 已计分{n}场\n"
    for label, field in (("胜平负首选", "direction_hits"), ("第一比分", "first_score_hits"),
                         ("三比分覆盖", "top3_score_hits")):
        text += f"{label}：{m[field]}/{n}" + (f"（{m[field]/n:.1%}）" if n else "（待结算）") + "\n"
    text += "\n联赛：\n"
    for league, item in report["league_metrics"].items():
        text += f"{league}：{item['n']}场，方向{item['direction_hits']} / 首比分{item['first_score_hits']} / 三比分{item['top3_score_hits']}\n"
    text += "\n防平比分命中不算首选命中。候选试运行，非正式生产准确率；部分结算不表示全量完成。"
    card = {"header": {"title": {"tag": "plain_text", "content": f"候选滚动验证 {report['night']}"},
                       "template": "blue"},
            "elements": [{"tag": "div", "text": {"tag": "lark_md", "content": text}}]}
    accepted = FeishuEnhancedSender(webhook).send_card(card)
    if accepted:
        repository.append("candidate_night_notification", key,
                          {"summary": summary, "accepted": True, "confirmed": False})
    return "accepted" if accepted else "send_failed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register-night")
    parser.add_argument("--correct-night")
    parser.add_argument("--refresh-results", action="store_true")
    parser.add_argument("--notify", action="store_true")
    args = parser.parse_args()
    repository = RevisionRepository(ROOT)
    if args.register_night or args.correct_night:
        from daily_auto_predict import iter_upcoming_matches
        from result_manager import ResultManager
        register(ROOT, args.register_night or args.correct_night,
                 iter_upcoming_matches(ResultManager(str(ROOT))),
                 correction_reason="user_requested_all_five_league_fixtures_by_actual_kickoff_including_before_21"
                 if args.correct_night else None)
    output = []
    latest = {r["entity"]: r for r in repository.list_records(KIND)}
    for registration in latest.values():
        report = review(ROOT, registration, refresh_results=args.refresh_results)
        folder = ROOT/OUTPUT
        atomic_write(folder/f"{report['night']}.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        atomic_write(folder/f"{report['night']}.md", render(report))
        # User-facing deliverables live in the shared workspace; runtime evidence remains separate.
        deliverable = ROOT.parent/f"five_leagues_prematch_rolling_{report['night'].replace('-', '')}"
        atomic_write(deliverable.with_suffix(".json"), json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        atomic_write(deliverable.with_suffix(".md"), render(report))
        output.append({"night": report["night"], "status": report["status"],
                       "schedule_n": report["schedule_n"], "scored_n": report["scored_n"],
                       "report": str(deliverable.with_suffix(".md")),
                       "notification": notify(repository, report) if args.notify else "not_requested"})
    atomic_write(ROOT/OUTPUT/"coverage.json", json.dumps(coverage(ROOT), ensure_ascii=False, indent=2))
    atomic_write(ROOT/OUTPUT/"latest_status.json", json.dumps(
        {"status": "ok", "evaluated_at": datetime.now(BEIJING).isoformat(), "nights": output},
        ensure_ascii=False, indent=2))
    print(json.dumps(output, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        atomic_write(ROOT/OUTPUT/"latest_status.json", json.dumps(
            {"status": "error", "evaluated_at": datetime.now(BEIJING).isoformat(),
             "error": str(exc)}, ensure_ascii=False, indent=2))
        print(json.dumps({"status": "error", "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)
