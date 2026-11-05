"""Independently recount feature research, validate fold lineage and uncertainty."""

import argparse
from collections import defaultdict
import gzip
import hashlib
import json
import math
from pathlib import Path
from statistics import NormalDist


def load(path):
    with (gzip.open(path, "rt") if str(path).endswith(".gz") else open(path)) as stream:
        return json.load(stream)


def pick(row, arm):
    return row["final_pick"] if arm == "final" else row[arm+"_pick"]


def recount(rows, arm):
    n = len(rows)
    if not n:
        return {"n": 0}
    draws = sum(r["y"] == 1 for r in rows)
    selected = [r for r in rows if pick(r, arm) == 1]
    dh = sum(r["y"] == 1 for r in selected)
    return {"n": n, "hits": sum(pick(r, arm) == r["y"] for r in rows),
            "actual_draws": draws, "draw_hits": dh, "draw_picks": len(selected),
            "draw_false_positives": len(selected)-dh,
            "draw_precision": dh/len(selected) if selected else None,
            "draw_recall": dh/draws if draws else None,
            "nll": sum(-math.log(max(r[arm][r["y"]], 1e-12)) for r in rows)/n,
            "brier": sum(sum((r[arm][i]-int(r["y"] == i))**2 for i in range(3)) for r in rows)/n}


def paired_interval(rows, arm, reference, field, multiplicity=50):
    groups = defaultdict(list)
    for row in rows:
        y = row["y"]
        if field == "nll":
            delta = math.log(max(row[reference][y], 1e-12))-math.log(max(row[arm][y], 1e-12))
        elif field == "brier":
            delta = sum((row[arm][i]-int(i==y))**2-(row[reference][i]-int(i==y))**2 for i in range(3))
        else:
            delta = int(pick(row, arm) == y)-int(pick(row, reference) == y)
        groups[row["date"]].append(delta)
    n, g = len(rows), len(groups)
    if n == 0 or g < 2:
        return {"n": n, "dates": g, "interval": None}
    mean = sum(map(sum, groups.values()))/n
    se = math.sqrt(g/(g-1)*sum((sum(v)-len(v)*mean)**2 for v in groups.values()))/n
    z = NormalDist().inv_cdf(1-.05/(2*multiplicity))
    return {"n": n, "dates": g, "delta": mean, "cluster_se": se,
            "interval_95_exploratory": [mean-1.96*se, mean+1.96*se],
            "multiplicity": multiplicity, "adjusted_interval": [mean-z*se, mean+z*se],
            "method": "paired_date_cluster_normal_approximation_reused_samples"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    protocol, metrics = load(args.output/"protocol.json"), load(args.output/"metrics.json")
    arms = list(protocol["arms"])
    audit = load(args.output/"audit.json")
    assert audit["source_hashes_unchanged"] and not audit["history_conflicts"]
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest() == h
               for p, h in audit["source_hashes"].items())
    checks, summaries = defaultdict(int), {}
    original = next(Path(p) for p in audit["source_hashes"] if p.endswith("audited_inputs.json.gz"))
    baseline = next(Path(p).parent for p in audit["source_hashes"] if p.endswith("latest_premier_league.json.gz"))
    archived = baseline/"inputs/audited_inputs.json.gz"
    assert hashlib.sha256(original.read_bytes()).digest() == hashlib.sha256(archived.read_bytes()).digest()
    manifest = load(baseline/"presentation_manifest.json")
    assert manifest["actual_cli_execution"] is True
    root = Path(__file__).resolve().parents[1]
    assert all(hashlib.sha256((root/p).read_bytes()).hexdigest() == h
               for p, h in manifest["code_hashes"].items())
    assert all(hashlib.sha256((root/p).read_bytes()).hexdigest() == h
               for p, h in manifest["source_hashes"].items())
    original_data = load(original)
    lineup_evidence = {
        "original_lineup_blocks": sum(bool(j["after"].get("阵容")) for j in original_data["jobs"]),
        "independently_verified_snapshot_identities": sum(
            j["after"].get("identity_verified") is True for j in original_data["jobs"]),
        "frozen_prematch_metadata_records": len(original_data.get("certified", [])),
        "frozen_records_with_execution_provenance": sum(
            bool(v.get("execution_provenance")) for _, v in original_data.get("certified", [])),
        "certified_lineups_used": 0,
    }
    checks["baseline_code_hashes"] = len(manifest["code_hashes"])
    checks["baseline_source_hashes"] = len(manifest["source_hashes"])
    checks["same_original_input_sha256"] = 1
    for window in metrics:
        rows = load(args.output/f"{window}_predictions.json.gz")
        folds = load(args.output/f"{window}_folds.json.gz")
        assert len({r["id"] for r in rows}) == len(rows)
        byfold = {(f["league"], f["date"]): f for f in folds}
        for row in rows:
            for matches in row["feature_audit"]["history"]["used_matches"].values():
                for batch in matches:
                    assert all(r["date"] < row["date"] for r in batch)
                    if window == "current_season":
                        assert all(r["date"] >= "2026-07-01" for r in batch)
                    checks["dated_venue_windows"] += 1
            for arm in arms:
                p = row[arm]
                assert all(math.isfinite(v) and 0<=v<=1 for v in p) and abs(sum(p)-1)<1e-12
                if not row["fitted"]:
                    assert p == row["final"] and row[arm+"_pick"] == row["final_pick"]
                    checks["warmup_fallback"] += 1
                    continue
                artifact = byfold[(row["league"], row["date"])]["artifacts"][arm]
                training = [r for r in rows if r["training_eligible"]
                            and r["league"] == row["league"] and r["date"] < row["date"]]
                assert artifact["training_n"] == len(training)
                assert artifact["training_max_date"] == max(r["date"] for r in training)
                assert artifact["features"] == list(protocol["arms"][arm])
                x = [1.]
                for key, center, scale in zip(artifact["features"], artifact["centers"], artifact["scales"]):
                    observed = [r["features"][key] for r in training if r["features"].get(key) is not None]
                    assert abs(center-(sum(observed)/len(observed) if observed else 0.)) < 1e-12
                    value = row["features"].get(key)
                    x.extend((max(-4., min(4., (value-center)/scale)) if value is not None else 0., float(value is None)))
                logit = row["features"]["market_draw_logit"]+sum(a*b for a,b in zip(x, artifact["beta"]))
                q = 1/(1+math.exp(-max(-30., min(30., logit))))
                assert abs(p[1]-q) < 1e-12
                assert abs(p[0]/p[2]-row["final"][0]/row["final"][2]) < 1e-10
                assert row[arm+"_pick"] == max(range(3), key=p.__getitem__)
                checks["independent_probability_reconstruction"] += 1
        primary = [r for r in rows if r["training_eligible"] and r["fitted"]]
        groups = {"overall": primary, **{l: [r for r in primary if r["league"] == l]
                                         for l in metrics[window]["by_league"]}}
        summaries[window] = {}
        for group, cohort in groups.items():
            recorded = metrics[window]["primary_oof"] if group == "overall" else metrics[window]["by_league"][group]["oof"]
            summary = {}
            for arm in ("final", *arms):
                recounted = recount(cohort, arm)
                for key, value in recounted.items():
                    expected = recorded[arm][key]
                    assert (abs(value-expected)<1e-12 if isinstance(value, float) else value == expected)
                    checks["independent_metric_recount"] += 1
                if arm == "final":
                    continue
                base = recorded["final"]
                point_pass = bool(recounted["n"] and recounted["draw_recall"] > base["draw_recall"]
                    and recounted["draw_precision"] is not None
                    and recounted["draw_precision"] >= (base["draw_precision"] or 0)
                    and recounted["hits"] >= base["hits"] and recounted["nll"] <= base["nll"]
                    and recounted["brier"] <= base["brier"])
                summary[arm] = {"point_estimate_all_goals_pass": point_pass,
                    "against_final": {f: paired_interval(cohort, arm, "final", f) for f in ("hits", "nll", "brier")},
                    "against_offset_only": {f: paired_interval(cohort, arm, "offset_only", f) for f in ("hits", "nll", "brier")},
                    "high_score_draw_hits": sum(r["y"]==1 and r["total_goals"]>=4 and pick(r,arm)==1 for r in cohort),
                    "high_score_actual_draws": sum(r["y"]==1 and r["total_goals"]>=4 for r in cohort)}
            summaries[window][group] = summary
    result = {"passed": True, "checks": dict(checks), "paired_comparisons": summaries,
              "lineup_and_execution_evidence": lineup_evidence,
              "verifier_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              "certified_production_gain": False, "production_promotion": False}
    (args.output/"independent_audit.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    lines = ["", "## 独立复核与验收", "",
             f"逐场重新计算概率、训练来源、方向与计分通过；检查计数：{dict(checks)}。",
             "NLL、Brier和总命中的同场差值按比赛日成块估计区间，"
             "采用50项比较修正；区间是复用历史样本的探索性正态近似。",
             "", "| 窗口 | 方案 | 同时满足五项点估计目标 | 高比分平局命中/实际 |",
             "|---|---|---|---:|"]
    for window, data in summaries.items():
        for arm, m in data["overall"].items():
            lines.append(f"| {window} | {arm} | {'是' if m['point_estimate_all_goals_pass'] else '否'} | "
                         f"{m['high_score_draw_hits']}/{m['high_score_actual_draws']} |")
    lines += ["", "五项目标为平局召回提高、精确率不降、总命中不降、NLL与Brier不恶化。"
              "通过点估计也不等于通过多重比较修正或独立实战认证。"
              "新增特征的信息价值还须超过offset_only校准对照。",
              "", "[独立复核、逐联赛区间和验收结果](independent_audit.json)。"]
    with open(args.output/"report.md", "a") as stream:
        stream.write("\n".join(lines))
    print(json.dumps({"passed": True, "checks": checks,
                      "overall": {w: {a: d["point_estimate_all_goals_pass"] for a,d in x["overall"].items()}
                                  for w,x in summaries.items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
