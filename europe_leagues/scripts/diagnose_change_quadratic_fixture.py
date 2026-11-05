"""第120轮存档二次基的独立外积、交换对称与完整父轮比较。"""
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
    pipeline = workspace/"change_direction_round120_pipeline_2026-11-01.json"
    assert load(pipeline)["status"] == "PASS"
    target = workspace/"change_direction_round120_2026-10-31"
    paths = {str(Path(__file__).resolve()), str(pipeline),
             str(ROOT/"scripts/diagnose_change_expanded_results.py")}
    for name in ("features", "predictions", "policy", "source_hashes"):
        paths.add(str(target/(name+".json")))
    for path, digest in load(target/"source_hashes.json").items():
        assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest, path
        paths.add(path)
    parent = workspace/"change_direction_round119_2026-10-31/features.json"
    paths.add(str(parent))
    parents, final = load(parent), load(target/"features.json")
    assert len(parents) == len(final) == 3686
    upper = np.triu_indices(4)
    parity = np.array([-1., -1., 1., 1.])
    product_parity = np.outer(parity, parity)[upper]
    maximum_error = 0.
    for r, p in zip(final, parents):
        assert all(r[k] == p[k] for k in p if k != "cp_features")
        original = np.asarray(p["cp_features"])
        expanded = np.asarray(r["cp_features"])
        assert original.shape == (4,) and expanded.shape == (14,)
        outer_products = np.outer(original, original)[upper]
        np.testing.assert_array_equal(expanded[:4], original)
        error = float(np.max(np.abs(expanded[4:]-outer_products)))
        assert error == 0.
        maximum_error = max(maximum_error, error)
        np.testing.assert_array_equal(np.outer(original*parity, original*parity)[upper],
                                      expanded[4:]*product_parity)
    rows = load(target/"predictions.json")
    assert len(rows) == len({r["id"] for r in rows}) == 258
    controls = {}
    for number in (116, 118, 119):
        path = workspace/f"change_direction_round{number}_2026-10-31/predictions.json"
        paths.add(str(path))
        controls[number] = {r["id"]: r for r in load(path)}
        assert set(controls[number]) == {r["id"] for r in rows}
        for r in rows:
            q = controls[number][r["id"]]
            assert all(r[k] == q[k] for k in ("id", "date", "league", "label", "goals", "home", "away"))
    hashes = {p: hashlib.sha256(Path(p).read_bytes()).hexdigest() for p in paths}
    comparison = {}
    lines = ["# 第120轮二次基独立复读", "",
        "全部3686行以独立4×4外积的上三角复算10项二次坐标；原4项及全部非过程字段原样继承119。"
        "主客交换按单项式奇偶性变号。固定非线性映射不新增数据或信息。", "",
        "| 本轮固定规格 | 命中/258 | 较116新增/丢失 | 较118新增/丢失 | 较119新增/丢失 |",
        "|---|---:|---:|---:|---:|"]
    for specification in load(target/"policy.json")["specs"]:
        for suffix in ("", "_market25", "_round94_25"):
            arm = specification+suffix
            comparison[arm] = {}
            counts = []
            for number, prefix in ((116, "split_mean"), (118, "reference_mean"), (119, "paired_fixture")):
                parent_arm = arm.replace("quadratic_fixture", prefix, 1)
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
            lines.append(f"| {arm} | {result['hits']} | {' | '.join(counts)} |")
    lines += ["", "全部9个新固定规格均对照父轮同规格，不按目标表现选联赛或删样。"
        "31个北京日、10000次整日重采样描述差值区间见JSON；未经历史选择偏差校正，"
        "不是未来成功概率。本诊断不训练、不自动激活、不证明65%已达标。", ""]
    for p, digest in hashes.items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest() == digest, p
    text = "\n".join(lines)
    report.write_text(text)
    assert report.read_text() == text
    save(receipt, {"status": "PASS_QUADRATIC_FIXTURE_DIAGNOSTIC_ONLY",
        "full_target_denominator": 258, "independent_outer_product_coordinates": 10*len(final),
        "independent_original_coordinates": 4*len(final),
        "independent_product_side_swap_checks": 10*len(final), "frozen_nonprocess_rows": len(final),
        "product_swap_parity": product_parity.tolist(), "quadratic_adds_information": False,
        "maximum_absolute_product_error": maximum_error, "matched_parent_groups": 27,
        "matched_round119_groups": 9, "comparisons": comparison, "source_hashes": hashes,
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "production_activation": False, "goal_achieved": False})
    print(text, flush=True)
    print("PASS_QUADRATIC_FIXTURE_DIAGNOSTIC_ONLY", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--receipt", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.receipt.resolve(), args.report.resolve())
