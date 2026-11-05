"""第124轮独立重建投影、标量二次基及九项线性匹配对照。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_team_changepoint import fit
from scripts.diagnose_change_shared_latent_comparison import scale
from scripts.research_change_group_information import prepare_inputs


def polynomial(rows, rank):
    # Scalar reconstruction deliberately does not call the candidate basis.
    return np.array([[float(row[k]) for k in range(rank)]+[
        float(row[i])*float(row[j])*(1. if i == j else math.sqrt(2.))
        for i in range(rank) for j in range(i, rank)] for row in rows])


def execute(workspace):
    directory = workspace/"change_direction_round124_2026-10-31"
    output = workspace/"change_direction_round124_quadratic_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round124_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round124_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round124_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/diagnose_change_shared_latent_comparison.py"]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    features = {q["id"]: q for q in load(directory/"features.json")}
    rows = load(directory/"predictions.json")
    ri = {q["id"]: q for q in rows}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
                              workspace/"change_direction_round39_2026-10-31",
                              workspace/"change_direction_round22_2026-10-31")
    market = {q["id"]: q["market_probability"] for q in priced}
    controls = {q["id"]: q for q in load(workspace/"change_direction_round123_2026-10-31/predictions.json")}
    parent_folds = {(f["date"], f["league"]): f for f in load(
        workspace/"change_direction_round123_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and set(controls) == set(ri)
    targets_seen, fits, scalar_targets, coordinates = [], 0, 0, 0
    max_projection_error = max_probability_error = max_latent_scale_error = 0.
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        targets_seen += fold["target_ids"]
        parent_fold = parent_folds[fold["date"], fold["league"]]
        assert fold["target_ids"] == parent_fold["target_ids"]
        for name, spec in policy["specs"].items():
            record = fold["projections"][name]
            parent_name = policy["projection_parents"][name]
            parent_record = parent_fold["projections"][parent_name]
            for key in parent_record:
                assert record[key] == parent_record[key], (name, key)
            ids = fold["priced_training_ids"] if spec[1] else fold["native_training_ids"]
            assert ids == record["training_ids"]
            training = [features[k] for k in ids]
            assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
            assert record["training_max_date"] == max(q["date"] for q in training)
            wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
            wn /= wn.sum()
            z, xm, xs = scale([q["conversion_trend_features"] for q in training], wn)
            y, ym, ys = scale([[float(k == q["label"]) for k in range(3)] for q in training], wn)
            for actual, key in ((xm, "input_mean"), (xs, "input_scale"),
                                (ym, "outcome_mean"), (ys, "outcome_scale")):
                np.testing.assert_allclose(actual, record[key], atol=1e-12, rtol=0)
            if "outcome" not in name:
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
            for k in range(rank):
                if p[:, k]@gram@saved[:, k] < 0:
                    p[:, k] *= -1
            err = float(np.max(abs(p-saved)))
            assert err < 2e-8, (name, fold["date"], err)
            max_projection_error = max(max_projection_error, err)
            latent = z@p
            xt = (np.array([q["conversion_trend_features"] for q in targets])-xm)/xs@p
            t, lm, ls = scale(latent, wn)
            tt = (xt-lm)/ls
            np.testing.assert_allclose(lm, record["latent_mean"], atol=1e-10, rtol=0)
            np.testing.assert_allclose(ls, record["latent_scale"], atol=1e-10, rtol=0)
            max_latent_scale_error = max(max_latent_scale_error,
                float(np.max(abs(lm-record["latent_mean"]))),
                float(np.max(abs(ls-record["latent_scale"]))))
            b, bt = polynomial(t, rank), polynomial(tt, rank)
            assert b.shape[1] == bt.shape[1] == record["quadratic_dimension"] == rank*(rank+3)//2
            assert record["quadratic_pairs"] == [[i, j] for i in range(rank) for j in range(i, rank)]
            _, bm, bs = scale(b, wn)
            np.testing.assert_allclose(bm, record["polynomial_mean"], atol=1e-9, rtol=0)
            np.testing.assert_allclose(bs, record["polynomial_scale"], atol=1e-9, rtol=0)
            coordinates += b.size+bt.size
            tr = [{**q, "cp_features": v.tolist(), **({"market_probability": market[q["id"]]} if spec[1] else {})}
                  for q, v in zip(training, b)]
            te = [{**q, "cp_features": v.tolist(), **({"market_probability": market[q["id"]]} if spec[1] else {})}
                  for q, v in zip(targets, bt)]
            ps, _ = fit(tr, te, spec)
            expected = [ri[q["id"]]["arms"][name] for q in targets]
            pe = float(np.max(abs(np.array(ps)-expected)))
            assert pe < 2e-7, (name, fold["date"], pe)
            max_probability_error = max(max_probability_error, pe)
            fits += 1
        print("INDEPENDENT_QUADRATIC", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(targets_seen) == len(set(targets_seen)) == 258
    assert coordinates == receipt["independent_polynomial_coordinates"]
    comparisons = {}
    for name, parent in policy["projection_parents"].items():
        for suffix in ("", "_market25", "_round94_25"):
            current, baseline = name+suffix, "round123_"+parent+suffix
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
            comparisons[current] = {
                "name": current, "parent": baseline, "samples": 258, "hits": nh, "parent_hits": oh,
                "gain": len(gain), "loss": len(loss), "net": len(gain)-len(loss),
                "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
            assert nh-oh == len(gain)-len(loss)
    for q in rows:
        for name, probability in controls[q["id"]]["arms"].items():
            if name.startswith("latent_"):
                assert q["arms"]["round123_"+name] == probability
    text = ["# 第124轮二次共享趋势的独立比较", "",
            f"264折独立Cholesky投影重建通过，投影最大差异{max_projection_error:.3e}，"
            f"潜在缩放最大差异{max_latent_scale_error:.3e}，重拟合概率最大差异{max_probability_error:.3e}。"
            f"逐标量复算{coordinates}个二次坐标及{scalar_targets}个历史辅助目标，"
            "并逐字段核实与第123轮冻结投影相同。", "",
            "| 方案 | 线性对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 |",
            "|---|---|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
                    f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} |")
    text += ["", "完整258场与九项固定线性对照保持不变。主流水线另证258真实三盘、"
             "264目标结果及辅助字段删除/扰动不变、88同日未来全通道扰动不变、概率及整日风险。"
             "该队列已多轮查看，不冒称独立留出；超过65%需168命中，不作事后联赛赢家拼接。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_projection_classifier_refits": fits, "auxiliary_scalar_targets": scalar_targets,
              "independent_polynomial_coordinates": coordinates,
              "max_projection_error": max_projection_error, "max_probability_error": max_probability_error,
              "max_latent_scale_error": max_latent_scale_error,
              "comparisons": comparisons, "source_hashes": hashes, "report_sha256": digest(report),
              "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("QUADRATIC_COMPARISON_PASS", {n: (r["hits"], r["net"]) for n, r in comparisons.items()}, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
