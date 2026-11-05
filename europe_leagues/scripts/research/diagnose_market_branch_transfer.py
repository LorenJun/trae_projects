"""已核验154–156轮分支选轮收益的跨阶段迁移诊断；不拟合、不选新赢家。"""
import argparse
from collections import Counter
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.research_state_exposure import WORK, hashes_readback


def head_probability(p, head):
    assert len(p) == 3 and all(math.isfinite(x) and 0 < x < 1 for x in p)
    assert abs(math.fsum(p)-1) < 1e-10
    return p[1] if head == 0 else p[0]/math.fsum((p[0], p[2]))


def offset_probability(p, offset):
    if offset == 0:
        return list(p)
    d = 1/(1+math.exp(-(math.log(p[1])-math.log1p(-p[1])+offset)))
    conditional = p[0]/math.fsum((p[0], p[2]))
    return [(1-d)*conditional, d, (1-d)*(1-conditional)]


def branch_observations(rows, probabilities, head, historical):
    assert len(rows) == len(probabilities)
    records = []
    for row, p in zip(rows, probabilities):
        if head == 1 and row["label"] == 1:
            continue
        assert row["label"] in (0, 1, 2)
        assert row["season"] in ("2025", "2026")
        a = head_probability(row["arms"]["market"], head)
        b = head_probability(p, head)
        y = row["label"] == (1 if head == 0 else 0)
        loss = lambda x: -math.log(x) if y else -math.log1p(-x)
        records.append({
            "id": row["id"], "date": row["date"], "season": row["season"],
            "weight": (.25 if row["season"] == "2025" else 1.) if historical else 1.,
            "market_loss": loss(a), "candidate_loss": loss(b),
            "delta": loss(b)-loss(a)})
    return records


def aggregate(records):
    total = math.fsum(r["weight"] for r in records)
    if not records:
        return {"exposures": 0, "unique_rows": 0, "weight": 0.,
                "market_nll": None, "candidate_nll": None, "delta": None}
    return {
        "exposures": len(records), "unique_rows": len({r["id"] for r in records}),
        "weight": total,
        **{key: math.fsum(r["weight"]*r[field] for r in records)/total
           for key, field in (("market_nll", "market_loss"),
                              ("candidate_nll", "candidate_loss"), ("delta", "delta"))}}


def compose(row, checkpoints, meta):
    if all(s == 0 or a == 0 for s, a in zip(meta["selected_steps"], meta["selected_lambda"])):
        return list(row["arms"]["market"])
    values = []
    for head in (0, 1):
        s, a = meta["selected_steps"][head], meta["selected_lambda"][head]
        base = head_probability(row["arms"]["market"], head)
        values.append(base if s == 0 or a == 0 else
                      (1-a)*base+a*head_probability(checkpoints[s], head))
    d, h = values
    return [(1-d)*h, d, (1-d)*(1-h)]


def execute(round_number):
    assert round_number in (154, 155, 156)
    stem = f"change_direction_round{round_number}_branch_transfer_2026-11-01"
    output, report = WORK/(stem+".json"), WORK/(stem+".md")
    assert not output.exists() and not report.exists()
    parent_path = WORK/f"change_direction_round{round_number}_report_readback_2026-11-01.json"
    parent = load(parent_path)
    assert parent["status"] == "PASS_REPORT_AND_FINAL_SOURCE_READBACK"
    assert parent["full_target_denominator"] == 258
    folder = WORK/f"change_direction_round{round_number}_2026-11-01"
    paths = [folder/(name+".json") for name in ("features", "predictions", "folds", "oof_cache")]
    hashes = dict(parent["source_hashes"])
    for path in [parent_path, Path(__file__).resolve(), *paths]:
        value = digest(path)
        assert str(path) not in hashes or hashes[str(path)] == value
        hashes[str(path)] = value
    hashes_readback(hashes)
    features, targets, folds, cache = map(load, paths)
    fi, ti = {r["id"]: r for r in features}, {r["id"]: r for r in targets}
    assert len(fi) == len(features) == 1433 and len(ti) == len(targets) == 258
    assert len(folds) == 88
    names = list(folds[0]["schemes"])
    assert len(names) == 4
    index = {}
    for entry in cache:
        r = entry["record"]
        key = (r["league"], r["season"], r["date"], r["spec"]["design"], r["spec"]["depth"])
        assert key not in index
        index[key] = r
    data = {name: {str(h): {s: [] for s in ("selection", "calibration", "target_pre", "target_post")}
                   for h in (0, 1)} for name in names}
    diagnostics, coverage = [], []
    reconstruction_checks = factorization_checks = selected_loss_checks = 0
    for fold in folds:
        coverage.extend(fold["target_ids"])
        daily = [{**fi[key], "arms": ti[key]["arms"]} for key in fold["target_ids"]]
        for name, meta in fold["schemes"].items():
            assert meta["training_ids"] == fold["training_ids"]
            assert all(fi[key]["date"] < fold["date"] for key in meta["training_ids"])
            by_id = {}
            spec_name = name.rsplit("_", 2)
            design, depth = spec_name[-2], int(spec_name[-1].removeprefix("depth"))
            for receipt in meta["oof_days"]:
                seasons = {fi[key]["season"] for key in receipt["target_ids"]}
                assert len(seasons) == 1
                season = next(iter(seasons))
                assert receipt.get("season", season) == season
                record = index[fold["league"], season, receipt["date"], design, depth]
                assert receipt["date"] < fold["date"]
                assert record["training_ids"] == receipt["training_ids"]
                assert all(fi[key]["date"] < receipt["date"] for key in record["training_ids"])
                for j, key in enumerate(record["target_ids"]):
                    assert key not in by_id
                    by_id[key] = {p["steps"]: p["probabilities"][j] for p in record["checkpoints"]}
            selected = [fi[key] for key in meta["selection_ids"]]
            calibration = [fi[key] for key in meta["calibration_ids"]]
            assert not {r["date"] for r in selected} & {r["date"] for r in calibration}
            assert all(r["date"] < fold["date"] for r in selected+calibration)
            selection_ps = [compose(r, by_id[r["id"]], meta) for r in selected] if meta["learned"] else []
            calibration_ps = [compose(r, by_id[r["id"]], meta) for r in calibration] if meta["learned"] else []
            post = [r["arms"][name] for r in daily]
            pre = [offset_probability(p, -meta["selected_offset"]) for p in post]
            for p, q in zip(pre, post):
                assert max(abs(a-b) for a, b in zip(offset_probability(p, meta["selected_offset"]), q)) < 1e-10
                reconstruction_checks += 1
            stage_rows = {"selection": selected if meta["learned"] else [],
                          "calibration": calibration if meta["learned"] else [],
                          "target_pre": daily, "target_post": daily}
            stage_ps = {"selection": selection_ps, "calibration": calibration_ps,
                        "target_pre": pre, "target_post": post}
            local = {}
            for head in (0, 1):
                local[str(head)] = {}
                for stage in stage_rows:
                    observations = branch_observations(stage_rows[stage], stage_ps[stage], head,
                                                       stage in ("selection", "calibration"))
                    data[name][str(head)][stage].extend(observations)
                    local[str(head)][stage] = aggregate(observations)
                if meta["learned"]:
                    choice = next(p for p in meta["selection_checkpoints"][head]
                                  if p["steps"] == meta["selected_steps"][head])
                    assert abs(local[str(head)]["selection"]["candidate_nll"]-
                               choice["shrink"]["binary_nll"]) < 1e-10
                    assert local[str(head)]["selection"]["delta"] <= 1e-10
                    selected_loss_checks += 1
            for stage, rows in stage_rows.items():
                if not rows:
                    continue
                weights = [(.25 if r["season"] == "2025" else 1.)
                           if stage in ("selection", "calibration") else 1. for r in rows]
                loss = math.fsum(-w*math.log(p[r["label"]])
                                 for r, p, w in zip(rows, stage_ps[stage], weights))/math.fsum(weights)
                d, h = local["0"][stage], local["1"][stage]
                expected = d["candidate_nll"]+(h["candidate_nll"]*h["weight"]/d["weight"]
                                                if h["weight"] else 0.)
                assert abs(loss-expected) < 1e-10
                factorization_checks += 1
            diagnostics.append({
                "name": name, "date": fold["date"], "league": fold["league"],
                "target_ids": fold["target_ids"], "learned": meta["learned"],
                "selected_steps": meta["selected_steps"], "selected_lambda": meta["selected_lambda"],
                "selected_offset": meta["selected_offset"], "stages": local})
    assert Counter(coverage) == Counter(ti.keys())
    assert len(diagnostics) == 352 and reconstruction_checks == 1032
    summaries = {}
    for name in names:
        summaries[name] = {}
        for head in ("0", "1"):
            stages = data[name][head]
            values = {stage: aggregate(obs) for stage, obs in stages.items()}
            selected_folds = [q for q in diagnostics if q["name"] == name and q["learned"]]
            negative_transfer = {}
            for stage in ("calibration", "target_pre", "target_post"):
                negative_transfer[stage] = sum(
                    q["stages"][head]["selection"]["delta"] < -1e-10 and
                    q["stages"][head][stage]["delta"] is not None and
                    q["stages"][head][stage]["delta"] > 1e-10 for q in selected_folds)
            # Target losses are unique; historical stages deliberately count repeated exposures.
            assert len(stages["target_pre"]) == len({q["id"] for q in stages["target_pre"]})
            days = sorted({q["date"] for q in stages["target_pre"]})
            daily_delta = {day: aggregate([q for q in stages["target_pre"] if q["date"] == day])["delta"]
                           for day in days}
            summaries[name][head] = {
                "stages": values, "learned_folds": len(selected_folds),
                "selection_gain_later_loss_folds": negative_transfer,
                "target_pre_day_delta": daily_delta,
                "target_pre_harmed_days": sum(v > 1e-10 for v in daily_delta.values()),
                "target_pre_helped_days": sum(v < -1e-10 for v in daily_delta.values())}
    lines = [
        f"# 第{round_number}轮：分支选轮收益跨阶段迁移", "",
        "完整258场、88个联赛/北京日窗口、四个固定规格。仅诊断已核验产物，"
        "不重新拟合、不生成新方向或激活模型。负的ΔNLL表示相对真实盘口改善。",
        "历史选轮/校准指标按旧季0.25、本季1加权，并计重复窗口暴露；"
        "目标阶段逐场唯一且等权。不同阶段分布和分母不同，不能把均值差直接解释为因果效应。",
        "target_pre剥离已选平局偏移，target_post为已核验纯模型概率。"
        "两个阶段均保持258场；条件主客分支只计算非平局，"
        "分支分母不冒称三分类完整评估分母。重复研究的选择偏差仍未校正。", "",
        "| 模型 | 分支 | 选轮ΔNLL | 校准ΔNLL | 目标偏移前ΔNLL | 目标偏移后ΔNLL | 目标监督数 | 选轮改善但目标恶化窗口 |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for name in names:
        for head in ("0", "1"):
            s = summaries[name][head]
            q = s["stages"]
            values = [f"{q[stage]['delta']:.6f}" if q[stage]["delta"] is not None else "-"
                      for stage in ("selection", "calibration", "target_pre", "target_post")]
            lines.append("| "+" | ".join([name, "平局" if head == "0" else "条件主客",
                *values, str(q["target_pre"]["exposures"]),
                f"{s['selection_gain_later_loss_folds']['target_pre']}/{s['learned_folds']}"])+" |")
    lines += ["", f"逐目标偏移往返复算{reconstruction_checks}组；"
              f"选中分支NLL复读{selected_loss_checks}组；"
              f"三分类/分支NLL因式分解{factorization_checks}组。", ""]
    text = "\n".join(lines)
    hashes_readback(hashes)
    report.write_text(text)
    assert report.read_text() == text
    hashes[str(report)] = digest(report)
    save(output, {
        "status": "PASS_BRANCH_TRANSFER_DIAGNOSTIC_ONLY", "round": round_number,
        "full_target_denominator": 258, "folds": 88, "fixed_specs": names,
        "summaries": summaries, "fold_diagnostics": diagnostics,
        "offset_reconstruction_checks": reconstruction_checks,
        "selected_branch_nll_checks": selected_loss_checks,
        "nll_factorization_checks": factorization_checks,
        "historical_counts_are_repeated_exposures": True,
        "selection_bias_corrected": False, "no_new_model_fit": True,
        "production_activation": False, "source_hashes": hashes})
    assert load(output)["summaries"] == summaries
    print("BRANCH_TRANSFER_DIAGNOSTIC_PASS", round_number, reconstruction_checks,
          selected_loss_checks, factorization_checks, len(hashes), flush=True)
    for name, heads in summaries.items():
        for head, q in heads.items():
            print("BRANCH_TRANSFER", name, head,
                  {s: v["delta"] for s, v in q["stages"].items()}, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--round", type=int, required=True, choices=(154, 155, 156))
    execute(parser.parse_args().round)
