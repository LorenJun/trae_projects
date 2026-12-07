#!/usr/bin/env python3
"""Read-only source ingestion, linked Markdown compilation and cutoff-safe search."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime, timezone, timedelta
import hashlib
import json
from pathlib import Path
import re
import sys
from functools import wraps
from vault_integrity import atomic_write, maintenance_lock, publish, recover, safe_path, sha_bytes, validate

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT.parent / "europe_leagues"
sys.path.insert(0, str(BASE))
from storage.archive import PredictionArchiveStore
from storage.sot_persistence import SotPersistenceFacade
from domain.prediction_evidence import historical_eligibility
from domain.market_quality import assess_full_real_market
from domain.market_review import build_market_review_snapshot
from collectors.aliasing import load_team_alias_map
from scripts.repair_shadow_source_conflicts import _load_team_rows, _find_team_row
from runtime.evidence_clock import parse_time
from runtime.paths import get_default_paths

BJ = timezone(timedelta(hours=8))
LEAGUES = {
    "premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
    "bundesliga": "德甲", "ligue_1": "法甲", "world_cup": "世界杯",
}
LABELS = {
    "home": "主", "away": "客", "draw": "平", "balanced": "均衡",
    "unknown": "缺证", "home_deepen": "主向升盘", "away_deepen": "客向升盘",
    "stable": "不变", "up": "升", "down": "降",
    "euro_asian_same_direction": "欧亚同向",
    "euro_asian_partial_divergence": "欧亚部分背离",
    "euro_asian_divergence": "欧亚背离",
    "over": "大", "under": "小", "none": "缺证", "tie": "并列",
}
VERSION = 2


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return hashlib.sha256(encoded(value).encode()).hexdigest()


def file_hash(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path, content):
    safe_path(ROOT, str(path.relative_to(ROOT)))
    atomic_write(path, content)


def compiler_fingerprint():
    return digest({p.name: file_hash(p) for p in
                   (Path(__file__), Path(__file__).with_name("vault_integrity.py"))})


def annotations_fingerprint():
    return digest({str(p.relative_to(ROOT)): file_hash(safe_path(ROOT, str(p.relative_to(ROOT)), "annotations/"))
                   for p in sorted((ROOT / "annotations").rglob("*.md"))})


def maintained(func):
    @wraps(func)
    def call(*args, **kwargs):
        with maintenance_lock(ROOT):
            return func(*args, **kwargs)
    return call


def load_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def docs():
    selected = [
        "runtime/season_reviews/2026-27_five_leagues_master_review.md",
        "runtime/season_reviews/2025-26_five_leagues_master_review.md",
        ".okooo-scraper/runtime/prediction_review_learning.json",
        "docs/LEAGUE_TOTALS_RUNTIME.md", "docs/PAIRED_ODDS_RUNTIME.md",
        "docs/PREDICTION_FLOW_CURRENT.md", "docs/WATER_DATA_CONTRACT.md",
        "docs/ADMISSION_POLICY_CURRENT.md",
        "docs/KNOWLEDGE_MANAGEMENT.md", "docs/ARCHITECTURE.md",
        "docs/PROJECT_STATE_CURRENT.md",
        "domain/league_strategies/la_liga/strategy.py",
        "domain/market_review.py", "domain/market_quality.py",
        "domain/prediction_evidence.py",
        "storage/archive.py", "storage/sot_persistence.py",
    ]
    paths = {BASE / p for p in selected}
    paths.update(BASE.glob("runtime/recent_five_leagues_review_*.md"))
    paths.update(BASE.glob("*/teams_*.md"))
    paths.update(BASE.glob("**/team_alias*.json"))
    paths.add(get_default_paths(str(BASE)).alias_map_path)
    return {str(p.relative_to(BASE)): file_hash(p) for p in sorted(paths) if p.is_file()}


def source():
    archive = PredictionArchiveStore(str(BASE)).load()
    hashes = {key: digest(record) for key, record in sorted(archive.items())}
    state = asdict(SotPersistenceFacade(BASE).load_state())
    stamp = {"archive_records": hashes, "documents": docs(), "storage": state}
    return archive, stamp, digest(stamp)


def score(value):
    found = re.fullmatch(r"(\d+)\s*[-:：]\s*(\d+)", str(value or "").strip())
    return tuple(map(int, found.groups())) if found else None


def move(value):
    if value is None:
        return "unknown"
    return "up" if value > 0.001 else "down" if value < -0.001 else "stable"


def norm_water(value, fmt):
    if not isinstance(value, (int, float)):
        return None
    if fmt == "decimal":
        return round(value - 1, 4)
    if fmt in {"hong_kong", "hongkong", "hk"}:
        return value
    return None


def projection(key, record, rows, aliases):
    full = record.get("full_prediction") or {}
    full = full if isinstance(full, dict) else {}
    league = str(record.get("league_code") or record.get("league") or "unknown")
    date = str(record.get("match_date") or record.get("date") or "")
    try:
        dt = datetime.strptime(date, "%Y-%m-%d")
        year = dt.year if dt.month >= 7 else dt.year - 1
        season = str(dt.year) if league == "world_cup" else f"{year}-{str(year + 1)[-2:]}"
    except ValueError:
        season = "unknown"
    market = record.get("market_snapshot") or full.get("market_snapshot") or {}
    gate = assess_full_real_market(market)
    allowed, reason = historical_eligibility(record)
    review = build_market_review_snapshot(record)
    row = _find_team_row(record, rows, aliases)
    result = score(record.get("actual_score"))
    gaps = []
    if not allowed:
        gaps.append(reason)
    if not gate["passed"]:
        gaps.append("three_market_incomplete:" + ",".join(gate["missing_markets"]))
    result_status = "verified"
    if not row:
        result_status = "teams_sot_unmatched"
    elif row["match_date"] != date:
        result_status = "teams_sot_date_mismatch"
    elif score(row["score"]) is None or any(w in row["note"] for w in ("延期", "未完赛", "取消", "推迟")):
        result_status = "teams_sot_not_completed"
    elif not result or result != score(row["score"]):
        result_status = "teams_sot_score_mismatch_or_missing"
    elif not row["external_match_id"] or not record.get("external_match_id"):
        result_status = "missing_external_match_identity"
    elif str(record["external_match_id"]) != row["external_match_id"]:
        result_status = "external_match_identity_mismatch"
    if result_status != "verified":
        gaps.append(result_status)
    match_time = str(record.get("match_time") or full.get("match_time") or "")
    kickoff = parse_time(f"{date}T{match_time}") if date and match_time else None
    available = parse_time(record.get("as_of_time") or record.get("timestamp") or full.get("timestamp"))
    captured = parse_time(market.get("captured_at"))
    clock_status = "verified_prematch"
    if not kickoff or not available:
        clock_status = "missing_prediction_or_kickoff_time"
    elif available >= kickoff:
        clock_status = "post_kickoff_prediction"
    elif not captured:
        clock_status = "missing_market_capture_time"
    elif captured > available or captured >= kickoff:
        clock_status = "invalid_market_capture_time"
    if clock_status != "verified_prematch":
        gaps.append(clock_status)
    identity = market.get("identity_verified") is True
    if not identity:
        gaps.append("missing_market_identity_verification")
    research_ok = allowed and gate["passed"] and result_status == "verified" and bool(review.get("available"))
    prematch_ok = research_ok and clock_status == "verified_prematch" and identity
    outcome = ("home" if result[0] > result[1] else "away" if result[1] > result[0] else "draw") if result else None
    tags = None
    if review.get("available"):
        asian = review.get("asian") or {}
        totals = review.get("totals") or {}
        fmt = asian.get("water_format")
        hwater = norm_water((asian.get("final") or {}).get("home_water"), fmt)
        kelly = (review.get("kelly") or {}).get("final") or {}
        lowest = "unknown"
        if all(isinstance(kelly.get(k), (int, float)) for k in ("home", "draw", "away")):
            low = min(kelly[k] for k in ("home", "draw", "away"))
            winners = [k for k in ("home", "draw", "away") if kelly[k] == low]
            lowest = winners[0] if len(winners) == 1 else "tie"
        tags = {
            "season": season,
            "euro": (review.get("euro") or {}).get("direction", "unknown"),
            "asian": asian.get("handicap_move", "unknown"),
            "home_water": "high" if hwater is not None and hwater >= 1.0 else "low" if hwater is not None else "unknown",
            "totals": move(totals.get("line_delta")),
            "kelly": lowest,
            "alignment": review.get("alignment", "unknown"),
            "baseline": review.get("comparison_mode", "unverified"),
            "panel": (asian.get("water_comparison") or {}).get("panel_status", "unverified"),
        }
    # Keep evidence compact; never copy large DOM blobs, models, or RAG payloads.
    field_names = [
        "match_id", "internal_match_id", "external_match_id", "teams_match_id", "league",
        "match_date", "match_time", "home_team", "away_team", "as_of_time", "timestamp",
        "archived_at", "saved_at", "actual_score", "actual_winner", "predicted_winner",
        "prediction_evidence_status", "market_identity_status", "market_quarantine_reason",
        "historical_eligibility", "historical_quarantine_reason", "model_version",
    ]
    return {
        "source_key": key, "source_record_sha256": digest(record),
        "source_fields": {k: record[k] for k in field_names if k in record},
        "field_paths": {"review": "build_market_review_snapshot(record)",
                        "market_gate": "assess_full_real_market(record.market_snapshot or record.full_prediction.market_snapshot)",
                        "prediction_time": "record.as_of_time or record.timestamp or record.full_prediction.timestamp"},
        "league": league, "date": date, "season": season,
        "home": record.get("home_team"), "away": record.get("away_team"),
        "result": record.get("actual_score"), "outcome": outcome,
        "prediction": record.get("predicted_winner"), "review": review,
        "market_metadata": {k: market.get(k) for k in ("captured_at", "identity_verified", "market_capture_mode", "source") if k in market},
        "team_evidence": row, "three_market_gate": gate,
        "research_eligible": research_ok, "prematch_eligible": prematch_ok,
        "clock_status": clock_status, "result_status": result_status,
        "gaps": sorted(set(gaps)), "tags": tags,
    }


def pattern_id(case):
    return digest([case["league"], case["tags"]])[:16]


def title(tags):
    return " / ".join([
        tags["season"],
        "欧赔" + LABELS.get(tags["euro"], tags["euro"]),
        "亚盘" + LABELS.get(tags["asian"], tags["asian"]),
        "主水" + {"high": "高", "low": "低", "unknown": "缺证"}[tags["home_water"]],
        "大小球" + LABELS.get(tags["totals"], tags["totals"]),
        "凯利" + LABELS.get(tags["kelly"], tags["kelly"]),
        LABELS.get(tags["alignment"], tags["alignment"]),
    ])


def stats(cases):
    n = len(cases)
    counts = Counter(c["outcome"] for c in cases)
    return {"n": n, "wdl": {k: counts[k] for k in ("home", "draw", "away")},
            "distribution": {k: round(counts[k] / n, 4) if n else None for k in ("home", "draw", "away")}}


def table(cases, prefix="../cases/"):
    lines = ["| 日期 | 比赛 | 比分 | 赛前证据 |", "|---|---|---|---|"]
    for c in sorted(cases, key=lambda c: (c["date"], c["id"])):
        lines.append(f'| {c["date"]} | [{c["home"]}－{c["away"]}]({prefix}{c["id"]}.md) | {c["result"] or "缺失"} | {"完整" if c["prematch_eligible"] else c["clock_status"]} |')
    return "\n".join(lines)


def dist_text(cases):
    s = stats(cases)
    if not s["n"]:
        return "0 场，无法估计。"
    return f'{s["n"]} 场；主/平/客 = ' + " / ".join(
        f'{s["wdl"][k]}（{s["distribution"][k]:.1%}）' for k in ("home", "draw", "away"))


@maintained
def build():
    recovered = recover(ROOT)
    archive, stamp, fingerprint = source()
    old_path = safe_path(ROOT, "manifest.json")
    old = load_json(old_path) if old_path.exists() else {}
    if old:
        errors, _ = validate(ROOT, old, digest, parse_time, pattern_id, check_pages=False)
        if errors:
            # Preserve the established diagnostic for human edits.
            raise RuntimeError("manual_edit_or_evidence_integrity:" + ";".join(errors))
    compiler_hash = compiler_fingerprint()
    annotation_hash = annotations_fingerprint()
    missing = any(not safe_path(ROOT, rel, "wiki/").is_file() for rel in old.get("generated_pages", {}))
    if (old.get("source_fingerprint") == fingerprint and old.get("compiler_sha256") == compiler_hash
            and old.get("annotations_sha256") == annotation_hash and not missing):
        print(encoded({"status": "unchanged", "recovered_publication": recovered, **old["summary"]}))
        return
    now = datetime.now(BJ).isoformat()
    rows = _load_team_rows(BASE)
    aliases = load_team_alias_map(str(BASE))
    projections = [projection(key, record, rows, aliases) for key, record in sorted(archive.items())]
    fixtures = defaultdict(list)
    for c in projections:
        if c["research_eligible"]:
            fixtures[(c["league"], c["date"], c["source_fields"].get("external_match_id"))].append(c)
    # One fixture, one statistical observation. Preserve all alternate archive versions.
    # Selection uses evidence and source clocks, never the outcome or prediction hit.
    for members in fixtures.values():
        chosen = min(members, key=lambda c: (
            not c["prematch_eligible"],
            c["source_fields"].get("as_of_time") or c["source_fields"].get("timestamp") or "9999",
            c["source_key"]))
        for c in members:
            if c is not chosen:
                c["research_eligible"] = c["prematch_eligible"] = False
                c["gaps"].append("duplicate_fixture_version")
                c["canonical_case"] = digest(chosen["source_key"])[:20]
    cases = []
    for c in projections:
        key = c["source_key"]
        evidence_hash = digest(c)
        raw_path = safe_path(ROOT, f"raw/records/{evidence_hash}.json")
        raw = {"projection": c, "knowledge_available_at": now, "projection_sha256": evidence_hash}
        if raw_path.exists():
            prior = load_json(raw_path)
            if prior["projection_sha256"] != evidence_hash or digest(prior["projection"]) != evidence_hash:
                raise RuntimeError("immutable_raw_hash_mismatch")
            raw = prior
        else:
            write(raw_path, encoded(raw) + "\n")
        c.update({"id": digest(key)[:20], "raw": str(raw_path.relative_to(ROOT)),
                  "knowledge_available_at": raw["knowledge_available_at"]})
        cases.append(c)
    # Refuse mixed snapshots if the source changes while compiling.
    _, _, after = source()
    if after != fingerprint:
        raise RuntimeError("source_changed_during_build; rerun against a stable source")
    source_docs = []
    for rel, sha in stamp["documents"].items():
        path = BASE / rel
        suffix = path.suffix
        raw_doc = safe_path(ROOT, "raw/documents/" + sha + suffix)
        content = path.read_bytes()
        if sha_bytes(content) != sha:
            raise RuntimeError("document_changed_during_build")
        if raw_doc.exists() and file_hash(raw_doc) != sha:
            raise RuntimeError("immutable_document_hash_mismatch")
        write(raw_doc, content)
        source_docs.append({"path": rel, "sha256": sha, "raw": str(raw_doc.relative_to(ROOT))})
    patterns = defaultdict(list)
    league_cases = defaultdict(list)
    for c in cases:
        league_cases[c["league"]].append(c)
        if c["research_eligible"] and c["tags"]:
            patterns[(c["league"], pattern_id(c))].append(c)
    generated = {}
    pages = {}

    def page(rel, text):
        text = "<!-- generated: tools/wiki.py; manual edits belong in annotations/ -->\n" + text + "\n"
        path = safe_path(ROOT, "wiki/" + rel, "wiki/")
        relative = str(path.relative_to(ROOT))
        pages[relative] = text
        generated[relative] = sha_bytes(text.encode())

    for c in cases:
        p = f'../patterns/{c["league"]}/{pattern_id(c)}.md'
        link = f"[盘口模式]({p})" if c["research_eligible"] and c["tags"] else "未入模式统计"
        row = c.get("team_evidence")
        team_link = f'[当前赛程原文]({Path(row["path"]).as_uri()})' if row else "未匹配到赛程原文"
        page(f'cases/{c["id"]}.md', f'''# {c["date"]} {c["home"]} vs {c["away"]}

联赛：{LEAGUES.get(c["league"], c["league"])} · {link}
赛季：{c["season"]}。{f'[同场统计版本]({c["canonical_case"]}.md)' if c.get("canonical_case") else ""}

证据缺口：{", ".join(c["gaps"]) or "本知识库检查项无缺口"}。
回顾样本：{c["research_eligible"]}；严格赛前样本：{c["prematch_eligible"]}。
`production_qualified=false`：知识库不授予模型资格。

赛果：{c["result"] or "缺失"}；原归档首选：{c["prediction"] or "未记录"}。
原首选仅作档案字段，不构成可比较的模型准确率。

知识首次可用时间：{c["knowledge_available_at"]}。
赛前时间检查：{c["clock_status"]}；赛果复核：{c["result_status"]}。

[冻结的精简证据](../../{c["raw"]}) · {team_link}

源键：`{c["source_key"]}`；整条归档逻辑散列：`{c["source_record_sha256"]}`。
精简证据保留原字段、字段路径、盘口转换结果及赛程行，不冒充原始网页。

```json
{json.dumps(c["review"], ensure_ascii=False, indent=2)}
```
''')
    for (league, pid), members in sorted(patterns.items()):
        tags = members[0]["tags"]
        strict = [c for c in members if c["prematch_eligible"]]
        # Euro direction is a signal label, never a predicted outcome.
        direction = tags["euro"]
        same = [c for c in members if c["outcome"] == direction]
        contrary = [c for c in members if c["outcome"] != direction]
        interpretation = (
            "欧亚背离时优先检查平局与弱侧保护；没有样本支持时降低方向确信度。"
            if "divergence" in tags["alignment"] else
            "欧亚同向仅说明报价信号一致；结合反向赛果、平局与穿盘风险检查，不能直接单选。"
        )
        page(f"patterns/{league}/{pid}.md", f'''# {LEAGUES.get(league, league)}：{title(tags)}

风险与边界：回顾赛果分布不等于未来预测概率。三盘、同日赛程、主客身份及比分已复核；
赛前时间完整性另列。小样本无生产资格，不自动迁移概率。

回顾分布（主/平/客）：{dist_text(members)}

严格赛前子集：{dist_text(strict)}

应对提示：{interpretation}
主水高低以已知水位格式转换到港水后 `>=1.0` 定义，仅供本Wiki分桶；
这不是线上西甲陷阱规则阈值。

基线语义：`{tags["baseline"]}`；机构面板证据：`{tags["panel"]}`。
来源初盘展示不证明两次真实采集；旧未验证机构面板不用于水位因果推断。

欧赔偏向相同赛果 {len(same)} 场，反向或平局 {len(contrary)} 场。
这是信号与结果的对照，不能称为某模型的命中/错失率。
并列凯利独立标记为 tie，不取任意一路。

{table(members, "../../cases/")}

{("当前样本没有反向赛果；不代表风险为零。" if not contrary else "案例列表包含反向/平局样本，应逐条核查。")}

`production_qualified=false` · 标签 `review-market-movement-correction`。
统计重编译时间：{now}；预测检索必须对知识时间与比赛日期同时执行严格截止。
''')
    for league, members in sorted(league_cases.items()):
        good = [c for c in members if c["research_eligible"]]
        strict = [c for c in members if c["prematch_eligible"]]
        links = [f'| [{title(v[0]["tags"])}](../patterns/{league}/{pid}.md) | {len(v)} | {len([c for c in v if c["prematch_eligible"]])} |'
                 for (lg, pid), v in sorted(patterns.items(), key=lambda item: (-len(item[1]), item[0])) if lg == league]
        page(f"leagues/{league}.md", f'''# {LEAGUES.get(league, league)}盘口与复盘

归档 {len(members)}；可回顾统计 {len(good)}；严格赛前证据 {len(strict)}。
未通过项保留在案例页与[缺口页](../gaps.md)，不混入分母。
本联赛独立分桶，不从其他联赛借用胜率。

| 模式 | 回顾样本 | 严格赛前 |
|---|---|---|
{chr(10).join(links) or "| 暂无可用模式 | 0 | 0 |"}

全部案例：

{table(members)}
''')
    gaps = Counter(g for c in cases for g in c["gaps"])
    page("gaps.md", "# 证据缺口与冲突\n\n同一案例可有多项缺口，以下计数不能相加为比赛数。\n\n"
         + "\n".join(f"- `{g}`：{n}" for g, n in gaps.most_common())
         + "\n\n存储口径冲突：旧记忆曾描述 JSON 主库/SQLite 影子库；本次按实际持久化门面读取，状态为\n\n```json\n"
         + json.dumps(stamp["storage"], ensure_ascii=False, indent=2)
         + "\n```\n\n此页报告读取状态，不执行切换或迁移。\n\n缺口案例：\n\n"
         + table([c for c in cases if c["gaps"]], "cases/"))
    page("sources.md", "# 来源索引\n\n归档走 `PredictionArchiveStore.load()`，由持久化门面选择现行源；逻辑记录散列用于新鲜度校验。\n"
         "不直接以 SQLite 物理文件散列作判断，也不加载会写缓存的大型 RAG。\n\n"
         + "\n".join(f'- [{d["path"]}](../{d["raw"]}) · SHA256 `{d["sha256"]}`' for d in source_docs)
         + "\n\n历史复盘原文中的旧指标仅代表原批次，未重新授予当前效果。")
    retired = defaultdict(list)
    for annotation in (ROOT / "annotations").rglob("*.md"):
        if annotation.is_symlink():
            raise RuntimeError("symlink_annotation:" + str(annotation))
        for target in re.findall(r"\]\(([^)]+)\)", annotation.read_text(encoding="utf-8")):
            if "://" in target or target.startswith("#"):
                continue
            path = (annotation.parent / target.split("#")[0]).resolve()
            if path.is_relative_to((ROOT / "wiki" / "patterns").resolve()) and path.suffix == ".md":
                rel = str(path.relative_to(ROOT))
                if rel not in pages:
                    safe_path(ROOT, rel, "wiki/patterns/")
                    retired[rel].append(str(annotation.relative_to(ROOT)))
    for rel, referrers in sorted(retired.items()):
        path = Path(rel)
        prefix = "../" * (len(path.parts) - 1)
        page(str(path.relative_to("wiki")), "# 历史模式已退出当前统计\n\n"
             "当前来源与质量门不再支持此模式的有效分母。本页仅保留历史解读链接，"
             "不提供当前胜率、预测概率或模型资格。\n\n"
             + f"[当前证据缺口]({prefix}wiki/gaps.md) · [当前联赛]({prefix}wiki/leagues/{path.parent.name}.md)\n\n"
             + "原解读（历史批次，不代表当前验收）：\n\n"
             + "\n".join(f"- [{r}]({prefix}{r})" for r in sorted(set(referrers)))
             + f"\n\n状态核验时间：{now}。`production_qualified=false`。")
    summary = {"archive_cases": len(cases), "research_cases": sum(c["research_eligible"] for c in cases),
               "prematch_cases": sum(c["prematch_eligible"] for c in cases),
               "pattern_pages": len(patterns), "leagues": len(league_cases), "source_documents": len(source_docs),
               "duplicate_versions_excluded": sum("duplicate_fixture_version" in c["gaps"] for c in cases),
               "retired_pattern_pages": len(retired)}
    page("index.md", "# 足球 LLMWiki\n\n先读[风险与缺口](gaps.md)，再按联赛进入盘口模式与案例。\n\n"
         + "\n".join(f'- [{LEAGUES.get(lg, lg)}](leagues/{lg}.md)：{len(cs)} 条归档' for lg, cs in sorted(league_cases.items()))
         + "\n\n[来源与冻结原文](sources.md) · [维护规则](../AGENTS.md) · [概念与规则版本](../annotations/market_rules.md)\n\n"
         + "人工解读保留生成日的历史观察；失效模式显示退出统计提示，不能沿用旧分母。\n\n"
         + "当前构建：\n\n```json\n" + json.dumps(summary, ensure_ascii=False, indent=2) + "\n```")
    manifest = {"schema": VERSION, "generated_at": now, "source_fingerprint": fingerprint,
                "compiler_sha256": compiler_hash, "source_stamp": stamp,
                "documents": source_docs, "cases": cases, "generated_pages": generated,
                "retired_pages": dict(retired), "annotations_sha256": annotation_hash, "summary": summary}
    errors, _ = validate(ROOT, {**manifest, "generated_pages": {}}, digest, parse_time, pattern_id,
                         check_layout=False)
    if errors:
        raise RuntimeError("new_evidence_integrity:" + ";".join(errors))
    if source()[2] != fingerprint:
        raise RuntimeError("source_changed_before_publication; rerun against a stable source")
    if annotations_fingerprint() != annotation_hash:
        raise RuntimeError("annotations_changed_during_build; retry against stable annotations")
    publish(ROOT, pages, manifest, old.get("generated_pages", {}), encoded)
    write(ROOT / "log" / (now.replace(":", "").replace("+", "_") + ".json"),
          encoded({"generated_at": now, "source_fingerprint": fingerprint, "compiler_sha256": compiler_hash,
                   "summary": summary, "previous_fingerprint": old.get("source_fingerprint")}) + "\n")
    print(encoded({"status": "built", "recovered_publication": recovered, **summary}))


def integrity(m):
    errors, checks = validate(ROOT, m, digest, parse_time, pattern_id)
    if safe_path(ROOT, "log/pending_build.json").exists():
        errors.append("pending_publication; run build to recover")
    if m.get("compiler_sha256") != compiler_fingerprint():
        errors.append("compiler_changed; rebuild")
    if "annotations_sha256" in m and m["annotations_sha256"] != annotations_fingerprint():
        errors.append("annotations_changed; rebuild")
    return errors, checks


@maintained
def lint():
    try:
        m = load_json(safe_path(ROOT, "manifest.json"))
        errors, checks = integrity(m)
    except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
        print(encoded({"status": "failed", "errors": ["invalid_manifest:" + str(exc)], "checks": {}}))
        return 1
    for p in list((ROOT / "wiki").rglob("*.md")) + list((ROOT / "annotations").rglob("*.md")) + [
            ROOT / "README.md", ROOT / "AGENTS.md", ROOT / "PROJECT_MANAGEMENT.md"]:
        if not p.is_file():
            errors.append("missing_navigation:" + str(p.relative_to(ROOT)))
            continue
        if p.is_symlink():
            errors.append("symlink_navigation:" + str(p.relative_to(ROOT)))
            continue
        for target in re.findall(r"\]\(([^)]+)\)", p.read_text(encoding="utf-8")):
            if "://" not in target and not target.startswith("#") and not (p.parent / target.split("#")[0]).exists():
                errors.append("broken_link:" + str(p.relative_to(ROOT)) + ":" + target)
    _, _, fingerprint = source()
    if fingerprint != m["source_fingerprint"]:
        errors.append("stale_source; rebuild")
    print(encoded({"status": "failed" if errors else "ok", "errors": errors, "checks": checks}))
    return 1 if errors else 0


@maintained
def query(args):
    if args.limit < 1:
        raise ValueError("--limit must be a positive integer")
    if args.mode == "predict" and args.include_gaps:
        raise ValueError("--include-gaps is research-only")
    if args.mode == "predict" and not args.before:
        raise ValueError("predict mode requires --before YYYY-MM-DD")
    if args.before and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", args.before):
        raise ValueError("--before requires YYYY-MM-DD")
    boundary = datetime.strptime(args.before, "%Y-%m-%d").date() if args.before else None
    m = load_json(safe_path(ROOT, "manifest.json"))
    errors, _ = integrity(m)
    if errors:
        raise RuntimeError("wiki_integrity_failed:" + ";".join(errors))
    if args.league and args.league not in {c["league"] for c in m["cases"]}:
        raise ValueError("unknown_league:" + args.league)
    _, _, fingerprint = source()
    if fingerprint != m["source_fingerprint"]:
        raise RuntimeError("stale_wiki; run build and lint before querying")
    selected = []
    rejected_time = 0
    for c in m["cases"]:
        if args.league and c["league"] != args.league:
            continue
        if args.mode == "predict":
            if not c["prematch_eligible"]:
                continue
            if parse_time(c["knowledge_available_at"]).astimezone(BJ).date() >= boundary or c["date"] >= args.before:
                rejected_time += 1
                continue
        elif boundary and c["date"] >= args.before:
            continue
        if not args.include_gaps and not c["research_eligible"]:
            continue
        haystack = encoded({k: c[k] for k in ("league", "date", "home", "away", "result", "tags", "gaps")})
        if args.text and args.text.casefold() not in haystack.casefold():
            continue
        selected.append(c)
    groups = defaultdict(list)
    for c in selected:
        if c["research_eligible"] and c["tags"]:
            groups[(c["league"], pattern_id(c))].append(c)
    output = {
        "mode": args.mode, "before": args.before,
        "notice": "回顾分布不是预测概率；不可使用整页聚合替代按截止日重算。" if args.mode == "research" else
                  "知识时间与比赛日期均严格早于截止日，仅使用赛前证据完整子集。",
        "production_qualified": False, "selected": len(selected), "rejected_knowledge_or_match_time": rejected_time,
        "returned": min(len(selected), args.limit), "truncated": len(selected) > args.limit,
        "patterns": [{"league": lg, "id": pid, "tags": cs[0]["tags"], **stats(cs)}
                     for (lg, pid), cs in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0]))],
        "cases": [{"id": c["id"], "league": c["league"], "date": c["date"], "home": c["home"],
                   "away": c["away"], "result": c["result"], "raw": c["raw"],
                   "prematch_eligible": c["prematch_eligible"], "gaps": c["gaps"],
                   "knowledge_available_at": c["knowledge_available_at"]} for c in selected[:args.limit]],
    }
    if source()[2] != fingerprint:
        raise RuntimeError("source_changed_during_query; retry against a stable source")
    print(json.dumps(output, ensure_ascii=False, indent=2))


@maintained
def status():
    m = load_json(safe_path(ROOT, "manifest.json"))
    errors, _ = integrity(m)
    current = source()[2]
    verification = load_json(ROOT / "verification.json") if (ROOT / "verification.json").is_file() else {}
    verification_current = (verification.get("source_fingerprint") == current
                            and verification.get("manifest_sha256") == file_hash(ROOT / "manifest.json")
                            and verification.get("verifier_sha256") == file_hash(Path(__file__).with_name("verify.py")))
    leagues = {}
    for league in sorted({c["league"] for c in m["cases"]}):
        cases = [c for c in m["cases"] if c["league"] == league]
        leagues[league] = {"archive": len(cases), "research": sum(c["research_eligible"] for c in cases),
                          "prematch": sum(c["prematch_eligible"] for c in cases)}
    output = {"status": "ok" if not errors and current == m["source_fingerprint"] else "needs_refresh",
              "generated_at": m["generated_at"], "source_current": current == m["source_fingerprint"],
              "verification_current": verification_current, "errors": errors,
              "summary": m["summary"], "leagues": leagues,
              "gaps": dict(Counter(g for c in m["cases"] for g in c["gaps"]).most_common()),
              "production_qualified": False}
    print(json.dumps(output, ensure_ascii=False, indent=2))
    return 0 if output["status"] == "ok" and verification_current else 1


@maintained
def refresh():
    from contextlib import redirect_stdout
    from io import StringIO
    import verify
    outputs = {}
    for name, func in (("build", build), ("lint", lint), ("verify", verify.main)):
        stream = StringIO()
        with redirect_stdout(stream):
            result = func()
        outputs[name] = json.loads(stream.getvalue())
        if result:
            print(encoded({"status": "failed", "steps": outputs}))
            return result
    print(encoded({"status": "ok", "steps": outputs}))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("build", help="append evidence and rebuild derived Markdown")
    sub.add_parser("lint", help="check hashes, links, counts and source freshness")
    sub.add_parser("status", help="inspect source, verification, league coverage and evidence gaps")
    sub.add_parser("refresh", help="build, lint and verify under one maintenance lock")
    q = sub.add_parser("query", help="recompute selected-case statistics without loading page aggregates")
    q.add_argument("--mode", choices=["research", "predict"], default="research")
    q.add_argument("--before", help="exclusive Beijing date, YYYY-MM-DD")
    q.add_argument("--league", help="exact league code")
    q.add_argument("--text", default="", help="literal search in structured tags/team names")
    q.add_argument("--include-gaps", action="store_true", help="research-only evidence inspection")
    q.add_argument("--limit", type=int, default=12)
    args = parser.parse_args()
    try:
        if args.command == "build":
            build()
        elif args.command == "lint":
            return lint()
        elif args.command == "status":
            return status()
        elif args.command == "refresh":
            return refresh()
        else:
            query(args)
    except (ValueError, RuntimeError, KeyError, OSError, TypeError) as exc:
        print(encoded({"status": "blocked", "reason": str(exc)}), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
