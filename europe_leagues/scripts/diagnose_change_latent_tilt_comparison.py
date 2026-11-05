"""第128轮标量局部似然、独立BFGS与固定九项配对比较。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research.round128_independent_bfgs import bfgs
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.diagnose_change_shared_latent_comparison import scale
from scripts.diagnose_change_latent_mass_comparison import rebuild_kernel
from scripts.research_change_group_information import prepare_inputs
from scripts.verify_change_probability_metrics import metrics
from scripts.build_change_causal_round_report import render


def scalar_objective(beta, log_markets, labels, weights):
    """逐行标量求和；不消费候选似然、梯度或Hessian函数。"""
    theta = [float(beta[0]), float(beta[1]), -float(beta[0])-float(beta[1])]
    losses, gradients, hessians = [], [[], []], [[[], []], [[], []]]
    basis = ((1., 0.), (0., 1.), (-1., -1.))
    for market, label, w in zip(log_markets, labels, weights):
        logits = [float(m)+t for m, t in zip(market, theta)]
        mx = max(logits)
        ex = [math.exp(v-mx) for v in logits]
        total = math.fsum(ex)
        p = [v/total for v in ex]
        losses.append(float(w)*(mx+math.log(total)-logits[label]))
        mean = [math.fsum(p[k]*basis[k][j] for k in range(3)) for j in range(2)]
        for j in range(2):
            gradients[j].append(float(w)*(mean[j]-basis[label][j]))
            for k in range(2):
                hessians[j][k].append(float(w)*(
                    math.fsum(p[c]*basis[c][j]*basis[c][k] for c in range(3))-mean[j]*mean[k]))
    value = math.fsum(losses)+.05*math.fsum(t*t for t in theta)
    gradient = np.array([math.fsum(gradients[j])+.1*(theta[j]-theta[2]) for j in range(2)])
    hessian = np.array([[math.fsum(hessians[j][k])+.1*(2. if j == k else 1.)
                         for k in range(2)] for j in range(2)])
    return value, gradient, hessian


def derivative_check(log_markets, labels, weights):
    probe = np.array([.013, -.017])
    _, gradient, hessian = scalar_objective(probe, log_markets, labels, weights)
    ge = he = 0.
    for k in range(2):
        hi, lo = probe.copy(), probe.copy()
        hi[k] += 1e-5
        lo[k] -= 1e-5
        hv, hg, _ = scalar_objective(hi, log_markets, labels, weights)
        lv, lg, _ = scalar_objective(lo, log_markets, labels, weights)
        ge = max(ge, abs((hv-lv)/2e-5-gradient[k]))
        he = max(he, float(np.max(abs((hg-lg)/2e-5-hessian[:, k]))))
    assert ge < 1e-8 and he < 1e-8
    return ge, he


def independent_tilt(t, tt, wn, labels, markets, target_markets, roots, saved):
    logs = [[math.log(float(p)) for p in m] for m in markets]
    outputs, risks = [], []
    maxima = dict(parameter=0., objective=0., gradient=0., hessian=0., bfgs_gradient=0.,
                  weight=0., finite_gradient=0., finite_hessian=0.)
    for j, target in enumerate(target_markets):
        distances = [math.fsum((float(a)-float(b))**2 for a, b in zip(row, tt[j])) for row in t]
        h = roots[j]["bandwidth"]
        local = [float(w)*math.exp(-d/(2*h*h)) for w, d in zip(wn, distances)]
        mass = math.fsum(local)
        v = [(a+.05*float(w))/(mass+.05) for a, w in zip(local, wn)]
        s = saved[j]
        we = max(abs(a-b) for a, b in zip(v, s["weights"]))
        assert we < 1e-10 and abs(math.fsum(v)-1.) < 1e-12
        value, gradient, hessian = scalar_objective(s["beta"], logs, labels, v)
        assert max(abs(gradient)) <= 1.01e-10
        np.testing.assert_allclose(gradient, s["gradient"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(hessian, s["hessian"], atol=1e-12, rtol=0)
        assert abs(value-s["objective"]) < 1e-12 and min(np.linalg.eigvalsh(hessian)) > 0
        fit = bfgs(lambda beta: scalar_objective(beta, logs, labels, v), logs, labels, v)
        bv, bg, _ = scalar_objective(fit.x, logs, labels, v)
        # 独立优化器状态码不替代终点梯度、参数、目标值和概率四项核验。
        assert max(abs(bg)) < 1e-8, (j, fit.message, bg)
        pe = float(np.max(abs(fit.x-s["beta"])))
        assert pe < 2e-8 and abs(bv-value) < 1e-12
        theta = [float(fit.x[0]), float(fit.x[1]), -float(fit.x[0])-float(fit.x[1])]
        saved_theta = [float(s["beta"][0]), float(s["beta"][1]),
                       -float(s["beta"][0])-float(s["beta"][1])]
        np.testing.assert_allclose(saved_theta, s["theta"], atol=1e-15, rtol=0)
        bound = [.6*math.tanh(v/.6) for v in theta]
        logits = [math.log(float(p))+b for p, b in zip(target, bound)]
        ex = [math.exp(a-max(logits)) for a in logits]
        outputs.append([a/math.fsum(ex) for a in ex])
        np.testing.assert_allclose([.6*math.tanh(v/.6) for v in saved_theta],
                                   s["bounded_theta"], atol=1e-15, rtol=0)
        neff = 1/math.fsum(w*w for w in v)
        assert abs(neff-s["smoothed_effective_samples"]) < 1e-8
        above = sum(abs(v) > .6 for v in saved_theta)
        assert above == s["theta_above_bound"]
        change = max(abs(a-b) for a, b in zip(saved_theta, s["bounded_theta"]))
        assert abs(change-s["bounded_change_max"]) < 1e-15
        raw_logits = [math.log(float(p))+a for p, a in zip(target, saved_theta)]
        raw_exp = [math.exp(a-max(raw_logits)) for a in raw_logits]
        raw_prob = [a/math.fsum(raw_exp) for a in raw_exp]
        bounded_logits = [math.log(float(p))+a for p, a in zip(target, s["bounded_theta"])]
        bounded_exp = [math.exp(a-max(bounded_logits)) for a in bounded_logits]
        bounded_prob = [a/math.fsum(bounded_exp) for a in bounded_exp]
        risks.append({"theta_max": max(abs(a) for a in saved_theta), "theta_above_bound": above,
            "bounded_change_max": change, "smoothed_effective_samples": neff,
            "bound_probability_change_max": max(abs(a-b) for a, b in zip(raw_prob, bounded_prob)),
            "bound_top1_changed": int(np.argmax(raw_prob) != np.argmax(bounded_prob)),
            "newton_iterations": s["newton_iterations"], "bfgs_iterations": fit.nit,
            "bfgs_success": bool(fit.success), "bfgs_message": str(fit.message)})
        for key, error in (("parameter", pe), ("objective", abs(value-s["objective"])),
                ("gradient", float(max(abs(gradient)))), ("hessian", float(np.max(abs(hessian-s["hessian"])))),
                ("bfgs_gradient", float(max(abs(bg)))), ("weight", we)):
            maxima[key] = max(maxima[key], error)
        if j == 0:
            ge, he = derivative_check(logs, labels, v)
            maxima["finite_gradient"], maxima["finite_hessian"] = ge, he
    return outputs, risks, maxima


def execute(workspace):
    directory = workspace/"change_direction_round128_2026-10-31"
    output = workspace/"change_direction_round128_tilt_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round128_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round128_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    assert receipt["gradient_coordinates"] == 528 and receipt["scalar_root_solves"] == 774
    assert receipt["local_optimizer_fits"] == 774 and receipt["exact_parent_records"] == 264
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round128_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/diagnose_change_shared_latent_comparison.py",
              ROOT/"scripts/diagnose_change_latent_mass_comparison.py",
              ROOT/"scripts/research/round128_independent_bfgs.py",
              ROOT/"scripts/verify_change_probability_metrics.py", ROOT/"scripts/build_change_causal_round_report.py"]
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
                for n in range(123, 128)}
    parent_folds = {(f["date"], f["league"]): f for f in load(
        workspace/"change_direction_round127_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and all(set(c) == set(ri) for c in controls.values())
    assert len(rows[0]["arms"]) == 57
    seen, fits, aux_coordinates, supervision_coordinates, distance_coordinates, roots = [], 0, 0, 0, 0, 0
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
            parent_name = policy["projection_parents"][name]
            record = fold["projections"][name]
            assert {k: v for k, v in record.items() if k not in (
                "target_tilt_diagnostics", "local_optimizer_fits")} == pf["projections"][parent_name]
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
                                    if parent_name != "latent_priced_outcome_offset" else 0.) for k in range(3)])
            np.testing.assert_allclose(supervision, record["supervision_values"], atol=1e-15, rtol=0)
            assert record["supervision_kind"] == ("onehot" if parent_name == "latent_priced_outcome_offset"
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
        print("INDEPENDENT_TILT", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(seen) == len(set(seen)) == 258
    assert distance_coordinates == receipt["scalar_distance_coordinates"] and roots == 774
    comparisons = {}
    for current, parent in policy["projection_parents"].items():
        for suffix in ("", "_market25", "_round94_25"):
            a_name, b_name = current+suffix, "round127_"+parent+suffix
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
                "name": a_name, "parent": b_name, "interpretation": "local_estimator_only", "samples": 258,
                "hits": nh, "parent_hits": oh, "gain": len(gain), "loss": len(loss),
                "net": nh-oh, "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
    assert len(comparisons) == 9
    days = sorted({q["date"] for q in rows})
    daily = {d: [q for q in rows if q["date"] == d] for d in days}
    draw = np.random.default_rng(2026110128).integers(0, len(days), (10000, len(days)))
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
            "blocks": len(days), "draws": 10000, "seed": 2026110128,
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
    assert render(workspace, 128) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    local_risk = {name: {
        "samples": len(ds), "max_root_residual": max(abs(d["root_residual"]) for d in ds),
        "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
        "median_local_effective_samples": float(np.median([d["local_effective_samples"] for d in ds])),
        "max_bandwidth": max(d["bandwidth"] for d in ds),
        "bandwidth_above_scott": sum(d["bandwidth"] > d["scott"] for d in ds),
        "max_unbounded_theta": max(d["theta_max"] for d in tilt_risks[name]),
        "targets_theta_above_bound": sum(d["theta_above_bound"] > 0 for d in tilt_risks[name]),
        "coordinates_theta_above_bound": sum(d["theta_above_bound"] for d in tilt_risks[name]),
        "max_bound_parameter_change": max(d["bounded_change_max"] for d in tilt_risks[name]),
        "max_bound_probability_change": max(d["bound_probability_change_max"] for d in tilt_risks[name]),
        "bound_top1_changed": sum(d["bound_top1_changed"] for d in tilt_risks[name]),
        "min_smoothed_effective_samples": min(d["smoothed_effective_samples"] for d in tilt_risks[name]),
        "max_newton_iterations": max(d["newton_iterations"] for d in tilt_risks[name]),
        "bfgs_status_non_success_terminal_verified": sum(not d["bfgs_success"] for d in tilt_risks[name])}
        for name, ds in diagnostics.items()}
    assert all(r["samples"] == 258 for r in local_risk.values())
    text = ["# 第128轮逐场赔率凸似然独立比较", "",
        f"264折Cholesky投影、774个标量核根、774次独立零初值BFGS通过；528个差分坐标通过。"
        f"监督{supervision_coordinates}、辅助{aux_coordinates}、距离{distance_coordinates}标量重建。"
        f"投影最大误差{max_projection_error:.3e}，BFGS参数{maxima['parameter']:.3e}，"
        f"候选终点梯度{maxima['gradient']:.3e}，独立终点梯度{maxima['bfgs_gradient']:.3e}，"
        f"概率{max_probability_error:.3e}。57项指标和报告复读通过。", "",
        "| 方案 | 固定父项 | 命中/258 | 父命中 | 新增/丢失 | 净变化 | NLL差 | 整日95%差值区间 |",
        "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        lo, hi = r["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
            f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "| 规格 | 有效样本最小/中位 | h>Scott | 未截断theta最大 | 超界目标/坐标 | 截断概率最大变化 | 截断改变Top1 |",
             "|---|---:|---:|---:|---:|---:|---:|"]
    for n, r in local_risk.items():
        text.append(f"| {n} | {r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
            f"{r['bandwidth_above_scott']} | {r['max_unbounded_theta']:.6f} | "
            f"{r['targets_theta_above_bound']}/{r['coordinates_theta_above_bound']} | "
            f"{r['max_bound_probability_change']:.6f} | {r['bound_top1_changed']} |")
    text += ["", "固定配对仅改变局部输出估计器。截断在凸拟合后应用，未冒称凸优化内约束。"
        "独立BFGS要求终点梯度<1e-8、参数差<2e-8、目标差<1e-12；候选Newton仍须<=1e-10。"
        "状态码与终点核验分别记录。全部258目标与57方案保留；31北京整日bootstrap"
        "为描述性区间，多轮搜索偏差未校正，不等同独立留出。超过65%需168命中，不自动激活生产。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_projection_kernel_refits": fits, "auxiliary_scalar_targets": aux_coordinates,
        "supervision_scalar_targets": supervision_coordinates, "scalar_distance_coordinates": distance_coordinates,
        "independent_root_solves": roots, "independent_report_rows": 57, "gradient_coordinates": 528,
        "independent_bfgs_solves": roots, "max_projection_error": max_projection_error,
        "max_probability_error": max_probability_error, "max_latent_scale_error": max_latent_scale_error,
        "max_bandwidth_error": max_bandwidth_error, "optimizer_max_errors": maxima,
        "local_risk": local_risk, "optimizer_diagnostics": tilt_risks, "comparisons": comparisons,
        "source_hashes": hashes, "report_sha256": digest(report), "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("TILT_COMPARISON_PASS", local_risk, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
