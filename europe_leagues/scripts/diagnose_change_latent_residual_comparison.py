"""第127轮独立盘口误差监督、Cholesky投影与九项配对比较。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.diagnose_change_shared_latent_comparison import scale
from scripts.diagnose_change_latent_mass_comparison import rebuild_kernel
from scripts.research_change_group_information import prepare_inputs
from scripts.verify_change_probability_metrics import metrics
from scripts.build_change_causal_round_report import render


def execute(workspace):
    directory = workspace/"change_direction_round127_2026-10-31"
    output = workspace/"change_direction_round127_residual_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round127_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round127_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    assert receipt["gradient_coordinates"] == 0 and receipt["scalar_root_solves"] == 774
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round127_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/diagnose_change_shared_latent_comparison.py",
              ROOT/"scripts/diagnose_change_latent_mass_comparison.py",
              ROOT/"scripts/verify_change_probability_metrics.py",
              ROOT/"scripts/build_change_causal_round_report.py"]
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
    market_rows = {q["id"]: q for q in priced}
    market = {k: q["market_probability"] for k, q in market_rows.items()}
    controls = {n: {q["id"]: q for q in load(workspace/f"change_direction_round{n}_2026-10-31/predictions.json")}
                for n in (123, 124, 125, 126)}
    parent_folds = {(f["date"], f["league"]): f for f in load(
        workspace/"change_direction_round126_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and all(set(c) == set(ri) for c in controls.values())
    assert len(rows[0]["arms"]) == 48
    seen, fits, aux_coordinates, supervision_coordinates, distance_coordinates, roots = [], 0, 0, 0, 0, 0
    max_projection_error = max_probability_error = max_latent_scale_error = max_bandwidth_error = 0.
    diagnostics = {n: [] for n in policy["specs"]}
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        seen += fold["target_ids"]
        pf = parent_folds[fold["date"], fold["league"]]
        assert fold["target_ids"] == pf["target_ids"] and fold["priced_training_ids"] == pf["priced_training_ids"]
        for name in policy["specs"]:
            record = fold["projections"][name]
            ids = fold["priced_training_ids"]
            assert ids == record["training_ids"] == record["supervision_ids"]
            training = [features[k] for k in ids]
            assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
            assert record["training_max_date"] == max(q["date"] for q in training)
            wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
            wn /= wn.sum()
            z, xm, xs = scale([q["conversion_trend_features"] for q in training], wn)
            supervision = []
            for q in training:
                r, m = raw[q["id"]], market_rows[q["id"]]
                assert all(r[k] == q[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
                assert all(m[k] == q[k] for k in ("id", "date", "league", "label"))
                supervision.append([float(k == r["label"])-(float(m["market_probability"][k])
                                    if name != "latent_priced_outcome_offset" else 0.) for k in range(3)])
            np.testing.assert_allclose(supervision, record["supervision_values"], atol=1e-15, rtol=0)
            assert record["supervision_kind"] == ("onehot" if name == "latent_priced_outcome_offset"
                                                  else "onehot_minus_market")
            supervision_coordinates += 3*len(training)
            y, ym, ys = scale(supervision, wn)
            for actual, key in ((xm, "input_mean"), (xs, "input_scale"),
                                (ym, "outcome_mean"), (ys, "outcome_scale")):
                np.testing.assert_allclose(actual, record[key], atol=1e-12, rtol=0)
            if name == "latent_residual_joint_offset":
                assert ids == record["auxiliary_training_ids"]
                assert record["auxiliary_training_max_date"] < fold["date"]
                aux = []
                for q in training:
                    v = raw[q["id"]]["process_statistics"][0]
                    aux.append([math.log1p(v[0]), -math.log1p(v[1]), -float(v[2]),
                                float(v[3]), math.log1p(v[4]), -math.log1p(v[5])])
                a, am, ast = scale(aux, wn)
                np.testing.assert_allclose(am, record["auxiliary_mean"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(ast, record["auxiliary_scale"], atol=1e-12, rtol=0)
                y = np.c_[y, .5*a]
                aux_coordinates += 6*len(training)
                parent = pf["projections"]["latent_mass_joint_offset"]
                for k in ("training_ids", "input_mean", "input_scale", "auxiliary_mean", "auxiliary_scale", "rank"):
                    assert record[k] == parent[k]
            else:
                assert record["auxiliary_training_ids"] == [] and record["auxiliary_mean"] is None
            gram = sum(float(w)*np.outer(v, v) for w, v in zip(wn, z))+.3*np.eye(36)
            cross = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
            lower = np.linalg.cholesky(gram)
            white = np.linalg.solve(lower, cross)
            eigen, vectors = np.linalg.eigh(white@white.T)
            rank = record["rank"]
            assert rank == (4 if "joint" in name else 2)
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
                float(np.max(abs(lm-record["latent_mean"]))), float(np.max(abs(ls-record["latent_scale"]))))
            ps, dr, neff, scott, prior, rho = rebuild_kernel(t, tt, wn, [raw[k]["label"] for k in ids],
                [market[k] for k in ids], [market[q["id"]] for q in targets])
            np.testing.assert_allclose([neff, scott],
                [record["effective_training_samples"], record["scott_bandwidth"]], atol=1e-10, rtol=0)
            np.testing.assert_allclose(prior, record["actual_prior"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(rho, record["market_prior"], atol=1e-12, rtol=0)
            for a, b in zip(dr, record["target_kernel_diagnostics"]):
                for k in a:
                    if isinstance(a[k], str):
                        assert b[k] == a[k]
                    else:
                        np.testing.assert_allclose(a[k], b[k], atol=1e-8, rtol=0)
                max_bandwidth_error = max(max_bandwidth_error, abs(a["bandwidth"]-b["bandwidth"]))
            expected = [ri[q["id"]]["arms"][name] for q in targets]
            pe = float(np.max(abs(np.array(ps)-expected)))
            assert pe < 1e-9, (name, fold["date"], pe)
            for q, probability in zip(targets, ps):
                arms = ri[q["id"]]["arms"]
                for suffix, base in (("_market25", market[q["id"]]), ("_round94_25", arms["round94_best"])):
                    np.testing.assert_allclose([.25*a+.75*b for a, b in zip(probability, base)],
                                               arms[name+suffix], atol=1e-9, rtol=0)
            max_probability_error = max(max_probability_error, pe)
            distance_coordinates += len(training)*len(targets)*rank
            roots += len(targets)
            diagnostics[name] += [{**d, "id": q["id"], "date": q["date"], "scott": scott}
                                  for q, d in zip(targets, dr)]
            fits += 1
        print("INDEPENDENT_RESIDUAL", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(seen) == len(set(seen)) == 258
    assert distance_coordinates == receipt["scalar_distance_coordinates"] and roots == 774
    comparisons = {}
    pairs = [
        ("latent_residual_outcome_offset", "latent_priced_outcome_offset", "supervision_only"),
        ("latent_residual_joint_offset", "round126_latent_mass_joint_offset", "supervision_only"),
        ("latent_priced_outcome_offset", "round126_latent_mass_joint_offset", "rank_and_auxiliary")]
    for current, baseline, interpretation in pairs:
        for suffix in ("", "_market25", "_round94_25"):
            a_name, b_name = current+suffix, baseline+suffix
            gain, loss, nh, oh, nll = [], [], 0, 0, 0.
            for q in rows:
                a, b, label = q["arms"][a_name], q["arms"][b_name], q["label"]
                at, bt = max(range(3), key=lambda k: a[k]), max(range(3), key=lambda k: b[k])
                nh += int(at == label)
                oh += int(bt == label)
                if at == label and bt != label:
                    gain.append(q["id"])
                if at != label and bt == label:
                    loss.append(q["id"])
                nll += -math.log(a[label])+math.log(b[label])
            assert nh-oh == len(gain)-len(loss)
            comparisons[a_name+"__vs__"+b_name] = {
                "name": a_name, "parent": b_name, "interpretation": interpretation, "samples": 258,
                "hits": nh, "parent_hits": oh, "gain": len(gain), "loss": len(loss),
                "net": nh-oh, "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
    assert len(comparisons) == 9
    days = sorted({q["date"] for q in rows})
    daily = {d: [q for q in rows if q["date"] == d] for d in days}
    draw = np.random.default_rng(2026110127).integers(0, len(days), (10000, len(days)))
    denominators = np.array([len(daily[d]) for d in days])[draw].sum(axis=1)
    for r in comparisons.values():
        hd, nd = [], []
        for day in days:
            dh, dn = 0, 0.
            for q in daily[day]:
                a, b, y = q["arms"][r["name"]], q["arms"][r["parent"]], q["label"]
                dh += int(max(range(3), key=lambda k: a[k]) == y)-int(max(range(3), key=lambda k: b[k]) == y)
                dn += -math.log(a[y])+math.log(b[y])
            hd.append(dh)
            nd.append(dn)
        r["paired_day_bootstrap"] = {
            "blocks": len(days), "draws": 10000, "seed": 2026110127,
            "accuracy_delta_percentile95_points": np.percentile(
                np.array(hd)[draw].sum(axis=1)/denominators*100, [2.5, 97.5]).tolist(),
            "nll_delta_percentile95": np.percentile(
                np.array(nd)[draw].sum(axis=1)/denominators, [2.5, 97.5]).tolist(),
            "descriptive_only_multiple_search_not_corrected": True}
    summary = load(directory/"summary.json")["overall"]
    for name in rows[0]["arms"]:
        assert metrics(rows, name) == summary[name]
    for q in rows:
        for n, c in controls.items():
            for name, probability in c[q["id"]]["arms"].items():
                if name.startswith("latent_"):
                    assert q["arms"][f"round{n}_"+name] == probability
    rendered = render(workspace, 127)
    assert rendered in (workspace/"change_direction_research_2026-10-31.md").read_text()
    local_risk = {name: {
        "samples": len(ds), "min_kernel_mass": min(d["kernel_mass"] for d in ds),
        "max_root_residual": max((abs(d["root_residual"]) for d in ds
                                 if d["bandwidth_status"] == "root"), default=0.),
        "zero_distance_floor": sum(d["bandwidth_status"] == "zero_distance_floor" for d in ds),
        "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
        "median_local_effective_samples": float(np.median([d["local_effective_samples"] for d in ds])),
        "effective_samples_below_10": sum(d["local_effective_samples"] < 10 for d in ds),
        "prior_fraction_above_half": sum(d["prior_fraction"] > .5 for d in ds),
        "max_bandwidth": max(d["bandwidth"] for d in ds),
        "bandwidth_above_scott": sum(d["bandwidth"] > d["scott"] for d in ds)}
        for name, ds in diagnostics.items()}
    assert all(r["samples"] == 258 for r in local_risk.values())
    text = ["# 第127轮盘口误差监督独立比较", "",
        f"264折独立Cholesky重建、{roots}个独立标量求根通过。监督原值从原比赛标签和同ID盘口重算"
        f"{supervision_coordinates}个标量，辅助{aux_coordinates}个，距离坐标{distance_coordinates}个。"
        f"投影最大差异{max_projection_error:.3e}，潜在缩放{max_latent_scale_error:.3e}，"
        f"带宽{max_bandwidth_error:.3e}，概率{max_probability_error:.3e}；48项指标及报告复读通过。", "",
        "| 方案 | 固定对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 | 配对整日95%差值区间 |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        lo, hi = r["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
            f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "| 规格 | 核质量最小 | 求根最大残差 | 有效样本最小/中位 | 有效样本<10 | h>Scott | 最大h |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for n, r in local_risk.items():
        text.append(f"| {n} | {r['min_kernel_mass']:.6g} | {r['max_root_residual']:.3e} | "
            f"{r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
            f"{r['effective_samples_below_10']} | {r['bandwidth_above_scott']} | {r['max_bandwidth']:.6g} |")
    text += ["", "前两组比较仅改变监督，第三组涉及rank与辅助变化。扩大带宽可能过度平滑，"
        "风险不用于筛样。全部258目标和48项方案保留。主流程另核258三盘、264目标污染与88同日未来扰动。"
        "多轮历史研究不等同独立留出；超过65%需168命中，不自动激活或事后拼接。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_projection_kernel_refits": fits, "auxiliary_scalar_targets": aux_coordinates,
        "supervision_scalar_targets": supervision_coordinates, "scalar_distance_coordinates": distance_coordinates,
        "independent_root_solves": roots, "independent_report_rows": 48, "gradient_coordinates": 0,
        "max_projection_error": max_projection_error, "max_probability_error": max_probability_error,
        "max_latent_scale_error": max_latent_scale_error, "max_bandwidth_error": max_bandwidth_error,
        "local_risk": local_risk, "comparisons": comparisons, "source_hashes": hashes,
        "report_sha256": digest(report), "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("RESIDUAL_COMPARISON_PASS", local_risk, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
