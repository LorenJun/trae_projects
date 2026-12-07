"""Read-only daily execution evidence report, invoked after result synchronization."""

import argparse
from collections import defaultdict
from datetime import date, datetime
import hashlib
import json
from pathlib import Path
import sys
import tempfile
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.prediction_evidence import certified_evaluation_entries
from domain.prospective_validation import daily_validation, execution_manifest, execution_status

FIVE = ("premier_league", "la_liga", "serie_a", "bundesliga", "ligue_1")


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                         prefix=".evidence-", delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(text)
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def build_report(archive_path, before_date):
    date.fromisoformat(before_date)
    source = Path(archive_path).read_bytes()
    archive = json.loads(source)
    if not isinstance(archive, dict):
        raise ValueError("prediction archive must be an object")
    from domain.inference import InferencePipelineService
    manifest, _ = execution_manifest(ROOT, InferencePipelineService.run)
    current_hash = manifest["version_hash"]
    report = daily_validation(archive, before_date=before_date)
    entries, _ = certified_evaluation_entries(archive, before_date=before_date)
    current = defaultdict(list)
    for entry, version in entries:
        if (execution_status(version, entry) == "verified_execution"
                and version["execution_provenance"]["manifest"]["version_hash"] == current_hash):
            current[entry["league"]].append((entry, version))
    counts = {}
    for league in FIVE:
        rows = current[league]
        inputs = [v.get("actuarial_inputs") or {} for _, v in rows]
        counts[league] = {
            "completed_samples": len(rows),
            "match_days": len({e["match_date"] for e, _ in rows}),
            "scores_input_samples": sum(bool(v.get("scores")) for v in inputs),
            "deployment_authorized": False,
        }
    report.update(
        generated_at=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
        archive_sha256=hashlib.sha256(source).hexdigest(),
        current_version_hash=current_hash,
        current_version_counts=counts,
        status="ok",
        evidence_note="Counts describe settled certified evidence, not training/validation authorization.",
    )
    from domain.schedule_coverage import full_schedule_coverage
    report["v2_schedule_coverage"] = full_schedule_coverage(
        ROOT, archive, before_date=before_date, as_of=report["generated_at"])
    report["legacy_evaluation_mode"] = "POSTHOC_EXPLORATION"
    from domain.live_validation import build_report as live_report
    report["live_rolling_validation"] = live_report(
        ROOT, before_date=before_date, as_of=report["generated_at"])
    from domain.operational_evidence import operational_report
    from storage.revisions import RevisionRepository
    report["operational_evidence"] = operational_report(RevisionRepository(ROOT))
    from domain.production_feature_coverage import production_feature_coverage
    report["production_feature_coverage"] = production_feature_coverage(
        ROOT, as_of=report["generated_at"])
    return report


def render(report):
    body = [
        "# 赛前执行证据日报", "",
        f"生成时间：{report['generated_at']}。仅统计比赛日严格早于 {report['before_date']} 的已结算认证记录。",
        f"当前磁盘推理版本：`{report['current_version_hash']}`。", "",
        "不同版本单独统计；旧记录不补写执行来源。样本计数不代表校准或收益门通过。", "",
        "|联赛|当前版本已结算样本|赛日|已冻结比分输入样本|",
        "|---|---:|---:|---:|",
    ]
    for league, item in report["current_version_counts"].items():
        body.append(f"|{league}|{item['completed_samples']}|{item['match_days']}|{item['scores_input_samples']}|")
    coverage = report.get("v2_schedule_coverage") or {}
    body += ["", "本地全赛程覆盖（供应商最新赛程尚未核验）：", "",
             "|联赛|赛季全集|截止日前赛程|确认比分|缺赛果|未归档预测|2.0不合格赛事|",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for league, item in coverage.get("leagues", {}).items():
        body.append(f"|{league}|{item['season_schedule']}|{item['past_schedule']}|"
                    f"{item['confirmed_score']}|{item['missing_score']}|{item['unpredicted']}|"
                    f"{item['v2_unqualified_fixtures']}|")
    body += ["", "旧认证仅作事后描述，不等同2.0 LIVE_FROZEN；缺赛果需按身份、状态、校时、页面四项核验。", ""]
    live = report.get("live_rolling_validation") or {}
    body += ["", f"真实冻结滚动监测：{live.get('status', '未生成')}；"
             f"可评估已结算样本 {live.get('eligible_settled_samples', 0)}。"
             "内部候选、盘口试运行与正式LIVE_FROZEN分账；样本不足不证明模型提升。", ""]
    for fixture in coverage.get("missing_results", []):
        body.append(f"- 待核验：{fixture['league']} {fixture['match_date']} {fixture['match_time']} "
                    f"{fixture['home_team']} vs {fixture['away_team']}，MatchID "
                    f"{fixture['external_match_id'] or '未定位'}；现有比分 {fixture['score_text'] or '空'}；"
                    f"状态 {fixture['status']}，供应商备注 {fixture.get('provider_status_note') or '待核验'}。")
    body += ["", "认证后的执行来源状态：", ""]
    for status, count in sorted(report["execution_status_counts"].items()):
        body.append(f"- {status}：{count}")
    if not report["execution_status_counts"]:
        body.append("- 无已结算认证记录。")
    body += ["", "身份/截止日排除原因：", "",
             "```json", json.dumps(report["identity_exclusions"], ensure_ascii=False, indent=2), "```",
             "", "各版本逐日统计（先验计数不含当日）：", "",
             "|联赛|版本|赛日|此前样本|当日样本|", "|---|---|---|---:|---:|"]
    for item in report["daily_cohorts"]:
        body.append(f"|{item['league']}|{item['version_hash'][:12]}|{item['match_date']}|"
                    f"{item['prior_cohort_samples']}|{item['samples']}|")
    if not report["daily_cohorts"]:
        body += ["", "暂无可认证的已结算执行版本；后续真实赛前记录在完成后进入次日日报。"]
    operational = report.get("operational_evidence") or {}
    body += ["", "运行观测（仅数量与原因码；观察值不代表固定负载SLA）：", "",
             "|节点|观察次数|P95秒|最长秒|", "|---|---:|---:|---:|"]
    for node, timing in sorted((operational.get("node_timings") or {}).items()):
        body.append(f"|{node}|{timing['n']}|{timing['p95_seconds']:.3f}|{timing['max_seconds']:.3f}|")
    if not operational.get("node_timings"):
        body += ["", "暂无可计算的节点耗时。"]
    body += ["", f"盘口采集登记数：{operational.get('market_capture_count', 0)}。",
             "投递状态计数：" + json.dumps(operational.get("delivery_status_counts") or {}, ensure_ascii=False) + "。",
             "盘口缺口原因码：" + json.dumps(operational.get("market_gap_codes") or {}, ensure_ascii=False) + "。",
             "模拟暴露：" + json.dumps(operational.get("simulation_exposure") or {}, ensure_ascii=False) + "。",
             "逐源响应观察：" + json.dumps(operational.get("source_response_counts") or {}, ensure_ascii=False) + "。",
             "原生事实观察：" + json.dumps(operational.get("native_fact_record_counts") or {}, ensure_ascii=False) + "。",
             "原生事实缺口：" + json.dumps(operational.get("native_fact_gap_counts") or {}, ensure_ascii=False) + "。",
             "原生观察不等价于跨源身份、90分钟赛果或模型资格。",
             f"实际特征输入字节观察：{operational.get('feature_input_observation_count', 0)}。",
             "特征缺口原因码：" + json.dumps(operational.get("feature_gap_counts") or {}, ensure_ascii=False) + "。",
             "研究训练候选登记：" + json.dumps(operational.get("training_candidate_counts") or {}, ensure_ascii=False) + "。",
             "研究候选登记和研究指标通过均不等价于正式模型激活。",
             f"实际推理调用与代码观察包：{operational.get('inference_consumption_count', 0)}。",
             "推理观察包保存成功不等价于来源、变换或模型生产资格。",
             "来源文档和文件字节观察不等价于逐场特征或在线模型资格。",
             "源刷新时延：原生报价时钟覆盖不完整，暂不可计算；原始证据不自动删除。"]
    body += ["", "仅监测，不自动拟合、授权出手或推送消息。阶段NLL/Brier与完整版本号见同名JSON。", ""]
    feature_coverage = report.get("production_feature_coverage") or {}
    body += ["", "生产特征真实覆盖（原生观察、合格叶与强度分开计数）：", "",
             "|联赛|原生赛事观察|截止日前完赛观察|合格xG叶|合格相对强度记录|",
             "|---|---:|---:|---:|---:|"]
    for league, item in feature_coverage.get("leagues", {}).items():
        body.append(f"|{league}|{item['observed_native_fixtures']}|"
                    f"{item['observed_finished_before_cutoff']}|{item['qualified_xg_leaves']}|"
                    f"{sum(item['qualified_relative_rates'].values())}|")
    body += ["", "联赛分母仅证明明确来源快照的完整窗口；首发、伤停、身份和训练资格仍独立核验。",
             f"不可用来源响应：{len(feature_coverage.get('source_failures', []))}；"
             "访问拒绝不会自动反复重试，也不会被标为赛事没有数据。", ""]
    return "\n".join(body)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--before-date", default=datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat())
    parser.add_argument("--archive", type=Path, default=ROOT / ".okooo-scraper/runtime/prediction_archive.json")
    parser.add_argument("--output-dir", type=Path, default=ROOT / ".okooo-scraper/runtime/evidence_daily")
    args = parser.parse_args()
    try:
        report = build_report(args.archive, args.before_date)
        name = date.fromisoformat(args.before_date).isoformat()
        atomic_write(args.output_dir / f"{name}.json", json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        atomic_write(args.output_dir / f"{name}.md", render(report))
        # The pointer is published last. Readers check its run status instead of trusting an old report.
        status = {"status": "ok", "before_date": name, "generated_at": report["generated_at"],
                  "json_path": str((args.output_dir / f"{name}.json").resolve()),
                  "markdown_path": str((args.output_dir / f"{name}.md").resolve()),
                  "current_version_hash": report["current_version_hash"],
                  "archive_sha256": report["archive_sha256"]}
        atomic_write(args.output_dir / "latest_status.json", json.dumps(status, ensure_ascii=False, indent=2))
        print(json.dumps(status, ensure_ascii=False))
        return 0
    except Exception as exc:
        status = {"status": "error", "before_date": args.before_date,
                  "generated_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(),
                  "error_type": type(exc).__name__, "error": str(exc)}
        try:
            atomic_write(args.output_dir / "latest_status.json", json.dumps(status, ensure_ascii=False, indent=2))
        except OSError:
            pass
        print(json.dumps(status, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
