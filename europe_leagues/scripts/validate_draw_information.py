"""Research only: small feature groups trained on earlier prematch quote metadata."""

import argparse
from collections import Counter, defaultdict
from datetime import date
import gzip
import hashlib
import json
import math
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from collectors.aliasing import load_team_alias_map, normalize_team_name
from domain.draw_classifier import fit, predict, outcome_probabilities
from domain.draw_discriminative_features import ARMS, VERSION, observe
from domain.draw_research import logit
from domain.market_quality import assess_full_real_market
from domain.prediction_evidence import parse_time, probabilities
from validate_league_draw_models import LEAGUES, CN, load


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def histories(aliases):
    result, hashes, conflicts = {}, {}, []
    for league in LEAGUES:
        grouped = defaultdict(list)
        for path in sorted((ROOT/league).glob("teams_*.md")):
            hashes[str(path)] = sha(path)
            for number, line in enumerate(path.read_text().splitlines(), 1):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if len(cells) < 6 or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", cells[0]):
                    continue
                score = re.fullmatch(r"(\d+)-(\d+)", cells[3])
                if not score or re.search(r"进行中|友谊|欧冠|欧联|欧协|杯", cells[5]):
                    continue
                date.fromisoformat(cells[0])
                h, a = [normalize_team_name(league, cells[i], aliases) for i in (2, 4)]
                row = dict(date=cells[0], home=h, away=a, hg=int(score[1]),
                           ag=int(score[2]), source=str(path), source_line=number)
                grouped[(row["date"], h, a)].append(row)
        bad = [v for v in grouped.values() if len({(r["hg"], r["ag"]) for r in v}) > 1]
        conflicts.extend(bad)
        result[league] = [v[0] for v in grouped.values() if v not in bad]
    return result, hashes, conflicts


def build(inputs, evidence, baseline, fixtures, aliases, season_start):
    paired = {r["id"]: r for r in evidence}
    formal = {}
    for league in LEAGUES:
        payload = load(baseline/f"latest_{league}.json.gz")
        if payload["failures"] or not all(payload["checks"].values()):
            raise ValueError("baseline_replay_failed")
        for r in payload["matches"]:
            formal[r["record"]["match_id"]] = r["arms"]["after"]["formal"]
    rows, excluded = [], Counter()
    for job in inputs["jobs"]:
        r = job["record"]
        if not assess_full_real_market(job["after"])["passed"]:
            excluded["three_market_gate"] += 1
            continue
        p = probabilities(formal[r["match_id"]].get("final_probabilities"))
        if p is None:
            raise ValueError("missing_formal_probability")
        h, a = [normalize_team_name(r["league"], r[k], aliases) for k in ("home", "away")]
        ev = paired.get(r["match_id"])
        values, audit = observe(job["after"], fixtures[r["league"]], h, a, r["date"],
                                paired_draw_change=(ev["features"].get("paired_draw_change") if ev else None),
                                season_start=season_start)
        market = [1/float(job["after"]["欧赔"]["final"][k]) for k in ("home", "draw", "away")]
        market = [v/sum(market) for v in market]
        values["market_draw_logit"] = logit(market[1])
        captured = parse_time(r.get("captured_at"))
        kickoff = parse_time(f'{r["date"]}T{r["match_time"]}')
        trainable = bool(ev and r.get("prematch_capture") and captured and kickoff
                         and captured < kickoff and ev["source_sha256"] == r["source_sha256"]
                         and ev["date"] == r["date"] and ev["home"] == r["home"] and ev["away"] == r["away"])
        hg, ag = map(int, r["actual"].split("-"))
        if not trainable:
            excluded["not_prematch_metadata_training"] += 1
        rows.append({"id": r["match_id"], "league": r["league"], "date": r["date"],
                     "home": h, "away": a, "actual": r["actual"],
                     "y": 0 if hg > ag else 1 if hg == ag else 2,
                     "total_goals": hg+ag, "features": values, "feature_audit": audit,
                     "market": market, "final": p,
                     "final_pick": ("主胜", "平局", "客胜").index(formal[r["match_id"]]["prediction"]),
                     "training_eligible": trainable,
                     "capture_evidence": "metadata_only_not_independent_identity_certification"})
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate_match")
    return rows, dict(excluded)


def walk(rows):
    output, folds, checks = [], [], Counter()
    for league in LEAGUES:
        cohort = [r for r in rows if r["league"] == league]
        for day in sorted({r["date"] for r in cohort}):
            training = [r for r in cohort if r["training_eligible"]]
            artifacts = {arm: fit(training, league=league, cutoff=day,
                                 feature_keys=keys, market_offset=True) for arm, keys in ARMS.items()}
            ready = all(a is not None for a in artifacts.values())
            if ready:
                for arm, artifact in artifacts.items():
                    # Adversarial check: modify all same-day/future labels.
                    changed = [{**r, "y": (r["y"]+1)%3} if r["date"] >= day else r
                               for r in training]
                    assert artifact == fit(changed, league=league, cutoff=day,
                                           feature_keys=ARMS[arm], market_offset=True)
                    assert artifact["training_max_date"] < day
                    checks["same_day_future_label_invariance"] += 1
            folds.append({"league": league, "date": day, "ready": ready, "artifacts": artifacts})
            for row in (r for r in cohort if r["date"] == day):
                r = {**row, "fitted": ready}
                for arm, artifact in artifacts.items():
                    q = predict(r["features"], artifact, league=league, cutoff=day) if ready else None
                    r[arm] = outcome_probabilities(q, r["final"]) if ready else r["final"]
                    r[arm+"_pick"] = max(range(3), key=r[arm].__getitem__) if ready else r["final_pick"]
                output.append(r)
    return output, folds, dict(checks)


def measure(rows, arm):
    if not rows:
        return {"n": 0}
    pick = lambda r: r["final_pick"] if arm == "final" else (
        max(range(3), key=r["market"].__getitem__) if arm == "market" else r[arm+"_pick"])
    hits = sum(pick(r) == r["y"] for r in rows)
    draws = sum(r["y"] == 1 for r in rows)
    dp, dh = sum(pick(r) == 1 for r in rows), sum(pick(r) == r["y"] == 1 for r in rows)
    pos, neg = [r[arm][1] for r in rows if r["y"] == 1], [r[arm][1] for r in rows if r["y"] != 1]
    return {"n": len(rows), "hits": hits, "actual_draws": draws, "draw_picks": dp,
            "draw_hits": dh, "draw_false_positives": dp-dh,
            "draw_recall": dh/draws if draws else None, "draw_precision": dh/dp if dp else None,
            "nll": sum(-math.log(max(r[arm][r["y"]], 1e-12)) for r in rows)/len(rows),
            "brier": sum(sum((r[arm][i]-int(r["y"] == i))**2 for i in range(3)) for r in rows)/len(rows),
            "draw_auc": sum((a>b)+.5*(a==b) for a in pos for b in neg)/(len(pos)*len(neg)) if pos and neg else None,
            "new_correct": sum(pick(r) == r["y"] and r["final_pick"] != r["y"] for r in rows),
            "lost_correct": sum(pick(r) != r["y"] and r["final_pick"] == r["y"] for r in rows),
            "probability_mean": [sum(r[arm][i] for r in rows)/len(rows) for i in range(3)]}


def summarize(rows):
    arms = ("final", "market", *ARMS)
    return {arm: measure(rows, arm) for arm in arms}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--evidence", type=Path, required=True)
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a fresh output directory")
    aliases = load_team_alias_map(str(ROOT))
    fixtures, hashes, conflicts = histories(aliases)
    paths = [args.inputs, args.evidence, ROOT/"okooo_team_aliases.json",
             ROOT/"domain/draw_discriminative_features.py", Path(__file__),
             ROOT/"domain/draw_classifier.py",
             *(args.baseline/f"latest_{l}.json.gz" for l in LEAGUES)]
    hashes.update({str(p): sha(p) for p in paths})
    args.output.mkdir(parents=True)
    protocol = {"version": VERSION, "arms": ARMS, "same_day_excluded": True,
                "training": "league_independent_expanding_whole_dates",
                "minimum_training": 30, "minimum_each_binary_class": 5,
                "ridge": .15, "market_logit_offset": True, "class_weighting": False,
                "primary_history": "cross_season_same_venue_last5_previous5",
                "sensitivity": "current_season_only_2026-07-01",
                "postmatch_training": False, "production_promotion": False,
                "baseline": "actual_current_formal_CLI_same_original_inputs",
                "candidate_decision": "raw_probability_argmax_no_ledger_bypass_in_production",
                "limitations": "Reused samples; quote capture metadata and dated score reconstruction lack independent prematch identity/execution certification."}
    (args.output/"protocol.json").write_text(json.dumps(protocol, ensure_ascii=False, indent=2))
    all_results, all_folds, all_checks = {}, {}, {}
    for window, start in (("cross_season", None), ("current_season", "2026-07-01")):
        rows, exclusions = build(load(args.inputs), load(args.evidence), args.baseline,
                                 fixtures, aliases, start)
        predictions, folds, checks = walk(rows)
        primary = [r for r in predictions if r["training_eligible"] and r["fitted"]]
        result = {"input_n": len(load(args.inputs)["jobs"]), "gate_passed_n": len(rows),
                  "training_eligible_n": sum(r["training_eligible"] for r in rows),
                  "exclusions": exclusions, "primary_oof": summarize(primary),
                  "all_with_warmup_fallback": summarize(predictions), "by_league": {},
                  "feature_availability": {l: {k: sum(r["features"].get(k) is not None for r in rows if r["league"]==l)
                                             for k in ARMS["combined"]} for l in LEAGUES}}
        for league in LEAGUES:
            cohort = [r for r in primary if r["league"] == league]
            dates = sorted({r["date"] for r in cohort})
            tail = set(dates[math.floor(len(dates)*.8):])
            result["by_league"][league] = {"oof": summarize(cohort),
                "last20_percent_dates_reused_not_holdout": summarize([r for r in cohort if r["date"] in tail]),
                "high_score_draws_2_2_or_above": summarize([r for r in cohort if r["y"] == 1 and r["total_goals"] >= 4]),
                "low_score_draws_0_0_or_1_1": summarize([r for r in cohort if r["y"] == 1 and r["total_goals"] < 4])}
        with gzip.open(args.output/f"{window}_predictions.json.gz", "wt") as stream:
            json.dump(predictions, stream, ensure_ascii=False)
        with gzip.open(args.output/f"{window}_folds.json.gz", "wt") as stream:
            json.dump(folds, stream, ensure_ascii=False)
        all_results[window], all_folds[window], all_checks[window] = result, folds, checks
        print(window, json.dumps(result["primary_oof"], ensure_ascii=False), flush=True)
    # Mutate same-day/future score evidence without altering dated past features.
    history_checks = 0
    for r in rows:
        l, d = r["league"], r["date"]
        changed = [{**x, "hg": x["hg"]+7, "ag": x["ag"]+3} if x["date"] >= d else x for x in fixtures[l]]
        from domain.draw_discriminative_features import venue_features
        for start in (None, "2026-07-01"):
            assert venue_features(fixtures[l], r["home"], r["away"], d, season_start=start) == venue_features(
                changed, r["home"], r["away"], d, season_start=start)
            history_checks += 1
    assert hashes == {p: sha(p) for p in hashes}, "Research sources changed"
    audit = {"source_hashes_unchanged": True, "source_hashes": hashes,
             "history_conflicts": conflicts, "history_invariance_checks": history_checks,
             "fitting_checks": all_checks, "postmatch_training_n": 0,
             "certified_dated_lineup_n": 0, "promotion": False}
    (args.output/"metrics.json").write_text(json.dumps(all_results, ensure_ascii=False, indent=2))
    (args.output/"audit.json").write_text(json.dumps(audit, ensure_ascii=False, indent=2))
    lines = ["# 平局区分特征补强验证", "",
             "按联赛分别使用更早日期的赛前报价元数据训练，执行严格整日隔离。"
             "所有对照使用当前正式CLI在同一原始盘口输入上的概率及最终方向。"
             "样本已经反复研究，赛事身份与执行时间未独立认证；属于历史研究，不能认作实战增益。",
             "", "## 输入与特征", "",
             f"输入{result['input_n']}场，三盘合格{result['gate_passed_n']}场，"
             f"可用于历史研究训练的赛前时间元数据{result['training_eligible_n']}场。"
             "赛后重抓盘口进入训练0场；有认证时间及身份的阵容记录0场。",
             "", "市场总球由去水大球报价按亚洲拆注、走盘、半赢半输口径反推Poisson总量；"
             "它是模型假设下的市场量，不是实测xG。欧亚背离仅检查热门方与让球方方向是否相反。",
             "主队最近5个主场和客队最近5个客场分别组合攻防均值，与盘口总球比较残差；"
             "前5个同主客窗口至少3场才计算均衡变化。任一窗口不足保留缺失。",
             "", "候选使用市场平率logit作为偏置，固定正则，无平局类别提权。"
             "offset_only用于区分校准收益与新增特征收益；existing_compact是原有三项静态盘口对照。"
             "研究候选按真实概率首选计分，未接入生产账本；不能把原始候选结果称作完整链改判效果。", ""]
    for window, result in all_results.items():
        lines += [f"## {'跨赛季主客场窗口' if window=='cross_season' else '仅本赛季敏感性'}", "",
                  "主分析限定有赛前时间元数据、已满足此前训练门槛的同场集合。", "",
                  "| 方案 | n | 总命中 | 平局命中/实平 | 选平/误报 | 精确率 | 召回率 |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for arm, m in result["primary_oof"].items():
            if m["n"]:
                lines.append(f"| {arm} | {m['n']} | {m['hits']} | {m['draw_hits']}/{m['actual_draws']} | "
                             f"{m['draw_picks']}/{m['draw_false_positives']} | "
                             f"{m['draw_precision'] or 0:.2%} | {m['draw_recall'] or 0:.2%} |")
        lines += ["", "| 方案 | NLL | Brier | 平局AUC | 救回 | 误伤 |",
                  "|---|---:|---:|---:|---:|---:|"]
        for arm, m in result["primary_oof"].items():
            if m["n"]:
                lines.append(f"| {arm} | {m['nll']:.6f} | {m['brier']:.6f} | "
                             f"{m['draw_auc'] or 0:.3f} | {m['new_correct']} | {m['lost_correct']} |")
        lines += ["", "### 逐联赛同场比较", "",
                  "| 联赛 | 方案 | 总命中/n | 平局命中/实平 | 选平/误报 | NLL | Brier |",
                  "|---|---|---:|---:|---:|---:|---:|"]
        for league, data in result["by_league"].items():
            for arm, m in data["oof"].items():
                if m["n"]:
                    lines.append(f"| {CN[league]} | {arm} | {m['hits']}/{m['n']} | "
                                 f"{m['draw_hits']}/{m['actual_draws']} | {m['draw_picks']}/{m['draw_false_positives']} | "
                                 f"{m['nll']:.4f} | {m['brier']:.4f} |")
    lines += ["", "## 验证证据与风险边界", "",
              f"同日及未来比分扰动不变检查{history_checks}项；"
              f"同日及未来标签扰动不变检查{sum(v['same_day_future_label_invariance'] for v in all_checks.values())}项。"
              f"比分冲突组{len(conflicts)}组，冲突记录不参与特征。全部来源哈希保持一致。",
              "高比分平局、低比分平局、末段日期及各特征覆盖率均保存在逐联赛指标中；"
              "末段已被此前研究使用，不是独立留出。候选缺乏实战认证；生产调权维持关闭。",
              "", "证据为项目内部单来源记录，来源间不独立，外部真实性未获得三个独立数据源交叉确认。",
              "", "## 数据来源", "",
              f"- 原始盘口输入：[{args.inputs.name}]({args.inputs})。",
              f"- 赛前报价元数据：[{args.evidence.name}]({args.evidence})。",
              f"- 当前正式CLI基线：[{args.baseline.name}]({args.baseline})。",
              "- [完整指标](metrics.json)、[日期及来源审计](audit.json)、[固定实验方案](protocol.json)。",
              "- [跨赛季逐场证据](cross_season_predictions.json.gz)、[仅本赛季逐场证据](current_season_predictions.json.gz)。"]
    (args.output/"report.md").write_text("\n".join(lines))


if __name__ == "__main__":
    main()
