"""用户授权的14场盘口模型试运行；与正式模型资格和全局归档隔离。"""
from datetime import datetime, timedelta
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from domain.prediction_evidence import BEIJING, persistence_time_gate
from domain.market_quality import assess_full_real_market
from domain.lightweight_prediction import build_lightweight_prediction_result
from domain.okooo_native import _DOM
from okooo_live_snapshot import extract_current_odds


def _beijing_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.replace(tzinfo=BEIJING) if parsed.tzinfo is None else parsed.astimezone(BEIJING)


def compare_market_basis(previous, current):
    """检查聚合样本公司口径；显示名称相同也不宣称原生ID核验。"""
    markets = {}
    for market in ("欧赔", "亚值", "大小球"):
        groups = []
        for snapshot in (previous, current):
            rows = (snapshot.get(market) or {}).get("companies") or []
            groups.append(sorted({str(row["company"]) for row in rows
                                  if isinstance(row, dict) and row.get("company")}))
        before, after = groups
        status = ("unverified_company_set" if not before or not after else
                  "same_recorded_company_set" if before == after else "changed_recorded_company_set")
        markets[market] = {"status": status, "previous_companies": before,
                           "current_companies": after}
    return {"markets": markets,
            "changed_markets": [m for m, details in markets.items()
                                if details["status"] == "changed_recorded_company_set"],
            "notice": "仅核对记录的公司标签；集合变化或身份不明时，聚合概率差异不能全部归因于变盘。"}


def verify_pages(snapshot, match, *, base_dir):
    """复读三盘主响应、MatchID、同侧球队、状态、时间与本次采集时点。"""
    from domain.source_capture import load_source_response, decode_source_document
    from storage.revisions import RevisionRepository
    evidence = []
    bindings = {}
    for market in ("欧赔", "亚值", "大小球"):
        doc = (snapshot.get(market) or {}).get("current_quote_document") or {}
        raw, dom = doc.get("body", ""), doc.get("observed_dom", "")
        if (doc.get("status") != 200 or doc.get("from_cache") is not False
                or hashlib.sha256(raw.encode()).hexdigest() != doc.get("raw_sha256")
                or hashlib.sha256(dom.encode()).hexdigest() != doc.get("observed_dom_sha256")
                or parse_qs(urlsplit(doc.get("observation_url", "")).query).get("MatchID")
                   != [match["match_id"]]):
            raise ValueError("trial_market_response_unverified:" + market)
        headers = _DOM(dom).root.nodes(cls="match-nav-content")
        if len(headers) != 1:
            raise ValueError("trial_match_header_unverified:" + market)
        h = headers[0]
        teams = [(a.text(), a.attrs.get("href", "")) for a in h.nodes(tag="a")]
        if len(teams) != 2:
            raise ValueError("trial_match_teams_unverified:" + market)
        dates = h.nodes(cls="date")
        text = dates[0].text() if len(dates) == 1 else ""
        seen = _beijing_time(doc["first_seen_at"])
        day = seen.date() if "今天" in text else (
            seen + timedelta(days=1)).date() if "明天" in text else None
        md = re.search(r"(?:(20\d{2})[-/])?(\d{1,2})[-/](\d{1,2})", text)
        if day is None and md:
            day = datetime(int(md[1] or seen.year), int(md[2]), int(md[3])).date()
        tm = re.search(r"(\d{1,2}):(\d{2})", text)
        requested = datetime.fromisoformat(
            match["match_date"] + "T" + match["match_time"]).replace(tzinfo=BEIJING)
        actual = datetime.combine(day, datetime.min.time()).replace(
            hour=int(tm[1]), minute=int(tm[2]), tzinfo=BEIJING) if day and tm else None
        if (actual != requested or seen >= requested
                or re.findall(r"""var\s+matchStatusGlobal\s*=\s*["'](-?\d+)""", dom) != ["-1"]):
            raise ValueError("trial_match_time_or_status_conflict:" + market)
        for (name, team_url), side in zip(teams, ("home_team", "away_team")):
            if name.startswith(match[side]):
                continue
            # Non-prefix labels must already have a match-scoped native team binding.
            previous_path = Path(base_dir) / f"fourteen_{match['issue']}_collection.json"
            previous = json.loads(previous_path.read_text()) if previous_path.exists() else {}
            old = next((m for m in previous.get("matches", []) if
                        previous.get("issue") == match["issue"]
                        and m.get("match_id") == match["match_id"]), {})
            binding = old.get("issue_scoped_name_binding") or {}
            tid = binding.get("team_id")
            if (binding.get("side") != side or binding.get("sfc_name") != match[side]
                    or binding.get("market_header_name") != name
                    or team_url != "/team/f" + str(tid) + "/"):
                raise ValueError("trial_team_alias_unverified:" + match[side])
            raw_team, metadata = load_source_response(
                RevisionRepository(base_dir), binding["source_response"])
            verified = decode_source_document(raw_team, metadata)
            if verified != binding["team_document"]:
                raise ValueError("trial_team_binding_changed")
            bindings[side] = binding
        evidence.append({"market": market, "source_url": doc["observation_url"],
                         "captured_at": seen.isoformat(), "raw_sha256": doc["raw_sha256"],
                         "teams": teams, "kickoff_at": actual.isoformat(), "status": "scheduled"})
    if any(e["teams"] != evidence[0]["teams"] for e in evidence):
        raise ValueError("trial_cross_market_team_conflict")
    return {"passed": True, "pages": evidence, "name_bindings": bindings}


def _atomic_write(path, text):
    """同目录替换，读者只会读到完整旧版或新版。"""
    path = Path(path)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(text)
            stream.flush()
            os.fsync(stream.fileno())
        except BaseException:
            temporary.unlink(missing_ok=True)
            raise
    try:
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def analyze_authorized_issue(*, base_dir, issue, output_path="", write_output=True, resume=False):
    """默认重新采集；仅显式resume允许复用经复核的赛前冻结结果。"""
    out = (Path(output_path) if output_path else
           Path(base_dir).parent / f"fourteen_{issue}_prediction.md").resolve()
    if not write_output:
        return _analyze_authorized_issue(base_dir=base_dir, issue=issue,
                                        output_path=str(out), write_output=False, resume=resume)
    out.parent.mkdir(parents=True, exist_ok=True)
    # 保留锁文件inode，不能在解锁后删除而使等待者与新进程锁住不同文件。
    with out.with_suffix(".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise ValueError("trial_output_in_use:" + str(out)) from exc
        return _analyze_authorized_issue(base_dir=base_dir, issue=issue,
                                        output_path=str(out), write_output=True, resume=resume)


def _analyze_authorized_issue(*, base_dir, issue, output_path, write_output, resume):
    from domain.fourteen_issue_prediction import load_issue_matches, _resolve_mode, _render_issue_section
    root = Path(base_dir)
    payload = load_issue_matches(base_dir=base_dir, issue=issue, source="sfc", force_refresh=True)
    issue = payload["issue"]
    out = Path(output_path) if output_path else root.parent / f"fourteen_{issue}_prediction.md"
    checkpoint = out.with_suffix(".json")
    run_id = datetime.now(BEIJING).strftime("%Y%m%d_%H%M%S") + "_" + uuid4().hex[:12]
    evidence_dir = root / ".okooo-scraper/snapshots/runtime_only/trial_runs" / issue / run_id
    report = {
        "issue": issue, "notice_url": payload["notice_url"], "source": "sfc",
        "generated_at": datetime.now(BEIJING).isoformat(), "match_count": len(payload["matches"]),
        "success_count": 0, "blocked_count": 0, "error_count": 0, "predictions": [],
        "execution_policy": "user_authorized_issue_market_trial_v1",
        "model": "existing_lightweight_three_market_model",
        "production_qualified": False, "state": "running", "output_path": str(out),
        "run_id": run_id, "evidence_dir": str(evidence_dir), "resume_requested": resume,
        "warnings": ["本期用户授权盘口模型试运行，非已登记生产模型或历史准确率验收。"],
    }
    baseline = {}
    if checkpoint.exists():
        try:
            baseline = json.loads(checkpoint.read_text())
        except (OSError, ValueError):
            if resume:
                raise ValueError("trial_resume_checkpoint_unreadable")
            report["warnings"].append("旧报告不可读，本次仍重新采集；不提供两版公司集合对比。")
    # 恢复中断批次只继续未完成场次；已冻结赛前结果保留其真实采集时点。
    if resume and checkpoint.exists():
        previous = baseline
        fixtures = {m["slot"]: m for m in payload["matches"]}
        if previous.get("issue") == issue and previous.get("execution_policy") == report["execution_policy"]:
            for item in previous.get("predictions", []):
                target = fixtures.get(item.get("slot"), {})
                same = all(item.get(k) == target.get(k) for k in (
                    "match_id", "home_team", "away_team", "match_date", "match_time", "league_name"))
                result = item.get("result") or {}
                if (same and not item.get("error") and not result.get("prediction_blocked")
                        and (result.get("source_page_checks") or {}).get("passed")):
                    try:
                        saved_path = Path(result["snapshot_path"])
                        raw = saved_path.read_bytes()
                        if hashlib.sha256(raw).hexdigest() != result.get("snapshot_sha256"):
                            raise ValueError("trial_resume_snapshot_changed")
                        snapshot = json.loads(raw)
                        checks = verify_pages(snapshot, target, base_dir=base_dir)
                        if (json.loads(json.dumps(checks)) != result["source_page_checks"]
                                or str(snapshot.get("match_id")) != target["match_id"]
                                or not assess_full_real_market(extract_current_odds(snapshot))["passed"]
                                or not (result.get("persistence_time_gate") or {}).get("passed")):
                            raise ValueError("trial_resume_evidence_unverified")
                    except (OSError, ValueError, KeyError, TypeError) as exc:
                        report["warnings"].append(f"第{item['slot']}场恢复证据失效，重新采集：{exc}")
                    else:
                        if not any(p["slot"] == item["slot"] for p in report["predictions"]):
                            # 旧冻结批次只纠正展示语义，保留方向、排序与采集时点。
                            result["top_scores"] = [[score[0], None] for score in result.get("top_scores", [])]
                            result["score_probability_semantics"] = "heuristic_rank_only"
                            if (result.get("over_under") or {}).get("available"):
                                result["over_under"].update(probability_semantics="price_implied_weight",
                                                            calibrated=False)
                            report["predictions"].append(item)
            report["success_count"] = len(report["predictions"])
            report["resumed_from"] = previous.get("updated_at")
    elif resume:
        raise ValueError("trial_resume_checkpoint_missing")
    if write_output:
        evidence_dir.mkdir(parents=True, exist_ok=False)
        # 每次覆盖交付前保存上一版完整报告，不改动已冻结快照。
        for path in (checkpoint, out):
            if path.exists():
                shutil.copy2(path, evidence_dir / ("previous_" + path.name))
    done = {item["slot"] for item in report["predictions"]}

    def save():
        if not write_output:
            return
        report["updated_at"] = datetime.now(BEIJING).isoformat()
        report["predictions"].sort(key=lambda item: item["slot"])
        report["blocked_count"] = sum(bool((item.get("result") or {}).get("prediction_blocked"))
                                      for item in report["predictions"])
        completed = {item["slot"] for item in report["predictions"]}
        report["pending_slots"] = [m["slot"] for m in payload["matches"] if m["slot"] not in completed]
        out.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write(checkpoint, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        text = "# 14场用户授权盘口模型试运行\n\n"
        text += "计算依据：现有三盘盘口模型；未登记联赛的概率修正保留观察，不强加无验证调权。"
        text += "本期单独交付，production_qualified=false，不计入正式模型准确率。\n\n"
        text += "比分仅为参考排名；大小球百分比为盘口权重，非赢盘概率；胜平负为未校准验收的盘口模型估计。\n\n"
        text += f"批次状态：{report['state']}；未执行场次：{report['pending_slots']}。\n\n"
        text += "\n".join("- " + warning for warning in report["warnings"]) + "\n\n"
        text += _render_issue_section(report)
        _atomic_write(out, text + "\n")

    save()
    for match in payload["matches"]:
        if match["slot"] in done:
            continue
        mode = _resolve_mode(match["league_name"])
        try:
            kickoff = datetime.fromisoformat(
                match["match_date"] + "T" + match["match_time"]).replace(tzinfo=BEIJING)
            if datetime.now(BEIJING) >= kickoff:
                raise ValueError("trial_match_already_started")
            capture_start = datetime.now(BEIJING)
            cmd = [
                sys.executable, "-B", str(root / "okooo_save_snapshot.py"),
                "--league", match["league_name"], "--team1", match["home_team"],
                "--team2", match["away_team"], "--match-id", match["match_id"],
                "--date", match["match_date"], "--time", match["match_time"],
                "--driver", "local-chrome", "--overwrite", "--no-odds-fresh-session",
                "--out-dir", str(evidence_dir),
                "--chrome-user-data-dir", str(root / ".okooo-scraper/chrome_profile"),
            ]
            cp = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=600)
            if cp.returncode:
                raise ValueError("trial_fetch_failed:" + cp.stderr[-4000:])
            snapshot_path = Path(cp.stdout.strip().splitlines()[-1])
            if not snapshot_path.resolve().is_relative_to(evidence_dir.resolve()):
                raise ValueError("trial_snapshot_outside_run")
            snapshot = json.loads(snapshot_path.read_text())
            if any((snapshot.get(k) or {}).get("verification_required")
                   or (snapshot.get(k) or {}).get("blocked")
                   for k in ("欧赔", "亚值", "大小球")):
                raise ValueError("trial_access_verification_required")
            if (str(snapshot.get("match_id")) != match["match_id"]
                    or _beijing_time(snapshot["captured_at"]) < capture_start.replace(microsecond=0)):
                raise ValueError("trial_fresh_snapshot_required")
            checks = verify_pages(snapshot, match, base_dir=base_dir)
            odds = extract_current_odds(snapshot)
            quality = assess_full_real_market(odds)
            if not quality["passed"]:
                raise ValueError("trial_missing_real_markets:" + ",".join(quality["missing_markets"]))
            result = build_lightweight_prediction_result(
                snapshot=odds, league_name=match["league_name"], league_code=mode["league_code"],
                home_team=match["home_team"], away_team=match["away_team"],
                match_date=match["match_date"], match_time=match["match_time"],
                match_id=match["match_id"], base_dir=base_dir, defer_publication=True)
            temporal = persistence_time_gate(result)
            if result.get("prediction_blocked") or not temporal["passed"]:
                raise ValueError(result.get("blocked_reason") or temporal.get("reason"))
            result.update(
                issue=issue, issue_slot=match["slot"], issue_mode="market_trial",
                production_qualified=False, execution_policy=report["execution_policy"],
                source_page_checks=checks, persistence_time_gate=temporal,
                snapshot_path=str(snapshot_path),
                snapshot_sha256=hashlib.sha256(snapshot_path.read_bytes()).hexdigest(),
                retrieved_memory_explanation="用户授权14场盘口模型试运行，仅本期交付。",
            )
            if baseline.get("issue") == issue:
                prior = next((p for p in baseline.get("predictions", [])
                              if all(p.get(k) == match.get(k) for k in (
                                  "slot", "match_id", "home_team", "away_team",
                                  "match_date", "match_time", "league_name"))), {})
                prior_result = prior.get("result") or {}
                if prior_result.get("market_snapshot") and not prior_result.get("prediction_blocked"):
                    comparison = compare_market_basis(prior_result["market_snapshot"], odds)
                    result["market_comparison_basis"] = comparison
                    if comparison["changed_markets"]:
                        report["warnings"].append(
                            f"第{match['slot']}场公司集合变化：{'、'.join(comparison['changed_markets'])}；"
                            "聚合概率差异不能全部归因于变盘。")
            report["predictions"].append({**match, "mode": "market_trial", "result": result})
            report["success_count"] += 1
        except Exception as exc:
            report["predictions"].append({**match, "mode": "market_trial", "error": str(exc),
                                          "result": {"prediction_blocked": True, "blocked_reason": str(exc)}})
            report["error_count"] += 1
            if any(token in str(exc) for token in ("verification_required", "access_blocked", "403", "circuit")):
                report["state"] = "access_verification_required"
                save()
                break
        save()
    else:
        report["state"] = ("partial" if report["success_count"] else "failed") if report["error_count"] else "complete"
        from domain.football_pool import build_pool_portfolios
        report["pool_portfolios"] = build_pool_portfolios(report["predictions"])
        save()
    completed = {item["slot"] for item in report["predictions"]}
    report["pending_slots"] = [m["slot"] for m in payload["matches"] if m["slot"] not in completed]
    report["blocked_count"] = sum(bool((item.get("result") or {}).get("prediction_blocked"))
                                  for item in report["predictions"])
    return report
