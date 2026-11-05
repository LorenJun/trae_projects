"""Validate independent binary draw probabilities against current formal CLI outputs."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from domain.conditional_outcome import ConditionalOutcomeService
from domain.draw_classifier import ARMS, VERSION, enrich, fit, walk
from domain.draw_research import historical_features, market_features
from domain.fusion_learning import paired_quality
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import probabilities
from collectors.aliasing import load_team_alias_map, normalize_team_name
from validate_league_draw_models import LEAGUES, CN, load, scores


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_rows(source, inputs, cutoff):
    jobs = {j["record"]["match_id"]: j for j in load(inputs)["jobs"]}
    service = ConditionalOutcomeService(ROOT)
    aliases = load_team_alias_map(str(ROOT))
    rows, excluded = [], Counter()
    for league in LEAGUES:
        _, goals, xgs = service.dataset(league)
        for match in load(source/f"latest_{league}.json.gz")["matches"]:
            record = match["record"]
            if record["date"] >= cutoff:
                excluded["same_day_or_future"] += 1
                continue
            job = jobs[record["match_id"]]
            if not assess_full_real_market(job["after"])["passed"]:
                excluded["three_market_gate"] += 1
                continue
            if not record.get("prematch_capture"):
                excluded["postmatch_capture"] += 1
                continue
            market, values, movement = market_features(job["after"])
            home, away = (normalize_team_name(league, record[k], aliases) for k in ("home", "away"))
            history, audit, _ = historical_features(goals, xgs, home, away, record["date"])
            core = match["arms"]["after"]["core"]
            final = probabilities(core["final_probabilities"])
            if final is None:
                raise ValueError(f"Missing formal baseline: {record['match_id']}")
            hg, ag = map(int, record["actual"].split("-"))
            rows.append({"id": record["match_id"], "league": league, "date": record["date"],
                         "home": home, "away": away, "actual": record["actual"],
                         "y": 0 if hg > ag else 1 if hg == ag else 2,
                         "final": final, "market": market,
                         "features": enrich({**values, **history}, market),
                         "history_audit": audit, "movement_audit": movement,
                         "captured_at": record["captured_at"],
                         "evidence": "prematch_capture_dated_reconstruction_not_certified"})
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("Duplicate model sample")
    return rows, dict(excluded)


def binary_metrics(rows, arm):
    if not rows:
        return {"n": 0}
    grouped = defaultdict(lambda: [0, 0, 0.])
    ordered = sorted(rows, key=lambda r: r[f"{arm}_q"], reverse=True)
    total_draws = sum(r["y"] == 1 for r in rows)
    negatives = len(rows)-total_draws
    wins, lower_negatives = 0., 0
    # Mann-Whitney AUC with half credit for ties; grouped AP is also tie invariant.
    for r in rows:
        q = r[f"{arm}_q"]
        grouped[q][int(r["y"] == 1)] += 1
    for q in sorted(grouped):
        n0, n1, _ = grouped[q]
        wins += n1*(lower_negatives+.5*n0)
        lower_negatives += n0
    tp, seen, ap = 0, 0, 0.
    for q in sorted(grouped, reverse=True):
        n0, n1, _ = grouped[q]
        tp += n1
        seen += n0+n1
        ap += (n1/total_draws)*(tp/seen) if total_draws else 0.
    def selection(rs):
        d = sum(r["y"] == 1 for r in rs)
        return {"n": len(rs), "draws": d, "precision": d/len(rs) if rs else None,
                "recall": d/total_draws if total_draws else None}
    bins = []
    for low, high in ((0., .2), (.2, .3), (.3, .4), (.4, .5), (.5, 1.01)):
        bucket = [r for r in rows if low <= r[f"{arm}_q"] < high]
        bins.append({"range": [low, high], **selection(bucket),
                     "mean_probability": sum(r[f"{arm}_q"] for r in bucket)/len(bucket) if bucket else None})
    return {"n": len(rows), "actual_draws": total_draws,
            "draw_prevalence": total_draws/len(rows),
            "auc": wins/(total_draws*negatives) if total_draws and negatives else None,
            "average_precision": ap if total_draws else None,
            "binary_50_percent": selection([r for r in rows if r[f"{arm}_q"] >= .5]),
            "top_20_percent": selection(ordered[:math.ceil(len(rows)*.2)]),
            "bins": bins}


def paired(rows, arm, baseline):
    pairs = [(r["date"], r[baseline], r[arm], r["y"]) for r in rows]
    q = paired_quality(pairs)
    if rows:
        daily = defaultdict(list)
        for day, before, after, y in pairs:
            daily[day].append(math.log(max(before[y], 1e-12))-math.log(max(after[y], 1e-12)))
        mean = sum(map(sum, daily.values()))/len(rows)
        se = math.sqrt(len(daily)/(len(daily)-1)*sum(
            (sum(v)-len(v)*mean)**2 for v in daily.values()))/len(rows) if len(daily)>1 else math.inf
        # Five leagues, two fitted arms, three routing policies, two benchmarks.
        upper = mean+NormalDist().inv_cdf(1-.05/60)*se
        q.update(multiplicity=60, adjusted_nll_upper=upper,
                 passed=bool(q["passed"] and upper<0 and len(rows)>=30))
    return q


def summary(rows):
    arms = ("final", "market", *(a+s for a in ARMS for s in ("", "_fixed", "_adaptive")))
    results = {}
    for arm in arms:
        result = scores(rows, arm)
        if rows and arm not in ("final", "market"):
            result["rescued"] = sum(max(range(3), key=r[arm].__getitem__)==r["y"]
                                    and max(range(3), key=r["final"].__getitem__)!=r["y"] for r in rows)
            result["damaged"] = sum(max(range(3), key=r[arm].__getitem__)!=r["y"]
                                    and max(range(3), key=r["final"].__getitem__)==r["y"] for r in rows)
            result["paired"] = {b: paired(rows, arm, b) for b in ("final", "market")}
            result["passed"] = all(q["passed"] for q in result["paired"].values())
        results[arm] = result
    return {"outcomes": results, "binary": {a: binary_metrics(rows, a) for a in ARMS}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cutoff", default="2026-10-28")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory to retain prior evidence")
    paths = [args.inputs, *(args.source/f"latest_{l}.json.gz" for l in LEAGUES),
             ROOT/"okooo_team_aliases.json"]
    for league in LEAGUES:
        paths.extend(ROOT/league/n for n in ("teams_2026-27.md",
                     "season_fixtures_understat.json", "team_xg_understat.json"))
    before = {str(p): sha(p) for p in paths}
    args.output.mkdir(parents=True)
    protocol = {"version": VERSION, "role": "historical_research_only", "promotion": False,
                "cutoff_exclusive": args.cutoff, "same_day_excluded": True,
                "training": "league_independent_expanding_whole_dates",
                "minimum_training": 30, "minimum_per_binary_class": 5,
                "ridge": .15, "class_weighting": False, "draw_ceiling": None,
                "arms": {k: list(v) for k, v in ARMS.items()},
                "routes": ["probability_argmax", "fixed_50_percent", "past_oof_threshold"],
                "thresholds": [.35,.40,.45,.50,.55,.60], "multiplicity": 60,
                "threshold_evidence": "prior_date_oof_only_min25_min5draws",
                "fresh_holdout": False,
                "limitations": "此前已研究此样本；赛前采集时间未完成独立身份认证，xG事后重建。"}
    (args.output/"protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    rows, excluded = build_rows(args.source, args.inputs, args.cutoff)
    predicted, folds = walk(rows)
    result = {"protocol": protocol, "excluded": excluded, "eligible": len(rows),
              "validation": len(predicted), "pooled": summary(predicted), "leagues": {},
              "production_promotion": False,
              "actual_cli_execution": json.loads((args.source/"presentation_manifest.json").read_text())["actual_cli_execution"]}
    for league in LEAGUES:
        cohort = [r for r in predicted if r["league"] == league]
        days = sorted({r["date"] for r in cohort})
        tail = set(days[math.floor(len(days)*.8):])
        result["leagues"][league] = {**summary(cohort),
            "tail_last20_percent_dates_not_fresh_holdout": summary([r for r in cohort if r["date"] in tail]),
            "eligible": sum(r["league"]==league for r in rows)}
        print(league, json.dumps(result["leagues"][league]["outcomes"], ensure_ascii=False), flush=True)
    if before != {str(p): sha(p) for p in paths}:
        raise RuntimeError("Research sources changed")
    result["input_sha256"] = before
    result["input_hashes_unchanged"] = True
    result["code_sha256"] = {str(p.relative_to(ROOT)): sha(p) for p in
        (Path(__file__), ROOT/"domain/draw_classifier.py", ROOT/"domain/draw_research.py",
         ROOT/"domain/conditional_outcome.py")}
    (args.output/"metrics.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    with open(args.output/"predictions.jsonl", "w") as stream:
        for r in predicted:
            stream.write(json.dumps(r, ensure_ascii=False)+"\n")
    with gzip.open(args.output/"folds.json.gz", "wt") as stream:
        json.dump(folds, stream, ensure_ascii=False)
    latest = {l: {a: fit(rows, league=l, cutoff=args.cutoff, arm=a) for a in ARMS} for l in LEAGUES}
    (args.output/"models.json").write_text(json.dumps(latest, ensure_ascii=False, indent=2))
    with open(args.output/"features.csv", "w", newline="") as stream:
        fields = ["id", "league", "date", "home", "away", "actual", "captured_at", *ARMS["binary_joint"]]
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, r["features"].get(k)) for k in fields})
    lines = ["# 独立平局二分类模型验证", "",
             f"训练候选样本 {len(rows)} 场；整日日期外验证 {len(predicted)} 场。"
             f"排除原因：{excluded}。生产启用：否。",
             "训练目标为平局/非平局；不设平局概率上限、不做过采样、不统一加平。",
             "主客分胜负比例保留正式模型，独立模型只估计平局概率。", "",
             "| 联赛 | 方案 | n | 总命中 | 平局命中/实平 | 选平数 | 精确率 | 召回率 | NLL | Brier |",
             "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for league, data in {"pooled": result["pooled"], **result["leagues"]}.items():
        for arm, m in data["outcomes"].items():
            if not m["n"]:
                continue
            lines.append(f"| {CN.get(league,'总体')} | {arm} | {m['n']} | {m['hits']} | "
                         f"{m['draw_hits']}/{m['actual_draws']} | {m['draw_picks']} | "
                         f"{(m['draw_precision'] or 0):.2%} | {(m['draw_recall'] or 0):.2%} | "
                         f"{m['nll']:.4f} | {m['brier']:.4f} |")
    lines += ["", "binary_market：静态三盘及固定交互；binary_joint：再加入可比变盘与赛前真实比分/xG窗口。",
              "无后缀：独立概率三项排序；fixed：只在独立平局概率≥50%且平局为首选时替换。",
              "adaptive：阈值仅从此前日期外预测中选择；此前至少25场、5场平局，"
              "替换至少5场、精确率≥40%、净救回≥3场，否则保留正式基准。",
              "三类决策全部报告；阈值不等于平局概率，禁止为满足阈值强改概率排序。", "",
              "| 联赛 | 模型 | AUC | AP | 实平率 | 概率前20%精确率 | 概率≥50%选中/命中 |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for league, data in result["leagues"].items():
        for arm, m in data["binary"].items():
            if m["n"]:
                pick = m["binary_50_percent"]
                lines.append(f"| {CN[league]} | {arm} | {m['auc']:.3f} | "
                             f"{m['average_precision']:.3f} | {m['draw_prevalence']:.2%} | "
                             f"{(m['top_20_percent']['precision'] or 0):.2%} | {pick['n']}/{pick['draws']} |")
    lines += ["", "AUC衡量排序；AP应高于本联赛实平率才体现筛选价值。"
              "这些指标不能替代整体命中与概率质量联合检验。",
              "联合探索验收：同场比较正式模型和市场，NLL赛日聚类区间经60次比较校正后上界<0、"
              "Brier改善、总命中不下降、至少30场。全部指标与后期稳定性见metrics.json。",
              "本样本已用于前期研究，没有全新留出集；即使探索验收通过也不能自动上线。",
              "三盘合格不代表盘口赛前身份认证完成。赛后采集全部排除；"
              "赛前采集时间继承原审计，历史xG只能保证事件日隔离，无法证明当时可获得性。",
              "训练标准化、标签、攻防窗口、阈值验证均严格排除同日与未来。"
              "folds.json.gz留存每折参数与阈值，models.json为截止日五联赛参数。",
              "独立模型仅研究旁路，不修改正式概率、赛果、RAG、MEMORY或赛前冻结。", "",
              "复现：", "", "```bash",
              "../.venv/bin/python3 -B scripts/validate_draw_classifier.py "
              f"--source {args.source} --inputs {args.inputs} --output <新输出目录>",
              "```", ""]
    (args.output/"report.md").write_text("\n".join(lines))
    print("OUTPUT", args.output, "eligible", len(rows), "validation", len(predicted), flush=True)


if __name__ == "__main__":
    main()
