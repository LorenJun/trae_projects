"""第129轮独立39维盘口上下文、Cholesky与局部BFGS核验。"""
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
from scripts.diagnose_change_latent_tilt_comparison import independent_tilt
from scripts.research_change_group_information import prepare_inputs
from scripts.verify_change_probability_metrics import metrics
from scripts.build_change_causal_round_report import render


def raw_context(market):
    h, d, a = map(float, market)
    return [math.log(h/a), math.log(d/math.sqrt(h*a)),
            -math.fsum(p*math.log(p) for p in (h, d, a))]


def compare(rows, parents):
    comparisons = {}
    for current, parent in parents.items():
        for suffix in ("", "_market25", "_round94_25"):
            a_name, b_name = current+suffix, "round128_"+parent+suffix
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
                "name": a_name, "parent": b_name, "interpretation": "projection_context_only", "samples": 258,
                "hits": nh, "parent_hits": oh, "gain": len(gain), "loss": len(loss),
                "net": nh-oh, "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
    assert len(comparisons) == 9
    days = sorted({q["date"] for q in rows})
    assert len(days) == 31
    daily = {d: [q for q in rows if q["date"] == d] for d in days}
    draw = np.random.default_rng(2026110129).integers(0, len(days), (10000, len(days)))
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
            "blocks": 31, "draws": 10000, "seed": 2026110129,
            "accuracy_delta_percentile95_points": np.percentile(
                np.array(hd)[draw].sum(axis=1)/denominators*100, [2.5, 97.5]).tolist(),
            "nll_delta_percentile95": np.percentile(
                np.array(nd)[draw].sum(axis=1)/denominators, [2.5, 97.5]).tolist(),
            "descriptive_only_multiple_search_not_corrected": True}
    return comparisons


def execute(workspace):
    directory = workspace/"change_direction_round129_2026-10-31"
    output = workspace/"change_direction_round129_context_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round129_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round129_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    assert receipt["gradient_coordinates"] == 528 and receipt["scalar_root_solves"] == 774
    assert receipt["local_optimizer_fits"] == 774 and receipt["exact_parent_target_training_ids"] == 264
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round129_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/diagnose_change_shared_latent_comparison.py",
              ROOT/"scripts/diagnose_change_latent_mass_comparison.py",
              ROOT/"scripts/diagnose_change_latent_tilt_comparison.py",
              ROOT/"scripts/verify_change_probability_metrics.py", ROOT/"scripts/build_change_causal_round_report.py"]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    feature_rows = load(directory/"features.json")
    assert feature_rows == load(workspace/"change_direction_round128_2026-10-31/features.json")
    features = {q["id"]: q for q in feature_rows}
    rows = load(directory/"predictions.json")
    ri = {q["id"]: q for q in rows}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
                              workspace/"change_direction_round39_2026-10-31",
                              workspace/"change_direction_round22_2026-10-31")
    market_rows = {q["id"]: q for q in priced}
    market = {k: q["market_probability"] for k, q in market_rows.items()}
    controls = {n: {q["id"]: q for q in load(workspace/f"change_direction_round{n}_2026-10-31/predictions.json")}
                for n in range(123, 129)}
    parent_folds = {(f["date"], f["league"]): f for f in load(
        workspace/"change_direction_round128_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and all(set(c) == set(ri) for c in controls.values())
    assert len(rows[0]["arms"]) == 66
    seen, fits, aux_coordinates, supervision_coordinates, distance_coordinates, roots = [], 0, 0, 0, 0, 0
    context_coordinates = 0
    max_projection_error = max_probability_error = max_latent_scale_error = max_bandwidth_error = 0.
    maxima = {}
    diagnostics = {n: [] for n in policy["specs"]}
    tilt_risks = {n: [] for n in policy["specs"]}
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        seen += fold["target_ids"]
        pf = parent_folds[fold["date"], fold["league"]]
        assert fold["target_ids"] == pf["target_ids"] and fold["priced_training_ids"] == pf["priced_training_ids"]
        for name in policy["specs"]:
            record = fold["projections"][name]
            parent = pf["projections"][policy["projection_parents"][name]]
            ids = fold["priced_training_ids"]
            assert ids == record["training_ids"] == record["supervision_ids"] == parent["training_ids"]
            training = [features[k] for k in ids]
            assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
            assert record["training_max_date"] == max(q["date"] for q in training)
            wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
            wn /= wn.sum()
            cx = [raw_context(market[q["id"]]) for q in training]
            ct = [raw_context(market[q["id"]]) for q in targets]
            np.testing.assert_allclose(cx, record["training_market_context"], atol=1e-14, rtol=0)
            np.testing.assert_allclose(ct, record["target_market_context"], atol=1e-14, rtol=0)
            context_coordinates += 3*(len(training)+len(targets))
            x = [q["conversion_trend_features"]+c for q, c in zip(training, cx)]
            z, xm, xs = scale(x, wn)
            assert z.shape == (len(training), 39)
            np.testing.assert_allclose(xm[:36], parent["input_mean"], atol=1e-12, rtol=0)
            np.testing.assert_allclose(xs[:36], parent["input_scale"], atol=1e-12, rtol=0)
            supervision = []
            for q in training:
                r, m = raw[q["id"]], market_rows[q["id"]]
                assert all(r[k] == q[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
                assert all(m[k] == q[k] for k in ("id", "date", "league", "label"))
                supervision.append([float(k == r["label"])-(float(m["market_probability"][k])
                                    if name != "latent_context_priced_outcome_offset" else 0.) for k in range(3)])
            np.testing.assert_allclose(supervision, record["supervision_values"], atol=1e-15, rtol=0)
            assert record["supervision_values"] == parent["supervision_values"]
            assert record["supervision_kind"] == ("onehot" if name == "latent_context_priced_outcome_offset"
                                                  else "onehot_minus_market")
            supervision_coordinates += 3*len(training)
            y, ym, ys = scale(supervision, wn)
            for actual, key in ((xm, "input_mean"), (xs, "input_scale"),
                                (ym, "outcome_mean"), (ys, "outcome_scale")):
                np.testing.assert_allclose(actual, record[key], atol=1e-12, rtol=0)
            if "joint" in name:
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
            else:
                assert record["auxiliary_training_ids"] == [] and record["auxiliary_mean"] is None
            gram = sum(float(w)*np.outer(v, v) for w, v in zip(wn, z))+.3*np.eye(39)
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
            target_x = np.array([q["conversion_trend_features"]+c for q, c in zip(targets, ct)])
            xt = (target_x-xm)/xs@p
            t, lm, ls = scale(z@p, wn)
            tt = (xt-lm)/ls
            np.testing.assert_allclose(lm, record["latent_mean"], atol=1e-10, rtol=0)
            np.testing.assert_allclose(ls, record["latent_scale"], atol=1e-10, rtol=0)
            max_latent_scale_error = max(max_latent_scale_error,
                float(np.max(abs(lm-record["latent_mean"]))), float(np.max(abs(ls-record["latent_scale"]))))
            _, dr, neff, scott, prior, rho = rebuild_kernel(t, tt, wn, [raw[k]["label"] for k in ids],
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
            ps, risks, mx = independent_tilt(t, tt, wn, [raw[k]["label"] for k in ids],
                [market[k] for k in ids], [market[q["id"]] for q in targets],
                dr, record["target_tilt_diagnostics"])
            for k, v in mx.items():
                maxima[k] = max(maxima.get(k, 0.), v)
            tilt_risks[name] += risks
            expected = [ri[q["id"]]["arms"][name] for q in targets]
            pe = float(np.max(abs(np.array(ps)-expected)))
            assert pe < 1e-8, (name, fold["date"], pe)
            for q, probability in zip(targets, ps):
                arms = ri[q["id"]]["arms"]
                for suffix, base in (("_market25", market[q["id"]]), ("_round94_25", arms["round94_best"])):
                    np.testing.assert_allclose([.25*a+.75*b for a, b in zip(probability, base)],
                                               arms[name+suffix], atol=3e-9, rtol=0)
            max_probability_error = max(max_probability_error, pe)
            distance_coordinates += len(training)*len(targets)*rank
            roots += len(targets)
            diagnostics[name] += [{**d, "id": q["id"], "date": q["date"], "scott": scott}
                                  for q, d in zip(targets, dr)]
            fits += 1
        print("INDEPENDENT_CONTEXT", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(seen) == len(set(seen)) == 258
    assert distance_coordinates == receipt["scalar_distance_coordinates"] and roots == 774
    assert context_coordinates == receipt["independent_market_context_coordinates"]
    comparisons = compare(rows, policy["projection_parents"])
    summary = load(directory/"summary.json")["overall"]
    for name in rows[0]["arms"]:
        assert metrics(rows, name) == summary[name]
    for q in rows:
        for n, c in controls.items():
            for name, probability in c[q["id"]]["arms"].items():
                if name.startswith("latent_"):
                    assert q["arms"][f"round{n}_"+name] == probability
    assert render(workspace, 129) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    local_risk = {name: {"samples": len(ds),
        "max_root_residual": max(abs(d["root_residual"]) for d in ds),
        "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
        "median_local_effective_samples": float(np.median([d["local_effective_samples"] for d in ds])),
        "max_bandwidth": max(d["bandwidth"] for d in ds),
        "bandwidth_above_scott": sum(d["bandwidth"] > d["scott"] for d in ds),
        "max_unbounded_theta": max(d["theta_max"] for d in tilt_risks[name]),
        "targets_theta_above_bound": sum(d["theta_above_bound"] > 0 for d in tilt_risks[name]),
        "coordinates_theta_above_bound": sum(d["theta_above_bound"] for d in tilt_risks[name]),
        "max_bound_probability_change": max(d["bound_probability_change_max"] for d in tilt_risks[name]),
        "bound_top1_changed": sum(d["bound_top1_changed"] for d in tilt_risks[name]),
        "min_smoothed_effective_samples": min(d["smoothed_effective_samples"] for d in tilt_risks[name]),
        "max_newton_iterations": max(d["newton_iterations"] for d in tilt_risks[name]),
        "bfgs_status_non_success_terminal_verified": sum(not d["bfgs_success"] for d in tilt_risks[name])}
        for name, ds in diagnostics.items()}
    assert all(r["samples"] == 258 for r in local_risk.values())
    text = ["# 第129轮盘口条件化趋势空间独立比较", "",
        f"264折39维Cholesky投影、774标量核根、774独立BFGS及528差分坐标通过。"
        f"盘口变换{context_coordinates}、监督{supervision_coordinates}、辅助{aux_coordinates}、"
        f"距离{distance_coordinates}标量重建。投影误差{max_projection_error:.3e}，"
        f"独立BFGS参数差{maxima['parameter']:.3e}、终点梯度{maxima['bfgs_gradient']:.3e}，"
        f"概率误差{max_probability_error:.3e}，全部66行指标及报告复读通过。", "",
        "| 方案 | 固定父项 | 命中/258 | 父命中 | 新增/丢失 | 净变化 | NLL差 | 整日95%差值区间 |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        lo, hi = r["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
            f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "| 规格 | 有效样本最小/中位 | h>Scott | 未截断theta最大 | 超界目标/坐标 | 截断改变Top1 |",
             "|---|---:|---:|---:|---:|---:|"]
    for n, r in local_risk.items():
        text.append(f"| {n} | {r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
            f"{r['bandwidth_above_scott']} | {r['max_unbounded_theta']:.6f} | "
            f"{r['targets_theta_above_bound']}/{r['coordinates_theta_above_bound']} | {r['bound_top1_changed']} |")
    text += ["", "固定比较仅增加39维投影中的三项盘口位置输入；局部凸似然及其他规格未改变。"
        "先验缩放、同日隔离及三盘门保持。未截断拟合与输出截断分别记录；BFGS状态码与终点核验分别保存。"
        "31北京整日10000次配对区间为描述性统计，未校正多轮搜索；完整258目标保留，不冒称独立留出。"
        "超过65%需168命中，不事后拼接联赛赢家、不自动激活生产。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_projection_kernel_refits": fits, "auxiliary_scalar_targets": aux_coordinates,
        "supervision_scalar_targets": supervision_coordinates, "scalar_distance_coordinates": distance_coordinates,
        "independent_market_context_coordinates": context_coordinates, "independent_root_solves": roots,
        "independent_report_rows": 66, "gradient_coordinates": 528, "independent_bfgs_solves": roots,
        "max_projection_error": max_projection_error, "max_probability_error": max_probability_error,
        "max_latent_scale_error": max_latent_scale_error, "max_bandwidth_error": max_bandwidth_error,
        "optimizer_max_errors": maxima, "local_risk": local_risk, "optimizer_diagnostics": tilt_risks,
        "comparisons": comparisons, "source_hashes": hashes, "report_sha256": digest(report),
        "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("CONTEXT_COMPARISON_PASS", local_risk, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
