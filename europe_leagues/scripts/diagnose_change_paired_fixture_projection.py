"""第119轮独立线性矩阵、交换对称与逐规格父轮得失复读；仅诊断。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.diagnose_change_expanded_results import evaluate, day_block_bootstrap


def execute(workspace, receipt, report):
    assert not receipt.exists() and not report.exists()
    pipeline = workspace/"change_direction_round119_pipeline_2026-11-01.json"
    assert load(pipeline)["status"] == "PASS"
    target = workspace/"change_direction_round119_2026-10-31"
    paths = {str(Path(__file__).resolve()), str(pipeline),
             str(ROOT/"scripts/diagnose_change_expanded_results.py")}
    for name in ("features", "predictions", "policy", "source_hashes"):
        paths.add(str(target/(name+".json")))
    for path, digest in load(target/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
        paths.add(path)
    parent = workspace/"change_direction_round118_2026-10-31/features.json"
    paths.add(str(parent))
    parents = load(parent)
    final = load(target/"features.json")
    assert len(parents) == len(final) == 3686
    matrix = np.zeros((4, 16))
    for k in range(2):
        matrix[k, 2*k] = matrix[k, 8+2*k] = .5
        matrix[k, 2*k+1] = matrix[k, 9+2*k] = -.5
        for c in (4+2*k, 5+2*k, 12+2*k, 13+2*k):
            matrix[2+k, c] = .5
    intercept = np.array([0., 0., -np.log(2.), -np.log(2.)])
    assert np.linalg.matrix_rank(matrix) == 4
    permutation = np.ones(16)
    permutation[:4] = permutation[8:12] = -1
    expected_sign = np.array([-1., -1., 1., 1.])
    maximum_error = 0.
    for r, p in zip(final, parents):
        assert all(r[k] == p[k] for k in p if k != "cp_features")
        v = np.asarray(p["cp_features"])
        independent = matrix@v+intercept
        error = float(np.max(np.abs(independent-np.asarray(r["cp_features"]))))
        assert error < 1e-12
        maximum_error = max(maximum_error, error)
        np.testing.assert_allclose(matrix@(v*permutation)+intercept,
                                   expected_sign*independent, atol=1e-12, rtol=0)
    rows = load(target/"predictions.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258
    controls = {}
    for number in (116, 118):
        path = workspace/f"change_direction_round{number}_2026-10-31/predictions.json"
        paths.add(str(path))
        controls[number] = {r["id"]: r for r in load(path)}
        assert set(controls[number]) == {r["id"] for r in rows}
        for r in rows:
            q = controls[number][r["id"]]
            assert all(r[k] == q[k] for k in ("id", "date", "league", "label", "goals", "home", "away"))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    comparison = {}
    lines = ["# 第119轮配对投影独立复读", "",
        "全部3686行以独立4×16稀疏矩阵重算，与存档4维坐标误差小于1e-12；"
        "矩阵秩4，主客交换仅反转前两项，后两项不变。全部非过程字段及依赖原样继承118。",
        "这是固定线性约束，不新增信息。以下全部258场逐规格对照，不拼接联赛赢家。", "",
        "| 本轮固定规格 | 命中/258 | 较116新增/丢失 | 较118新增/丢失 |",
        "|---|---:|---:|---:|"]
    for specification in load(target/"policy.json")["specs"]:
        for suffix in ("", "_market25", "_round94_25"):
            arm = specification+suffix
            comparison[arm] = {}
            counts = []
            for number, prefix in ((116, "split_mean"), (118, "reference_mean")):
                parent_arm = arm.replace("paired_fixture", prefix, 1)
                baseline = {key: r["arms"][parent_arm] for key, r in controls[number].items()}
                result = evaluate(rows, arm, baseline)
                bootstrap = day_block_bootstrap(rows, arm, baseline)
                assert result["samples"] == 258
                comparison[arm][str(number)] = {
                    "matched_parent_arm": parent_arm, "samples": 258,
                    "hits": result["hits"], "gain": result["gain_vs_round94"],
                    "loss": result["loss_vs_round94"], "net": result["net_vs_round94"],
                    "paired_exact_p_descriptive": result["paired_exact_p_descriptive"],
                    "accuracy_delta_percentile95_points_descriptive":
                        bootstrap["accuracy_delta_vs_round94_percentile95_points"],
                    "selection_bias_corrected": False}
                counts.append(f"{result['gain_vs_round94']}/{result['loss_vs_round94']}")
            lines.append(f"| {arm} | {result['hits']} | {counts[0]} | {counts[1]} |")
    lines += ["", "31个北京日、10000次整日重采样差值区间见JSON；"
        "所有区间均为未经历史选择偏差校正的描述统计，不是未来成功概率。",
        "本诊断不训练、不择优、不自动激活，不证明65%目标已完成。", ""]
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    text = "\n".join(lines)
    report.write_text(text)
    assert report.read_text() == text
    save(receipt, {"status": "PASS_PAIRED_FIXTURE_PROJECTION_DIAGNOSTIC_ONLY",
        "full_target_denominator": 258, "independent_matrix_coordinate_checks": 4*len(final),
        "independent_side_swap_checks": 4*len(final), "frozen_nonprocess_rows": len(final),
        "projection_matrix": matrix.tolist(), "projection_intercept": intercept.tolist(),
        "projection_rank": 4, "projection_adds_information": False,
        "maximum_absolute_projection_error": maximum_error, "matched_parent_groups": 18,
        "comparisons": comparison, "source_hashes": hashes,
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "production_activation": False, "goal_achieved": False})
    print(text, flush=True)
    print("PASS_PAIRED_FIXTURE_PROJECTION_DIAGNOSTIC_ONLY", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.receipt.resolve(), args.report.resolve())
