"""本批独立复读：只读运行证据，保存逐场质量与模型缺口，不输出影子概率。"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import argparse

ORIGINAL = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, default=ORIGINAL)
args = parser.parse_args()
OUT = args.output.resolve()
ROOT = ORIGINAL.parent / "europe_leagues"
sys.path.insert(0, str(ROOT))
from domain.market_quality import assess_full_real_market
from domain.model_manifest import ManifestRegistry
from domain.prediction_evidence import parse_time
from storage.revisions import RevisionRepository
from storage.input_objects import load_input_object

metadata = json.loads((OUT / "execution_metadata.json").read_text())
start = parse_time(metadata["started_at"])
response = json.loads((OUT / "issue_26153_final_cli.json").read_text())
batch = response["data"]
records = RevisionRepository(ROOT)
rows = []
markets = {}
raw_markets = {}
for path in (ROOT / ".okooo-scraper/snapshots/runtime_only").rglob("*.json"):
    try:
        raw_bytes = path.read_bytes()
        raw = json.loads(raw_bytes)
        captured = parse_time(raw.get("captured_at"))
        if captured and captured >= start:
            raw_markets.setdefault(str(raw.get("match_id") or ""), []).append({
                "payload": raw, "path": str(path),
                "sha256": hashlib.sha256(raw_bytes).hexdigest()})
    except (OSError, ValueError, TypeError):
        continue
for record in records.list_records("market_evidence"):
    when = parse_time(record["recorded_at"])
    if when and when >= start:
        mid = str(record["payload"].get("match_id") or "")
        markets.setdefault(mid, []).append(record)

for entry in batch["predictions"]:
    result = entry.get("result") or {}
    mid = str(entry.get("match_id") or result.get("match_id") or "")
    snapshot = records.get_record(result.get("snapshot_id")) if result.get("snapshot_id") else None
    frozen = (snapshot or {}).get("payload") or {}
    market = frozen.get("market") or {}
    candidates = markets.get(mid) or []
    raw_candidates = raw_markets.get(mid) or []
    if not market and candidates:
        market = max(candidates, key=lambda record: parse_time(record["recorded_at"]))["payload"]["payload"]
    if not market and raw_candidates:
        market = max(raw_candidates, key=lambda record: parse_time(record["payload"]["captured_at"]))["payload"]
    quality = assess_full_real_market(market)
    consumption = records.history("inference_consumption", result["run_id"]) if result.get("run_id") else []
    capture = frozen.get("analysis_context") or {}
    native_gate = capture.get("native_strength_capture_gate")
    feature_snapshot = None
    if consumption:
        body = consumption[-1]["payload"]
        arguments = json.loads(load_input_object(records, body["arguments"]))
        context = (arguments.get("postprocess_arguments") or {}).get("analysis_context") or {}
        native_gate = context.get("native_strength_consumption_gate") or native_gate
        feature_snapshot = {
            "observation_complete": body.get("observation_complete"),
            "errors": body.get("errors"),
            "uncovered_scopes": body.get("uncovered_scopes"),
            "upstream_qualification_gaps": body.get("upstream_qualification_gaps"),
            "qualification_scope": body.get("qualification_scope")}
    league = result.get("league_code") or ""
    admission = ManifestRegistry(ROOT).admission_status(
        league, as_of=result.get("evidence_cutoff") or datetime.now(timezone.utc).isoformat())
    captured = parse_time(market.get("captured_at"))
    rows.append({
        "slot": entry["slot"], "league": entry["league_name"], "mode": entry["mode"],
        "match_id": mid, "home_team": result.get("home_team") or entry["home_team"],
        "away_team": result.get("away_team") or entry["away_team"],
        "match_date": entry["match_date"], "match_time": entry["match_time"],
        "status": result.get("status"), "blocked_reason": result.get("blocked_reason"),
        "execution_error": entry.get("error"),
        "run_id": result.get("run_id"), "snapshot_id": result.get("snapshot_id"),
        "run_as_of": frozen.get("run_as_of"), "market_captured_at": market.get("captured_at"),
        "fresh_market_evidence_present": bool(candidates or raw_candidates) and bool(captured and captured >= start),
        "realtime": result.get("realtime"),
        "market_identity_proof": market.get("identity_proof"),
        "market_chain_capture": market.get("market_chain_capture"),
        "publication_gate": result.get("publication_gate"),
        "market_quality": quality, "market_fetch_status": market.get("market_fetch_status"),
        "market_coverage": market.get("market_coverage"),
        "market_evidence_refs": [{key: record[key] for key in ("record_id", "payload_hash", "recorded_at")}
                                 for record in candidates],
        "raw_market_refs": [{key: record[key] for key in ("path", "sha256")} for record in raw_candidates],
        "fetch_failure_audit": None if quality["passed"] else {
            "original_match_id": mid, "candidate_match_id": None,
            "original_kickoff": f"{entry['match_date']}T{entry['match_time']}+08:00",
            "latest_sfc_kickoff": f"{entry['match_date']}T{entry['match_time']}+08:00",
            "fixture_source": batch.get("notice_url") or "https://m.okooo.com/sfc/",
            "missing_markets": quality["missing_markets"],
            "raw_error": entry.get("error") or result.get("blocked_reason"),
            "checks": {
                "match_identity": "current_sfc_slot_and_match_id_bound; independent_detail_requires_review",
                "fixture_status": "not_independently_verified_from_empty_capture",
                "schedule_time": "current_sfc_time_retained; migration_or_postponement_not_proven",
                "page_layout": "capture_not_obtained; no_claim_of_market_absence"},
            "action": "retain_failure_and_block_output; no_unverified_cache_substitution",
            "verification_note": "只有整期执行证据，未完成的独立页面核验保留为待核验。"},
        "native_strength_gate": native_gate, "consumption": feature_snapshot,
        "model_admission": admission})

protected = json.loads((OUT / "protected_before.json").read_text())
changed = [path for path, expected in protected.items()
           if not Path(path).is_file() or hashlib.sha256(Path(path).read_bytes()).hexdigest() != expected]
report = {
    "issue": batch["issue"], "metadata": metadata,
    "match_count": batch["match_count"], "success_count": batch["success_count"],
    "blocked_count": batch["blocked_count"], "error_count": batch["error_count"],
    "rows": rows, "protected_files": len(protected), "protected_changed": changed,
    "core_data_unchanged": not changed,
    "production_activated": bool(records.list_records("model_activation")),
    "qualification_note": "三盘完整与工程测试通过均不替代完整原生工作流及独立模型验收。",
}
(OUT / "issue_execution_audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
lines = [
    "# 26153期完整执行审计",
    "",
    f"执行开始：{metadata['started_at']}。全部 {batch['match_count']} 场完成处理；"
    f"获准输出 {batch['success_count']} 场，质量门阻断 {batch['blocked_count']} 场，"
    f"执行异常 {batch['error_count']} 场。",
    "",
    "原生四项强度已接入独立重算、冻结和实际消费检查；"
    "接线通过不替代合格历史窗口、联赛分母、阵容证据或模型验收。",
    "",
    "| 场次 | 联赛 | 对阵 | MatchID | 本轮新盘口凭证 | 三盘质量 | 输出状态 | 原因 |",
    "|---|---|---|---|---|---|---|---|",
]
for row in rows:
    reason = str(row["execution_error"] or row["blocked_reason"] or "—").replace("|", "/").replace("\n", " ")
    lines.append(f"| {row['slot']} | {row['league']} | {row['home_team']} vs {row['away_team']} | "
                 f"{row['match_id']} | {'有' if row['fresh_market_evidence_present'] else '未取得/需复查'} | "
                 f"{'完整' if row['market_quality']['passed'] else '缺：' + '、'.join(row['market_quality']['missing_markets'])} | "
                 f"{row['status'] or 'blocked/error'} | {reason} |")
lines.extend(["", f"受保护核心文件 {len(protected)} 个，变化 {len(changed)} 个。",
              "", "完整错误、原生消费和验收状态见同目录 issue_execution_audit.json。"])
(OUT / "issue_execution_report.md").write_text("\n".join(lines) + "\n")
print(json.dumps({
    key: report[key] for key in ("issue", "match_count", "success_count", "blocked_count",
                                 "error_count", "protected_files", "core_data_unchanged")
}, ensure_ascii=False))
for row in rows:
    print(json.dumps({key: row[key] for key in (
        "slot", "league", "match_id", "home_team", "away_team", "blocked_reason",
        "execution_error", "fresh_market_evidence_present", "market_coverage",
        "native_strength_gate")}, ensure_ascii=False))
