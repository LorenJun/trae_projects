"""第122轮冻结产物的标量/增广最小二乘复读与完整匹配对照。"""
import hashlib
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def independent_team(vs):
    n, k = len(vs), min(3, len(vs))
    level = [sum(v[j] for v in vs)/(n+3) for j in range(6)]
    change = [(sum(v[j] for v in vs[-k:])-k*sum(v[j] for v in vs[:-k])/(n-k+3))/
              (k+3) for j in range(6)]
    innovation = [vs[-1][j]-sum(v[j] for v in vs[:-1])/(n+2) for j in range(6)]
    matrix = [[v[j+2]-level[j+2] for j in range(4)] for v in vs]
    matrix.append([-math.sqrt(3)*level[j+2] for j in range(4)])
    matrix += [[math.sqrt(6)*float(k == j) for j in range(4)] for k in range(4)]
    response = [[v[j]-level[j] for j in range(2)] for v in vs]
    response.append([-math.sqrt(3)*level[j] for j in range(2)])
    response += [[0., 0.]]*4
    beta = np.linalg.lstsq(matrix, response, rcond=None)[0]
    conditioned = [level[j]+sum(change[k+2]*beta[k, j] for k in range(4)) for j in range(2)]
    unexplained = [change[j]-sum(change[k+2]*beta[k, j] for k in range(4)) for j in range(2)]
    sd = [math.sqrt((sum((v[j]-level[j]-sum(
        (v[k+2]-level[k+2])*beta[k, j] for k in range(4)))**2 for v in vs)+.75)/(n+3))
          for j in range(2)]
    return level+change+innovation+beta.ravel().tolist()+conditioned+unexplained+sd


def execute(workspace):
    output = workspace/"change_direction_round122_conversion_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    directory = workspace/"change_direction_round122_2026-10-31"
    assert load(workspace/"change_direction_round122_pipeline_2026-11-01.json")["status"] == "PASS"
    v = load(workspace/"change_direction_round122_verification_2026-10-31.json")
    preflight = load(workspace/"change_direction_round122_preflight_2026-10-31.json")
    assert v["status"] == "PASS" and preflight["status"] == "PASS_PREFLIGHT"
    assert v["complete_refits"] == 264 and v["independent_conversion_qr_fits"] == 7372
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "causal_history", "predictions", "summary",
                                            "folds", "policy", "source_hashes")]
    paths += [workspace/f"change_direction_round122_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths.append(Path(__file__).resolve())
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    features, audit, rows = (load(directory/(n+".json")) for n in ("features", "causal_history", "predictions"))
    raw = load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")
    ri = {q["id"]: q for q in raw}
    residuals = {(o["id"], o["side"]): o["residual"] for o in audit["observations"]}
    coordinates, control_coordinates, qr_fits, max_error = 0, 0, 0, 0.
    for q in features:
        parts = []
        for team, tail in zip((q["home_id"], q["away_id"]), q["cp_dependency_ids"]):
            vs = [residuals[ident, int(ri[ident]["away_id"] == team)] for ident in tail]
            parts.append(independent_team(vs))
            qr_fits += 1
        expected = [parts[0][j]-parts[1][j] for j in range(32)]
        expected += [(parts[0][j]+parts[1][j])/2 for j in range(32)]
        control = expected[:18]+expected[32:50]
        error = float(np.max(abs(np.array(expected)-q["cp_features"])))
        assert error < 1e-11
        np.testing.assert_allclose(control, q["conversion_trend_features"], atol=1e-11, rtol=0)
        max_error = max(max_error, error)
        coordinates += 64
        control_coordinates += 36
    assert (coordinates, control_coordinates, qr_fits) == (235904, 132696, 7372)
    print("FROZEN_CONVERSION_SCALAR_QR_PASS", coordinates, control_coordinates, qr_fits, max_error, flush=True)
    comparisons = {}
    pairs = []
    for suffix in ("", "_market25", "_round94_25"):
        pairs += [
            ("pressure_conversion_native"+suffix, "conversion_trend_native"+suffix),
            ("pressure_conversion_native"+suffix, "round121_pressure_territory_native"+suffix),
            ("pressure_conversion_offset"+suffix, "round121_pressure_territory_offset"+suffix)]
    y = np.array([q["label"] for q in rows])
    assert len(rows) == len({q["id"] for q in rows}) == 258
    for current, parent in pairs:
        p = np.array([q["arms"][current] for q in rows])
        old = np.array([q["arms"][parent] for q in rows])
        labels, original = p.argmax(axis=1), old.argmax(axis=1)
        gain = [q["id"] for q, a, b, label in zip(rows, labels, original, y) if a == label and b != label]
        loss = [q["id"] for q, a, b, label in zip(rows, labels, original, y) if a != label and b == label]
        result = {"name": current, "parent": parent, "samples": 258,
                  "hits": int(sum(labels == y)), "parent_hits": int(sum(original == y)),
                  "gain": len(gain), "loss": len(loss), "net": len(gain)-len(loss),
                  "gain_ids": gain, "loss_ids": loss,
                  "nll_delta": float(np.mean(-np.log(p[np.arange(258), y])+np.log(old[np.arange(258), y])))}
        assert result["hits"]-result["parent_hits"] == result["net"]
        comparisons[current+"__vs__"+parent] = result
    assert len(comparisons) == 9
    diagnostic = preflight["opportunity_diagnostic"]
    assert diagnostic["groups"]["all_native"]["matches"] == 365
    assert diagnostic["groups"]["three_market_target"]["matches"] == 258
    assert diagnostic["groups"]["outside_three_market_research_queue"]["matches"] == 107
    assert diagnostic["cold_start"] == len(diagnostic["cold_start_ids"]) == 39
    text = ["# 第122轮压迫推进机会关联的独立比较", "",
            f"冻结产物完整235904项关联特征、132696项无转化对照坐标复读通过；"
            f"7372次增广最小二乘独立重算，最大差异{max_error:.3e}。",
            "全历史3686行标签、比分、普通xG扰动已在预检通过，非点球xG独立过程字段保持真实。"
            "模型、258真实三盘、264重拟合及目标扰动、88未来扰动、概率和整日风险由完整流水线核验。",
            "所有预先规定的匹配比较完整呈现；偏移与native不冒称相同信息量。", "",
            "| 方案 | 对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |",
            "|---|---|---:|---:|---:|---:|---:|"]
    for result in comparisons.values():
        text.append(f"| {result['name']} | {result['parent']} | {result['hits']} | "
                    f"{result['parent_hits']} | {result['gain']}/{result['loss']} | "
                    f"{result['net']:+d} | {result['nll_delta']:+.6f} |")
    text += ["", "## 当前季完整机会误差诊断", "",
             "404场原始中365场具备历史窗口，39场冷启动。以下均为赛前历史拟合后的机会创新误差，"
             "不消费胜平负，不替代Top1；107场不在三盘研究队列不表示没有真实盘口。", "",
             "| 样本组 | 场次 | 固定预测 | 进攻机会MSE | 防守机会MSE |",
             "|---|---:|---|---:|---:|"]
    for name, group in diagnostic["groups"].items():
        for method, mse in group["mse"].items():
            text.append(f"| {name} | {group['matches']} | {method} | {mse[0]:.6f} | {mse[1]:.6f} |")
    text += ["", "同场历史关联不是压迫的因果效果；近期过程变化存在噪声，不能据单轮误差挑参数。"
             "本队列已被多轮查看，差异仅为历史探索；65%以上至少168命中，未激活生产。", "",
             "证据：同名JSON保存完整比较ID、预检机会误差、冻结来源散列及本文散列。", ""]
    report.write_text("\n".join(text))
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_scalar_coordinates": coordinates, "control_coordinates": control_coordinates,
              "independent_qr_fits": qr_fits, "max_scalar_qr_error": max_error,
              "all_history_label_score_xg_pollution_rows": 3686, "comparisons": comparisons,
              "opportunity_diagnostic": diagnostic, "source_hashes": hashes,
              "report_sha256": digest(report), "production_activation": False}
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("CONVERSION_COMPARISON_PASS", {n: (r["hits"], r["net"]) for n, r in comparisons.items()}, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
