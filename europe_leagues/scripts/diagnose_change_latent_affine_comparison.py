"""第130轮独立39维几何、径向设计和全系数BFGS比较。"""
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
from scripts.diagnose_change_latent_context_comparison import raw_context
from scripts.research.round130_independent_affine import radial_design, scalar_objective, coefficients, bfgs
from scripts.research_change_group_information import prepare_inputs
from scripts.verify_change_probability_metrics import metrics
from scripts.build_change_causal_round_report import render


def geometry(training, targets, raw, market_rows, record):
    ids = [q["id"] for q in training]
    wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
    wn /= wn.sum()
    cx = [raw_context(market_rows[q["id"]]["market_probability"]) for q in training]
    ct = [raw_context(market_rows[q["id"]]["market_probability"]) for q in targets]
    np.testing.assert_allclose(cx, record["training_market_context"], atol=1e-14, rtol=0)
    np.testing.assert_allclose(ct, record["target_market_context"], atol=1e-14, rtol=0)
    z, xm, xs = scale([q["conversion_trend_features"]+c for q, c in zip(training, cx)], wn)
    supervision = []
    for q in training:
        r, m = raw[q["id"]], market_rows[q["id"]]
        assert all(r[k] == q[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
        assert all(m[k] == q[k] for k in ("id", "date", "league", "label"))
        supervision.append([float(k == r["label"])-(float(m["market_probability"][k])
            if record["supervision_kind"] == "onehot_minus_market" else 0.) for k in range(3)])
    np.testing.assert_allclose(supervision, record["supervision_values"], atol=1e-15, rtol=0)
    y, ym, ys = scale(supervision, wn)
    for actual, key in ((xm, "input_mean"), (xs, "input_scale"), (ym, "outcome_mean"), (ys, "outcome_scale")):
        np.testing.assert_allclose(actual, record[key], atol=1e-12, rtol=0)
    if record["rank"] == 4:
        assert ids == record["auxiliary_training_ids"]
        aux = []
        for q in training:
            v = raw[q["id"]]["process_statistics"][0]
            aux.append([math.log1p(v[0]), -math.log1p(v[1]), -float(v[2]),
                        float(v[3]), math.log1p(v[4]), -math.log1p(v[5])])
        a, am, ast = scale(aux, wn)
        np.testing.assert_allclose(am, record["auxiliary_mean"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(ast, record["auxiliary_scale"], atol=1e-12, rtol=0)
        y = np.c_[y, .5*a]
    else:
        assert record["auxiliary_training_ids"] == [] and record["auxiliary_mean"] is None
    gram = sum(float(w)*np.outer(v, v) for w, v in zip(wn, z))+.3*np.eye(39)
    cross = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
    lower = np.linalg.cholesky(gram)
    white = np.linalg.solve(lower, cross)
    eigen, vectors = np.linalg.eigh(white@white.T)
    p = np.linalg.solve(lower.T, vectors[:, np.argsort(eigen)[::-1][:record["rank"]]])
    saved = np.array(record["projection"])
    for k in range(record["rank"]):
        if p[:, k]@gram@saved[:, k] < 0:
            p[:, k] *= -1
    error = float(np.max(abs(p-saved)))
    assert error < 2e-8
    xt = (np.array([q["conversion_trend_features"]+c for q, c in zip(targets, ct)])-xm)/xs@p
    t, lm, ls = scale(z@p, wn)
    np.testing.assert_allclose(lm, record["latent_mean"], atol=1e-10, rtol=0)
    np.testing.assert_allclose(ls, record["latent_scale"], atol=1e-10, rtol=0)
    return t, (xt-lm)/ls, wn, error


def derivatives(u, logs, labels, weights):
    probe = np.linspace(-.017, .013, 2*len(u[0]))
    _, gradient, hessian = scalar_objective(probe, u, logs, labels, weights)
    ge = he = 0.
    for k in range(len(probe)):
        hi, lo = probe.copy(), probe.copy()
        hi[k] += 1e-5
        lo[k] -= 1e-5
        hv, hg, _ = scalar_objective(hi, u, logs, labels, weights, False)
        lv, lg, _ = scalar_objective(lo, u, logs, labels, weights, False)
        ge = max(ge, abs((hv-lv)/2e-5-gradient[k]))
        he = max(he, float(np.max(abs((hg-lg)/2e-5-hessian[:, k]))))
    assert ge < 1e-8 and he < 1e-8
    return ge, he


def probability(theta, market):
    logits = [math.log(float(p))+.6*math.tanh(float(a)/.6) for a, p in zip(theta, market)]
    ex = [math.exp(a-max(logits)) for a in logits]
    return [a/math.fsum(ex) for a in ex]


def compare(rows, parents):
    result = {}
    days = sorted({q["date"] for q in rows})
    assert len(days) == 31
    daily = {d: [q for q in rows if q["date"] == d] for d in days}
    draw = np.random.default_rng(2026110130).integers(0, len(days), (10000, len(days)))
    denominators = np.array([len(daily[d]) for d in days])[draw].sum(axis=1)
    top = lambda p: max(range(3), key=lambda k: p[k])
    for name, parent in parents.items():
        for suffix in ("", "_market25", "_round94_25"):
            current, previous = name+suffix, "round129_"+parent+suffix
            gain = [q["id"] for q in rows if top(q["arms"][current]) == q["label"]
                    and top(q["arms"][previous]) != q["label"]]
            loss = [q["id"] for q in rows if top(q["arms"][current]) != q["label"]
                    and top(q["arms"][previous]) == q["label"]]
            hits = sum(top(q["arms"][current]) == q["label"] for q in rows)
            old_hits = sum(top(q["arms"][previous]) == q["label"] for q in rows)
            hd, nd = [], []
            for day in days:
                hd.append(sum(int(top(q["arms"][current]) == q["label"])-
                              int(top(q["arms"][previous]) == q["label"]) for q in daily[day]))
                nd.append(math.fsum(-math.log(q["arms"][current][q["label"]])+
                    math.log(q["arms"][previous][q["label"]]) for q in daily[day]))
            assert hits-old_hits == len(gain)-len(loss)
            result[current+"__vs__"+previous] = {"name": current, "parent": previous,
                "interpretation": "local_affine_estimator_only", "samples": 258,
                "hits": hits, "parent_hits": old_hits, "gain": len(gain), "loss": len(loss),
                "net": hits-old_hits, "gain_ids": gain, "loss_ids": loss,
                "nll_delta": math.fsum(nd)/258, "paired_day_bootstrap": {
                    "blocks": 31, "draws": 10000, "seed": 2026110130,
                    "accuracy_delta_percentile95_points": np.percentile(
                        np.array(hd)[draw].sum(axis=1)/denominators*100, [2.5, 97.5]).tolist(),
                    "nll_delta_percentile95": np.percentile(
                        np.array(nd)[draw].sum(axis=1)/denominators, [2.5, 97.5]).tolist(),
                    "descriptive_only_multiple_search_not_corrected": True}}
    assert len(result) == 9
    return result


def execute(workspace):
    directory = workspace/"change_direction_round130_2026-10-31"
    output = workspace/"change_direction_round130_affine_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round130_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round130_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["exact_parent_records"] == 264
    assert receipt["gradient_coordinates"] == 1936 and receipt["local_optimizer_fits"] == 774
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round130_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/research/round130_independent_affine.py"]
    hashes.update({str(p): digest(p) for p in paths})
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    raw = {q["id"]: q for q in load(workspace/"change_direction_recovered_history_2026-10-31/raw.json")}
    features = {q["id"]: q for q in load(directory/"features.json")}
    rows = load(directory/"predictions.json")
    ri = {q["id"]: q for q in rows}
    priced, _ = prepare_inputs(workspace/"change_direction_recovered_history_2026-10-31",
        workspace/"change_direction_round39_2026-10-31", workspace/"change_direction_round22_2026-10-31")
    markets = {q["id"]: q for q in priced}
    controls = {n: {q["id"]: q for q in load(workspace/f"change_direction_round{n}_2026-10-31/predictions.json")}
                for n in range(123, 130)}
    pf = {(f["date"], f["league"]): f for f in load(workspace/"change_direction_round129_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and len(rows[0]["arms"]) == 75
    assert all(set(c) == set(ri) for c in controls.values())
    fits = roots = gradient_coordinates = distance_coordinates = context_coordinates = 0
    max_projection = max_probability = max_parameter = max_gradient = max_bfgs_gradient = 0.
    max_hessian = max_objective = max_finite_gradient = max_finite_hessian = 0.
    seen, diagnostics = [], {name: [] for name in policy["specs"]}
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        training = [features[k] for k in fold["priced_training_ids"]]
        parent = pf[fold["date"], fold["league"]]
        assert fold["target_ids"] == parent["target_ids"]
        assert fold["priced_training_ids"] == parent["priced_training_ids"]
        assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
        assert all(q["date"] == fold["date"] and q["league"] == fold["league"] for q in targets)
        seen += fold["target_ids"]
        for name in policy["specs"]:
            record = fold["projections"][name]
            inherited = {k: v for k, v in record.items()
                         if k not in ("target_affine_diagnostics", "affine_optimizer_fits")}
            assert inherited == parent["projections"][policy["projection_parents"][name]]
            assert record["training_ids"] == record["supervision_ids"] == fold["priced_training_ids"]
            t, tt, wn, pe = geometry(training, targets, raw, markets, record)
            max_projection = max(max_projection, pe)
            labels = [raw[q["id"]]["label"] for q in training]
            historical = [markets[q["id"]]["market_probability"] for q in training]
            target_markets = [markets[q["id"]]["market_probability"] for q in targets]
            logs = [[math.log(float(p)) for p in m] for m in historical]
            _, dr, neff, scott, prior, rho = rebuild_kernel(t, tt, wn, labels, historical, target_markets)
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
            for j, target in enumerate(targets):
                u = radial_design(t, tt[j])
                distances = [math.fsum((float(a)-float(b))**2 for a, b in zip(row, tt[j])) for row in t]
                local = [float(w)*math.exp(-d/(2*dr[j]["bandwidth"]**2)) for w, d in zip(wn, distances)]
                mass = math.fsum(local)
                v = [(a+.05*float(w))/(mass+.05) for a, w in zip(local, wn)]
                saved = record["target_affine_diagnostics"][j]
                np.testing.assert_allclose(v, saved["weights"], atol=1e-10, rtol=0)
                assert len(saved["beta"]) == policy["coefficient_dimensions"][name]
                value, gradient, hessian = scalar_objective(saved["beta"], u, logs, labels, v)
                assert max(abs(gradient)) <= 1.01e-10
                assert abs(value-saved["objective"]) < 1e-12
                np.testing.assert_allclose(gradient, saved["gradient"], atol=1e-12, rtol=0)
                np.testing.assert_allclose(hessian, saved["hessian"], atol=1e-12, rtol=0)
                assert min(np.linalg.eigvalsh(hessian)) > 0
                fit = bfgs(u, logs, labels, v)
                fitted_value, fitted_gradient, _ = scalar_objective(fit.x, u, logs, labels, v, False)
                parameter_error = float(np.max(abs(fit.x-saved["beta"])))
                assert parameter_error < 2e-8 and max(abs(fitted_gradient)) < 1e-8
                assert abs(fitted_value-value) < 1e-12 and fit.success
                saved_co = coefficients(saved["beta"])
                np.testing.assert_allclose(saved_co, saved["coefficients"], atol=1e-15, rtol=0)
                slope_norm = math.sqrt(math.fsum(a*a for row in saved_co[1:] for a in row))
                offset_max = max(abs(math.fsum(float(a)*c[k] for a, c in zip(row, saved_co)))
                                 for row in u for k in range(3))
                assert abs(slope_norm-saved["slope_norm"]) < 1e-12
                assert abs(offset_max-saved["max_training_offset"]) < 1e-12
                theta = saved_co[0]
                np.testing.assert_allclose(theta, saved["intercept_theta"], atol=1e-15, rtol=0)
                bound = [.6*math.tanh(a/.6) for a in theta]
                np.testing.assert_allclose(bound, saved["bounded_theta"], atol=1e-15, rtol=0)
                ps = probability(coefficients(fit.x)[0], target_markets[j])
                expected = ri[target["id"]]["arms"][name]
                probability_error = max(abs(a-b) for a, b in zip(ps, expected))
                assert probability_error < 1e-8
                for suffix, base in (("_market25", target_markets[j]),
                                     ("_round94_25", ri[target["id"]]["arms"]["round94_best"])):
                    np.testing.assert_allclose([.25*a+.75*b for a, b in zip(ps, base)],
                        ri[target["id"]]["arms"][name+suffix], atol=3e-9, rtol=0)
                neffective = 1/math.fsum(a*a for a in v)
                assert abs(neffective-saved["smoothed_effective_samples"]) < 1e-8
                raw_logits = [math.log(float(p))+a for p, a in zip(target_markets[j], theta)]
                raw_exp = [math.exp(a-max(raw_logits)) for a in raw_logits]
                raw_probability = [a/math.fsum(raw_exp) for a in raw_exp]
                bounded_probability = probability(theta, target_markets[j])
                diagnostics[name].append({"id": target["id"], "date": target["date"],
                    "local_effective_samples": dr[j]["local_effective_samples"],
                    "bandwidth_above_scott": dr[j]["bandwidth"] > scott,
                    "slope_norm": slope_norm, "max_training_offset": offset_max,
                    "intercept_max": max(abs(a) for a in theta),
                    "theta_above_bound": sum(abs(a) > .6 for a in theta),
                    "bound_probability_change": max(abs(a-b) for a, b in zip(raw_probability, bounded_probability)),
                    "bound_top1_changed": int(np.argmax(raw_probability) != np.argmax(bounded_probability)),
                    "smoothed_effective_samples": neffective, "newton_iterations": saved["newton_iterations"],
                    "bfgs_iterations": fit.nit, "bfgs_gradient": float(max(abs(fitted_gradient)))})
                max_probability = max(max_probability, probability_error)
                max_parameter = max(max_parameter, parameter_error)
                max_gradient = max(max_gradient, float(max(abs(gradient))))
                max_bfgs_gradient = max(max_bfgs_gradient, float(max(abs(fitted_gradient))))
                max_hessian = max(max_hessian, float(np.max(abs(hessian-saved["hessian"]))))
                max_objective = max(max_objective, abs(value-saved["objective"]))
                if j == 0:
                    ge, he = derivatives(u, logs, labels, v)
                    max_finite_gradient, max_finite_hessian = max(max_finite_gradient, ge), max(max_finite_hessian, he)
                    gradient_coordinates += len(saved["beta"])
            distance_coordinates += len(training)*len(targets)*record["rank"]
            context_coordinates += 3*(len(training)+len(targets))
            roots += len(targets)
            fits += 1
        print("INDEPENDENT_AFFINE", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and roots == 774 and gradient_coordinates == 1936
    assert len(seen) == len(set(seen)) == 258
    assert distance_coordinates == receipt["scalar_distance_coordinates"]
    assert context_coordinates == receipt["independent_market_context_coordinates"]
    summary = load(directory/"summary.json")["overall"]
    for name in summary:
        assert metrics(rows, name) == summary[name]
    for q in rows:
        for n, c in controls.items():
            for name, ps in c[q["id"]]["arms"].items():
                if name.startswith("latent_"):
                    assert q["arms"][f"round{n}_"+name] == ps
    assert render(workspace, 130) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    comparisons = compare(rows, policy["projection_parents"])
    local_risk = {name: {"samples": len(ds),
        "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
        "median_local_effective_samples": float(np.median([d["local_effective_samples"] for d in ds])),
        "min_smoothed_effective_samples": min(d["smoothed_effective_samples"] for d in ds),
        "bandwidth_above_scott": sum(d["bandwidth_above_scott"] for d in ds),
        "max_slope_norm": max(d["slope_norm"] for d in ds),
        "median_slope_norm": float(np.median([d["slope_norm"] for d in ds])),
        "max_training_offset": max(d["max_training_offset"] for d in ds),
        "max_intercept": max(d["intercept_max"] for d in ds),
        "targets_theta_above_bound": sum(d["theta_above_bound"] > 0 for d in ds),
        "coordinates_theta_above_bound": sum(d["theta_above_bound"] for d in ds),
        "max_bound_probability_change": max(d["bound_probability_change"] for d in ds),
        "bound_top1_changed": sum(d["bound_top1_changed"] for d in ds),
        "max_newton_iterations": max(d["newton_iterations"] for d in ds),
        "max_bfgs_iterations": max(d["bfgs_iterations"] for d in ds)} for name, ds in diagnostics.items()}
    assert all(r["samples"] == 258 for r in local_risk.values())
    text = ["# 第130轮局部仿射偏移独立比较", "",
        f"264折39维Cholesky投影、774标量核根、774独立全系数BFGS、1936差分坐标通过。"
        f"投影最大误差{max_projection:.3e}，系数差{max_parameter:.3e}，"
        f"独立终点梯度{max_bfgs_gradient:.3e}，概率差{max_probability:.3e}；75项指标和报告复读通过。",
        "", "| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in comparisons.values():
        lo, hi = c["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {c['name']} | {c['hits']} | {c['parent_hits']} | {c['gain']}/{c['loss']} | "
                    f"{c['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "| 规格 | 局部有效样本最小/中位 | 斜率范数最大/中位 | 训练偏移最大 | 截断改变Top1 |",
             "|---|---:|---:|---:|---:|"]
    for name, r in local_risk.items():
        text.append(f"| {name} | {r['min_local_effective_samples']:.4f}/{r['median_local_effective_samples']:.4f} | "
                    f"{r['max_slope_norm']:.6f}/{r['median_slope_norm']:.6f} | "
                    f"{r['max_training_offset']:.6f} | {r['bound_top1_changed']} |")
    text += ["", "仿射斜率与截距在同一历史凸目标中拟合；输出只取目标截距，截断在拟合后应用。"
        "固定九项配对仅改变局部估计器，258目标全部保留。31北京日10000次配对bootstrap为描述区间，"
        "未校正多轮搜索，历史队列不是独立留出。不自动激活生产。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_projection_kernel_refits": fits, "independent_root_solves": roots,
        "independent_bfgs_solves": roots, "gradient_coordinates": gradient_coordinates,
        "independent_report_rows": 75, "scalar_distance_coordinates": distance_coordinates,
        "independent_market_context_coordinates": context_coordinates,
        "max_projection_error": max_projection, "max_probability_error": max_probability,
        "optimizer_max_errors": {"parameter": max_parameter, "gradient": max_gradient,
            "bfgs_gradient": max_bfgs_gradient, "hessian": max_hessian, "objective": max_objective,
            "finite_gradient": max_finite_gradient, "finite_hessian": max_finite_hessian},
        "comparisons": comparisons, "local_risk": local_risk, "optimizer_diagnostics": diagnostics,
        "source_hashes": hashes, "report_sha256": digest(report), "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("AFFINE_COMPARISON_PASS", local_risk, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
