"""Read-only descriptive analysis of actual bookmaker prices and historical scores."""
from pathlib import Path
from collections import defaultdict, Counter
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone, timedelta
import hashlib
import json
import re

ROOT = Path("/Users/bytedance/trae_projects")
PROJECT = ROOT / "europe_leagues"
OUT = Path(__file__).parent
TZ = timezone(timedelta(hours=8))
LEAGUES = {
    "premier_league": "英超", "la_liga": "西甲", "serie_a": "意甲",
    "bundesliga": "德甲", "ligue_1": "法甲",
}
ALIAS = {**{k: k for k in LEAGUES}, **{v: k for k, v in LEAGUES.items()}}
TARGETS = ["1.44", "1.66", "1.88", "2.33"]
results = defaultdict(list)
source_files = {}
audit = Counter()
excluded = []
team_aliases = {}


def read_json(p):
    raw = p.read_bytes()
    source_files[str(p)] = hashlib.sha256(raw).hexdigest()
    return json.loads(raw)


def norm_score(value):
    m = re.fullmatch(r"\s*(\d+)\s*[-:：]\s*(\d+)\s*", str(value or ""))
    return [int(m[1]), int(m[2])] if m else None


def add_result(mid, league, date, home, away, score, time, source):
    score = norm_score(score)
    if not mid or not score:
        return
    results[str(mid)].append(dict(
        league=league, date=date, home=canonical(league, home), away=canonical(league, away), score=score,
        time=time, source=source,
    ))


def canonical(league, name):
    return team_aliases.get(league, {}).get(name, name)


def time_value(value):
    m = re.search(r"(?<!\d)([012]\d:[0-5]\d)(?!\d)", str(value or ""))
    return m[1] if m else ""


def timestamp(value):
    try:
        d = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)
    except (ValueError, TypeError, AttributeError):
        return None


def exact_price(value, paired_only=True):
    try:
        d = Decimal(str(value))
        if not d.is_finite() or d <= 1 or d != d.quantize(Decimal("0.01")):
            return None
        s = format(d, ".2f")
        if paired_only and (s[-1] != s[-2] or s[-1] == "0"):
            return None
        return s
    except (InvalidOperation, ValueError):
        return None


for league, mapping in read_json(PROJECT / "okooo_team_aliases.json").items():
    team_aliases[league] = {}
    for name, aliases in mapping.items():
        for alias in [name, *aliases]:
            team_aliases[league][alias] = name

for league in LEAGUES:
    for season in ("2025-26", "2026-27"):
        p = PROJECT / league / f"teams_{season}.md"
        if not p.exists():
            continue
        raw = p.read_bytes()
        source_files[str(p)] = hashlib.sha256(raw).hexdigest()
        for line in raw.decode().splitlines():
            cols = [v.strip() for v in line.strip().strip("|").split("|")]
            if len(cols) < 6 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cols[0]):
                continue
            mid = re.search(r"MatchID[:：]\s*(\d+)", cols[5])
            if mid:
                add_result(mid[1], league, cols[0], cols[2], cols[4],
                           cols[3], time_value(cols[1]), str(p))
    p = PROJECT / ".okooo-scraper/backtest" / league / "backtest_results.jsonl"
    if p.exists():
        raw = p.read_bytes()
        source_files[str(p)] = hashlib.sha256(raw).hexdigest()
        for line in raw.decode().splitlines():
            if line.strip():
                d = json.loads(line)
                add_result(d["match_id"], league, d["date"], d["home"], d["away"],
                           d.get("actual_score", d.get("score")), time_value(d.get("time")),
                           str(p))

p = PROJECT / ".okooo-scraper/runtime/result_sync_registry.json"
for d in read_json(p).values():
    if d.get("status") == "completed":
        add_result(d.get("external_match_id"), d.get("league_code"), d.get("match_date"),
                   d.get("home_team"), d.get("away_team"), d.get("actual_score"),
                   time_value(d.get("match_time")), str(p))

p = ROOT / "fourteen_26158_hit_coverage.json"
if p.exists():
    for d in read_json(p)["matches"]:
        add_result(d["match_id"], ALIAS.get(d["league"], d["league"]),
                   d["match_date"], d["home_team"], d["away_team"],
                   d["actual_score"], d["match_time"], str(p))

snapshot_paths = list((PROJECT / ".okooo-scraper/snapshots").rglob("*.json"))
for rel in ("refreshed_accuracy_2026-10-28/raw", "draw_matchid_refetch_2026-10-28/raw",
            "fourteen_26158_refresh_evidence_20261104_165743"):
    folder = ROOT / rel
    if folder.exists():
        snapshot_paths.extend(folder.rglob("*.json"))

candidates = defaultdict(list)
for p in sorted(set(snapshot_paths)):
    d = read_json(p)
    if not isinstance(d, dict) or "欧赔" not in d or "match_id" not in d:
        audit["not_market_snapshot"] += 1
        continue
    league = ALIAS.get(d.get("league_code") or d.get("league"), d.get("league"))
    if league not in LEAGUES:
        audit["non_five_league_snapshot"] += 1
        continue
    audit["five_league_snapshots_scanned"] += 1
    mid = str(d.get("match_id"))
    date = d.get("match_date")
    matched = [
        r for r in results[mid] if r["league"] == league and r["date"] == date
        and r["home"] == canonical(league, d.get("home_team"))
        and r["away"] == canonical(league, d.get("away_team"))
    ]
    all_id_results = [r for r in results[mid] if r["league"] == league and r["date"] == date]
    if not matched:
        reason = "result_identity_mismatch" if all_id_results else "no_matching_finished_result"
        audit[reason] += 1
        excluded.append(dict(path=str(p), match_id=mid, date=date, reason=reason))
        continue
    scores = {tuple(r["score"]) for r in all_id_results}
    identities = {(r["home"], r["away"]) for r in all_id_results}
    if len(scores) != 1 or len(identities) != 1:
        reason = "result_score_conflict" if len(scores) != 1 else "result_identity_conflict"
        audit[reason] += 1
        excluded.append(dict(path=str(p), match_id=mid, date=date, reason=reason,
                             result_records=all_id_results))
        continue
    euro = d["欧赔"]
    if euro.get("found") is False or euro.get("parsed") is False:
        audit["euro_unparsed"] += 1
        continue
    # A bookmaking company row is required; do not round consensus/averages.
    quotes = defaultdict(set)
    for c in euro.get("companies", []):
        name = str(c.get("company", ""))
        if not name or "均" in name or "平均" in name:
            audit["average_rows_excluded"] += 1
            continue
        for stage in ("initial", "final"):
            row = c.get(stage) or {}
            for side in ("home", "draw", "away"):
                price = exact_price(row.get(side), paired_only=False)
                if price:
                    quotes[(stage, side, price)].add(name)
    if not quotes:
        audit["no_valid_bookmaker_prices"] += 1
        continue
    captured = timestamp(d.get("captured_at"))
    kickoff_times = {r["time"] for r in matched if r.get("time")}
    kickoff = timestamp(f"{date}T{next(iter(kickoff_times))}:00") if len(kickoff_times) == 1 else None
    if captured and kickoff:
        timing = "prematch" if captured < kickoff else "at_or_after_kickoff"
    elif captured and captured.date().isoformat() < date:
        timing = "prematch"
    elif captured and captured.date().isoformat() > date:
        timing = "at_or_after_kickoff"
    else:
        timing = "timing_unverified"
    candidates[mid].append(dict(
        match_id=mid, league=league, date=date, home=d["home_team"], away=d["away_team"],
        score=list(next(iter(scores))), captured_at=d.get("captured_at"),
        kickoff_at=kickoff.isoformat() if kickoff else None, timing=timing,
        path=str(p), sha256=source_files[str(p)], result_sources=sorted({r["source"] for r in matched}),
        quotes=quotes, sort_at=captured or datetime.min.replace(tzinfo=TZ),
    ))


def pick_snapshots(timing=None):
    picked = []
    for group in candidates.values():
        eligible = [d for d in group if timing is None or d["timing"] == timing]
        if eligible:
            picked.append(max(eligible, key=lambda d: (d["sort_at"], len(d["quotes"]), d["path"])))
    return picked


latest = pick_snapshots()
prematch = pick_snapshots("prematch")


def summarize(picked, stage, side_filter=("home", "away"), favorite_only=False):
    buckets = defaultdict(list)
    for d in picked:
        grouped = defaultdict(lambda: defaultdict(set))
        for (st, side, price), names in d["quotes"].items():
            if st == stage or stage == "either":
                grouped[side][price].update(names)
        for side in side_filter:
            for price, names in grouped[side].items():
                if exact_price(price) is None:
                    continue
                if favorite_only:
                    # Restrict to quotations where this side is shorter than both other outcomes.
                    qualifying = set()
                    for company in names:
                        other_prices = []
                        for oside in ("home", "draw", "away"):
                            if oside != side:
                                other_prices.extend(
                                    Decimal(op) for op, ns in grouped[oside].items() if company in ns
                                )
                        if len(other_prices) == 2 and all(Decimal(price) < op for op in other_prices):
                            qualifying.add(company)
                    names = qualifying
                    if not names:
                        continue
                hg, ag = d["score"]
                actual = "home" if hg > ag else "away" if hg < ag else "draw"
                outcome = "draw" if actual == "draw" else "win" if actual == side else "loss"
                if side == "draw":
                    outcome = "draw_hit" if actual == "draw" else "draw_miss"
                buckets[price].append(dict(
                    match_id=d["match_id"], league=d["league"], date=d["date"],
                    home=d["home"], away=d["away"], score=f"{hg}-{ag}", side=side,
                    outcome=outcome, companies=sorted(names), captured_at=d["captured_at"],
                    kickoff_at=d["kickoff_at"], timing=d["timing"], path=d["path"],
                    snapshot_sha256=d["sha256"], result_sources=d["result_sources"],
                ))
    summary = {}
    for price in sorted(set(buckets) | set(TARGETS), key=Decimal):
        rows = buckets[price]
        counts = Counter(r["outcome"] for r in rows)
        n = len(rows)
        summary[price] = dict(
            unique_matches=len({r["match_id"] for r in rows}), side_observations=n,
            wins=counts["win"], draws=counts["draw"], losses=counts["loss"],
            not_wins=counts["draw"] + counts["loss"],
            not_win_rate=(counts["draw"] + counts["loss"]) / n if n else None,
            loss_rate=counts["loss"] / n if n else None,
            draw_hits=counts["draw_hit"], draw_misses=counts["draw_miss"],
            quoted_company_side_count=sum(len(r["companies"]) for r in rows),
            timing_counts=dict(Counter(r["timing"] for r in rows)),
        )
    return dict(summary=summary, observations=dict(buckets))


def pack(picked):
    return {
        "finished_match_count": len(picked),
        "season_counts": dict(Counter("2025-26" if d["date"] < "2026-07-01" else "2026-27" for d in picked)),
        "league_counts": dict(Counter(d["league"] for d in picked)),
        "timing_counts": dict(Counter(d["timing"] for d in picked)),
        "date_range": [min(d["date"] for d in picked), max(d["date"] for d in picked)] if picked else [],
        "initial": summarize(picked, "initial"),
        "final": summarize(picked, "final"),
        "either": summarize(picked, "either"),
        "final_favorite_only": summarize(picked, "final", favorite_only=True),
        "draw_prices": summarize(picked, "final", side_filter=("draw",)),
        "by_season": {
            season: summarize([d for d in picked if ("2025-26" if d["date"] < "2026-07-01" else "2026-27") == season], "final")
            for season in ("2025-26", "2026-27")
        },
        "by_league": {league: summarize([d for d in picked if d["league"] == league], "final")
                      for league in LEAGUES},
    }


data = dict(
    generated_at=datetime.now(TZ).isoformat(),
    scope="local_five_league_bookmaker_price_descriptive_history",
    definitions={
        "paired_price": "Exact decimal cents repeat: x.11/x.22/.../x.99; excludes x.00 and all averages.",
        "main_stage": "Latest valid captured snapshot per MatchID, using final labelled bookmaker rows.",
        "initial_stage": "Page-labelled initial; native first-opening availability is not asserted.",
        "downside_proxy": "Paired-price home/away side fails to win (draw+loss); not Asian handicap settlement.",
        "match_identity": "Exact MatchID, league, date, home/away order; explicit existing alias map only, no fuzzy matches.",
        "duplicates": "One snapshot per MatchID per cohort; companies deduplicated per price and side. Different sides are separate observations.",
        "qualification": "Descriptive single-provider research. Post-kickoff records cannot validate prematch prediction ability.",
    },
    audit=dict(audit), latest=pack(latest), prematch=pack(prematch),
    excluded=excluded, source_file_sha256=source_files,
)

for cohort in ("latest", "prematch"):
    for stage in ("initial", "final", "either", "final_favorite_only"):
        for price, s in data[cohort][stage]["summary"].items():
            assert s["wins"] + s["draws"] + s["losses"] == s["side_observations"]
            assert s["not_wins"] == s["draws"] + s["losses"]
            assert s["unique_matches"] <= s["side_observations"]
            rows = data[cohort][stage]["observations"].get(price, [])
            assert len({(r["match_id"], r["side"]) for r in rows}) == len(rows)

def pct(value):
    return f"{value:.1%}" if value is not None else "—"


def table(stats, prices=TARGETS):
    lines = [
        "| 欧赔价位 | 比赛数/方向数 | 对应方赢/平/输 | 未赢次数 | 未赢率 | 直接输球率 |",
        "|---|---:|---|---:|---:|---:|",
    ]
    for price in prices:
        s = stats[price]
        lines.append(f"| {price} | {s['unique_matches']}/{s['side_observations']} | {s['wins']}/{s['draws']}/{s['losses']} | "
                     f"{s['not_wins']} | {pct(s['not_win_rate'])} | {pct(s['loss_rate'])} |")
    return "\n".join(lines)


lines = [
    "# 欧赔对子价位历史统计", "",
    f"统计生成时间：{data['generated_at']}。范围为本地五大联赛真实公司报价与已有完赛比分的交集。", "",
    "## 统计范围与口径", "",
    f"主样本：{len(latest)} 场已完赛比赛，日期 {data['latest']['date_range'][0]} 至 {data['latest']['date_range'][1]}。"
    f"赛季分布：{data['latest']['season_counts']}；联赛分布：{data['latest']['league_counts']}。", "",
    "对子指小数两位相同的精确报价，例如 1.44、1.66、1.88、2.33。排除整数 x.00、"
    "平均行和共识均值；不会把 1.435 或均值 1.4418 四舍五入后计入 1.44。"
    "同一比赛多个公司报同一价位只计一场；同一比赛主客双方同价时计两个方向观察，比例以方向观察为分母。", "",
    "“下路”在本报告暂采用欧赔对应主/客方未赢（平局＋输球）的代理口径，直接输球另列。"
    "这不是亚洲让球下盘赢盘率；赢球但输盘不能由此表判断。平赔对子单独统计。", "",
    "主表使用每个 MatchID 最新有效快照中公司行的 final 字段，表示采集页当前/终盘，"
    "不保证为开赛前最后一笔。初盘是页面 initial 标签，不宣称已证明原生首次开盘。"
    "赛前保存子样本单独统计；赛后补抓样本仅作历史机制研究。", "",
    "## 四个重点价位：初盘或当前盘出现过", "",
    "合并同一比赛、同一方向的初盘与当前盘报价后去重。"
    "若同一价位曾出现在主客两个方向，分别记录两次方向观察。", "",
    table(data["latest"]["either"]["summary"]), "",
    "## 四个重点价位：页面当前/终盘", "",
    table(data["latest"]["final"]["summary"]), "",
    "## 四个重点价位：页面标记初盘", "",
    table(data["latest"]["initial"]["summary"]), "",
    "## 对子赔率方同时为该公司三项最低赔率", "",
    "这张表进一步排除对子价位属于非热门方向的情况。尤其 2.33 未必是热门赔率。", "",
    table(data["latest"]["final_favorite_only"]["summary"]), "",
    "## 赛前保存子样本", "",
    f"共 {len(prematch)} 场，以明确保存早于开球时间，或保存日严格早于北京比赛日为条件。"
    "仅有文件采集时间不等价于完整赛前不可变证据链，故不据此宣称模型验证通过。", "",
    table(data["prematch"]["final"]["summary"]), "",
    "## 按赛季分开", "",
]
for season in ("2025-26", "2026-27"):
    lines += [f"### {season}", "", table(data["latest"]["by_season"][season]["summary"]), ""]
lines += ["## 按联赛分开", ""]
for league, label in LEAGUES.items():
    lines += [f"### {label}", "", table(data["latest"]["by_league"][league]["summary"]), ""]
all_prices = [p for p, s in data["latest"]["final"]["summary"].items() if s["side_observations"]]
all_rows = data["latest"]["final"]["observations"]
unique_paired = len({r["match_id"] for rows in all_rows.values() for r in rows})
unique_paired_either = len({
    r["match_id"] for rows in data["latest"]["either"]["observations"].values() for r in rows
})
data["latest"]["all_paired_unique_matches_final"] = unique_paired
data["latest"]["all_paired_unique_matches_either"] = unique_paired_either
lines += [
    "## 所有实际出现的对子价位", "",
    f"主客胜公司当前盘报价至少出现一个对子价位的比赛合计 {unique_paired} 场；"
    f"初盘或当前盘出现过则为 {unique_paired_either} 场。"
    "下表跨价位重复比赛不能相加得总场数；一个比赛可以同时出现多个价位。", "",
    table(data["latest"]["final"]["summary"], all_prices), "",
    "## 平赔对子", "",
    "| 价位 | 出现比赛数 | 实际平局 | 实际非平局 |",
    "|---|---:|---:|---:|",
]
for p, s in data["latest"]["draw_prices"]["summary"].items():
    if s["side_observations"]:
        lines.append(f"| {p} | {s['unique_matches']} | {s['draw_hits']} | {s['draw_misses']} |")
lines += [
    "", "## 解释边界与审计", "",
    "这些统计描述“至少有一家可用公司报出该价位”的历史结果，"
    "公司覆盖不同会影响出现次数。多家公司多数报价、平均概率与投注回报不是同一指标。"
    "不同赔率本身有不同的基础胜率，不能仅凭未赢率认定某个对子数字导致冷门；"
    "本轮不据此改预测概率或触发方向性调权。", "",
    f"最新快照时间分类：{data['latest']['timing_counts']}。"
    "在开球后采集包含赛中或赛后，不能统称赛前冻结终盘。", "",
    f"采集/匹配审计：{dict(audit)}。身份、赛果冲突与缺少完赛比分的逐条排除记录见 statistics.json。", "",
    "报价与赛果来源是本项目保留的澳客盘口、SoT、赛果同步和历史回测记录。"
    "属于本地单源描述性统计，未补充独立跨源验证；并非全网所有比赛总体。", "",
    "## 1.44 当前盘直接输球明细", "",
    "| 日期 | 联赛 | 比赛与比分 | 1.44方向 | 公司 |",
    "|---|---|---|---|---|",
]
for r in sorted(data["latest"]["final"]["observations"]["1.44"], key=lambda r: r["date"]):
    if r["outcome"] == "loss":
        lines.append(f"| {r['date']} | {LEAGUES[r['league']]} | {r['home']} {r['score']} {r['away']} | "
                     f"{'主胜' if r['side']=='home' else '客胜'} | {', '.join(r['companies'])} |")
lines += [
    "", "## 证据与复算", "",
    "[完整统计、逐场公司报价与文件散列](statistics.json)。"
    "每条观察包含 MatchID、主客顺序、比分、公司名单、采集时间、原始快照路径及 SHA256；"
    "源文件列表亦包含比分文件散列。", "",
    "复算命令：", "",
    "```bash",
    '"/Users/bytedance/trae_projects/.venv/bin/python3" -B '
    '"/Users/bytedance/trae_projects/paired_odds_history_20261105/analyze.py"',
    "```", "",
]
(OUT / "report.md").write_text("\n".join(lines))
# Keep all aggregate statistics, and retain row-level evidence for the four requested prices.
# Seasonal/league breakdowns can be recomputed from these rows; avoid duplicating them.
for cohort in ("latest", "prematch"):
    for stage in ("initial", "final", "either", "final_favorite_only", "draw_prices"):
        data[cohort][stage]["observations"] = {
            p: rows for p, rows in data[cohort][stage]["observations"].items() if p in TARGETS
        }
    for group in ("by_season", "by_league"):
        for stats in data[cohort][group].values():
            stats.pop("observations", None)
(OUT / "statistics.json").write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
print(json.dumps({
    "audit": data["audit"],
    "coverage": {k: v for k, v in data["latest"].items() if k.endswith("counts") or k in ("finished_match_count", "date_range")},
    "all_paired_unique_matches": unique_paired,
    "all_paired_unique_matches_either": unique_paired_either,
    "targets_either": {p: data["latest"]["either"]["summary"][p] for p in TARGETS},
    "targets_latest": {p: data["latest"]["final"]["summary"][p] for p in TARGETS},
    "targets_initial": {p: data["latest"]["initial"]["summary"][p] for p in TARGETS},
    "targets_prematch": {p: data["prematch"]["final"]["summary"][p] for p in TARGETS},
}, ensure_ascii=False, indent=2))
