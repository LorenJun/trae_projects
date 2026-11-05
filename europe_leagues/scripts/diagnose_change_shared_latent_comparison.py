"""第123轮冻结投影的独立Cholesky重建、标量目标及完整匹配对照。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_team_changepoint import fit


def scale(values, wn):
    matrix = np.array(values)
    mean = np.array([sum(float(w)*float(v[j]) for w, v in zip(wn, matrix))
                     for j in range(matrix.shape[1])])
    variance = np.array([sum(float(w)*(float(v[j])-mean[j])**2 for w, v in zip(wn, matrix))
                         for j in range(matrix.shape[1])])
    sd = np.array([1. if v <= 1e-12 else math.sqrt(v) for v in variance])
    return (matrix-mean)/sd, mean, sd


def execute(workspace):
    directory = workspace/"change_direction_round123_2026-10-31"
    output = workspace/"change_direction_round123_latent_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round123_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round123_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round123_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve()]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    features = {q["id"]: q for q in load(directory/"features.json")}
    rows = load(directory/"predictions.json")
    ri = {q["id"]: q for q in rows}
    # 盘口训练行由已冻结prepare_inputs统一产物取得，不混用仅有基础特征的行。
    from scripts.research_change_group_information import prepare_inputs
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
                              workspace/"change_direction_round39_2026-10-31",
                              workspace/"change_direction_round22_2026-10-31")
    market = {q["id"]: q["market_probability"] for q in priced}
    controls = {q["id"]: q for q in load(workspace/"change_direction_round122_2026-10-31/predictions.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and set(controls) == set(ri)
    targets_seen, fits, scalar_targets, max_projection_error, max_probability_error = [], 0, 0, 0., 0.
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        targets_seen += fold["target_ids"]
        for name, spec in policy["specs"].items():
            record = fold["projections"][name]
            ids = fold["priced_training_ids"] if spec[1] else fold["native_training_ids"]
            assert ids == record["training_ids"]
            training = [features[k] for k in ids]
            assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
            assert record["training_max_date"] == max(q["date"] for q in training)
            wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
            wn /= wn.sum()
            z, xm, xs = scale([q["conversion_trend_features"] for q in training], wn)
            y, ym, ys = scale([[float(k == q["label"]) for k in range(3)] for q in training], wn)
            np.testing.assert_allclose(xm, record["input_mean"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(xs, record["input_scale"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(ym, record["outcome_mean"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(ys, record["outcome_scale"], atol=1e-12, rtol=0)
            if name != "latent_outcome_native":
                assert ids == record["auxiliary_training_ids"]
                assert record["auxiliary_training_max_date"] < fold["date"]
                aux = []
                for q in training:
                    original = raw[q["id"]]
                    assert all(original[k] == q[k] for k in ("id", "date", "league", "home_id", "away_id"))
                    v = original["process_statistics"][0]
                    aux.append([math.log1p(v[0]), -math.log1p(v[1]), -float(v[2]),
                                float(v[3]), math.log1p(v[4]), -math.log1p(v[5])])
                a, am, ast = scale(aux, wn)
                np.testing.assert_allclose(am, record["auxiliary_mean"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(ast, record["auxiliary_scale"], atol=1e-12, rtol=0)
                y = np.c_[y, .5*a]
                scalar_targets += 6*len(training)
            else:
                assert record["auxiliary_training_ids"] == [] and record["auxiliary_mean"] is None
            gram = sum(float(w)*np.outer(v, v) for w, v in zip(wn, z))+.3*np.eye(36)
            cross = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
            lower = np.linalg.cholesky(gram)
            white = np.linalg.solve(lower, cross)
            eigen, vectors = np.linalg.eigh(white@white.T)
            rank = record["rank"]
            p = np.linalg.solve(lower.T, vectors[:, np.argsort(eigen)[::-1][:rank]])
            saved = np.array(record["projection"])
            # 只作符号对齐，不用冻结矩阵替代独立投影。
            for k in range(rank):
                if p[:, k]@gram@saved[:, k] < 0:
                    p[:, k] *= -1
            err = float(np.max(abs(p-saved)))
            assert err < 2e-8, (name, fold["date"], err)
            max_projection_error = max(max_projection_error, err)
            latent, xt = z@p, (np.array([q["conversion_trend_features"] for q in targets])-xm)/xs@p
            tr = [{**q, "cp_features": v.tolist(), **({"market_probability": market[q["id"]]} if spec[1] else {})}
                  for q, v in zip(training, latent)]
            tt = [{**q, "cp_features": v.tolist(), **({"market_probability": market[q["id"]]} if spec[1] else {})}
                  for q, v in zip(targets, xt)]
            ps, _ = fit(tr, tt, spec)
            expected = [ri[q["id"]]["arms"][name] for q in targets]
            pe = float(np.max(abs(np.array(ps)-expected)))
            assert pe < 2e-7, (name, fold["date"], pe)
            max_probability_error = max(max_probability_error, pe)
            fits += 1
        print("INDEPENDENT_LATENT", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(targets_seen) == len(set(targets_seen)) == 258
    comparisons = {}
    for suffix in ("", "_market25", "_round94_25"):
        for name, parent in (("latent_outcome_native", "round122_conversion_trend_native"),
                             ("latent_joint_native", "latent_outcome_native"),
                             ("latent_joint_native", "round122_conversion_trend_native"),
                             ("latent_joint_offset", "round122_pressure_conversion_offset")):
            current, baseline = name+suffix, parent+suffix
            gain, loss = [], []
            nh = oh = 0
            nll = 0.
            for q in rows:
                a, b = q["arms"][current], q["arms"][baseline]
                at, bt = max(range(3), key=lambda k: a[k]), max(range(3), key=lambda k: b[k])
                label = q["label"]
                nh += int(at == label)
                oh += int(bt == label)
                if at == label and bt != label:
                    gain.append(q["id"])
                if at != label and bt == label:
                    loss.append(q["id"])
                nll += -math.log(a[label])+math.log(b[label])
            comparisons[current+"__vs__"+baseline] = {
                "name": current, "parent": baseline, "samples": 258, "hits": nh, "parent_hits": oh,
                "gain": len(gain), "loss": len(loss), "net": len(gain)-len(loss),
                "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
            assert nh-oh == len(gain)-len(loss)
    for q in rows:
        for name, probability in controls[q["id"]]["arms"].items():
            if name.startswith(("conversion_trend", "pressure_conversion")):
                assert q["arms"]["round122_"+name] == probability
    text = ["# 第123轮共享结构的独立比较", "",
            f"264折独立逐行矩阵累加、Cholesky白化和对称特征分解重建通过；"
            f"投影最大差异{max_projection_error:.3e}，重拟合概率最大差异{max_probability_error:.3e}。"
            f"核验{scalar_targets}个辅助目标标量，其比赛ID、主客顺序、联赛和日期严格早于目标日。",
            "全部258场保持不变，继承第122轮9项固定对照，禁止事后联赛赢家拼接。", "",
            "| 方案 | 对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |",
            "|---|---|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
                    f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} |")
    text += ["", "完整流水线另证258真实三盘、264目标结果和辅助目标删除/扰动不变、88同日未来扰动不变、"
             "概率指标及整日bootstrap风险。当前队列已多轮查看，不冒称独立留出；超过65%需168命中。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_projection_classifier_refits": fits, "auxiliary_scalar_targets": scalar_targets,
              "max_projection_error": max_projection_error, "max_probability_error": max_probability_error,
              "comparisons": comparisons, "source_hashes": hashes, "report_sha256": digest(report),
              "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("LATENT_COMPARISON_PASS", {n: (r["hits"], r["net"]) for n, r in comparisons.items()}, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
