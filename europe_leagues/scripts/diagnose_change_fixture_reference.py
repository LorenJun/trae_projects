"""核对冻结残差在目标比赛log1p过程坐标的还原；不是模型验收。"""
import argparse
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_causal_outcome_trend import OutcomeHistory
from scripts.research_change_three_seasons import load, save


def execute(workspace, output):
    assert output.parent.is_dir() and not output.exists()
    report = output.with_name(output.stem+"_results.md")
    assert not report.exists()
    prerequisite = workspace/"change_direction_round117_process_diagnostic_2026-11-01.json"
    evidence = load(prerequisite)
    assert evidence["status"] == "PASS_POSTMATCH_PAIRED_PROCESS_DIAGNOSTIC_ONLY"
    hashes = dict(evidence["source_hashes"])
    paths = [prerequisite, Path(__file__).resolve(),
             workspace/"change_direction_fixture_reference_diagnostic_2026-11-01.md"]
    for path in paths:
        hashes[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    for path, digest in hashes.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    raw = load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")
    indexed = {r["id"]: r for r in raw}
    ids = {r["id"] for r in evidence["rows"]["paired_advantage"]}
    assert len(ids) == 365
    features = {n: {r["id"]: r for r in load(
        workspace/f"change_direction_round{n}_2026-10-31/features.json")} for n in (116, 117)}
    history = OutcomeHistory(raw, True)
    rows = []
    checks = {"independent_observed_reconstructions": 0,
              "independent_frozen_side_means": 0, "independent_scalar_errors": 0}
    for rid in sorted(ids):
        q = indexed[rid]
        (base, attacks, defenses), dependencies = history.state(q)
        assert all(indexed[k]["date"] < q["date"] and indexed[k]["league"] == q["league"]
                   for k in dependencies)
        observations = [history.observation(q, side)[0] for side in (0, 1)]
        references = []
        for side in (0, 1):
            opponent = q[("away_id", "home_id")[side]]
            references.append([
                math.log1p(float(base[process, side])*defenses[process].get(opponent, 1.))
                if direction == 0 else
                math.log1p(float(base[process, 1-side])*attacks[process].get(opponent, 1.))
                for process in (0, 1) for direction in (0, 1)])
        decoded = {}
        for n in (116, 117):
            vector = features[n][rid]["cp_features"]
            assert len(vector) == 8
            decoded[n] = [[vector[4+c]+sign*vector[c]/2 for c in range(4)]
                          for sign in (1, -1)]
            for c in range(4):
                assert abs(decoded[n][0][c]-decoded[n][1][c]-vector[c]) < 1e-12
                assert abs((decoded[n][0][c]+decoded[n][1][c])/2-vector[4+c]) < 1e-12
                checks["independent_frozen_side_means"] += 2
        cells = []
        for process in (0, 1):
            attack, defense = 2*process, 2*process+1
            truth = [math.log1p(float(q["goals"][s]) if process == 0 else
                               float(q["process_statistics"][s][0])) for s in (0, 1)]
            offsets = []
            for side in (0, 1):
                coordinates = ((side, attack), (1-side, defense))
                offset = math.fsum(references[s][c] for s, c in coordinates)/2-math.log(2.)
                offsets.append(offset)
                for s, c in coordinates:
                    reconstructed = float(observations[s][c])+references[s][c]-math.log(2.)
                    assert abs(reconstructed-truth[side]) < 1e-12
                    checks["independent_observed_reconstructions"] += 1
            estimates = {str(n): [
                (decoded[n][s][attack]+decoded[n][1-s][defense])/2+offsets[s]
                for s in (0, 1)] for n in (116, 117)}
            for coordinate in ("difference", "total"):
                sign = -1 if coordinate == "difference" else 1
                observed = truth[0]+sign*truth[1]
                reference = offsets[0]+sign*offsets[1]
                scores = {}
                for n in (116, 117):
                    predicted = estimates[str(n)][0]+sign*estimates[str(n)][1]
                    error = observed-predicted
                    assert abs(error**2-(observed**2-2*observed*predicted+predicted**2)) < 1e-11
                    scores[str(n)] = {"error": error, "absolute_error": abs(error),
                                      "squared_error": error**2}
                    checks["independent_scalar_errors"] += 1
                cells.append({"process": process, "coordinate": coordinate,
                              "observed": observed, "reference": reference, "scores": scores})
        rows.append({**{k: q[k] for k in ("id", "date", "league")},
                     "dependency_ids": dependencies, "cells": cells})
    assert checks == {"independent_observed_reconstructions": 2920,
                      "independent_frozen_side_means": 5840,
                      "independent_scalar_errors": 2920}
    summaries = {}
    for group in ("all", *sorted({r["league"] for r in rows})):
        selected = [r for r in rows if group == "all" or r["league"] == group]
        summaries[group] = {"matches": len(selected), "cells": []}
        for process in (0, 1):
            for coordinate in ("difference", "total"):
                cells = [c for r in selected for c in r["cells"]
                         if c["process"] == process and c["coordinate"] == coordinate]
                scores = {str(n): {metric: math.fsum(c["scores"][str(n)][metric] for c in cells)/len(cells)
                                  for metric in ("squared_error", "absolute_error", "error")}
                          for n in (116, 117)}
                references = [c["reference"] for c in cells]
                summaries[group]["cells"].append({
                    "process": process, "coordinate": coordinate, "scores": scores,
                    "reference_mean": math.fsum(references)/len(cells),
                    "reference_min": min(references), "reference_max": max(references)})
    for path, digest in hashes.items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
    save(output, {"status": "PASS_FIXTURE_REFERENCE_COORDINATE_DIAGNOSTIC_ONLY",
                  "current_raw_matches": 404, "scored_matches": 365,
                  "cold_start_exclusions": evidence["exclusions"], "checks": checks,
                  "history_checks": history.checks, "rows": rows, "summary": summaries,
                  "source_hashes": hashes, "production_activation": False,
                  "goal_achieved": False})
    lines = ["# 本场参考坐标实际核对", "",
             "404原始场、365冻结native、39冷启动；不替代258场三盘Top1。",
             "这里预测log1p过程坐标，不是进球强度或胜平负概率。", "",
             "| 过程坐标 | 116 MSE | 117 MSE | 参考最小值 | 参考最大值 |",
             "|---|---:|---:|---:|---:|---:|"]
    for cell in summaries["all"]["cells"]:
        label = ("进球", "npxG")[cell["process"]]+("主客差" if cell["coordinate"] == "difference" else "总量")
        lines.append(f"| {label} | {cell['scores']['116']['squared_error']:.6f} | "
                     f"{cell['scores']['117']['squared_error']:.6f} | "
                     f"{cell['reference_min']:.6f} | {cell['reference_max']:.6f} |")
    lines += ["", "2920观察还原、5840冻结侧均值恒等式及2920标量误差通过；"
              f"{len(hashes)}项来源散列一致。五联赛分母及完整误差见JSON。",
              "没有新增模型、选择参数或宣称Top1提升。", ""]
    report.write_text("\n".join(lines))
    assert report.read_text() == "\n".join(lines)
    print("FIXTURE_REFERENCE_DIAGNOSTIC_PASS", summaries["all"], checks, flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.output.resolve())
