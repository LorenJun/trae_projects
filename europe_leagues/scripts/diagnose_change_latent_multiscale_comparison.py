"""第133轮独立71维几何、2322次标量核和全系数BFGS验收。"""
import math
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research.round132_independent_geometry import geometry
from scripts.research.round133_independent_multiscale import verify_scales, scalar_kernel
from scripts.research.round130_independent_affine import radial_design, coefficients
from scripts.diagnose_change_latent_affine_comparison import derivatives, probability
from scripts.research_change_group_information import prepare_inputs
from scripts.verify_change_probability_metrics import metrics
from scripts.research.build_multiscale_round_report import render
from scripts.audit_change_secondary_market_sources import rebuild
from scripts.research_change_latent_multiscale import parent_invariants


def compare(rows, parents):
    result = {}
    days = sorted({q["date"] for q in rows})
    assert len(days) == 31
    daily = {d: [q for q in rows if q["date"] == d] for d in days}
    draw = np.random.default_rng(2026110133).integers(0, 31, (10000, 31))
    denominators = np.array([len(daily[d]) for d in days])[draw].sum(axis=1)
    top = lambda p: max(range(3), key=lambda k: p[k])
    for name, parent in parents.items():
        for suffix in ("", "_market25", "_round94_25"):
            current, previous = name+suffix, "round132_"+parent+suffix
            gain = [q["id"] for q in rows if top(q["arms"][current]) == q["label"]
                    and top(q["arms"][previous]) != q["label"]]
            loss = [q["id"] for q in rows if top(q["arms"][current]) != q["label"]
                    and top(q["arms"][previous]) == q["label"]]
            hits = sum(top(q["arms"][current]) == q["label"] for q in rows)
            old_hits = sum(top(q["arms"][previous]) == q["label"] for q in rows)
            hd = [sum(int(top(q["arms"][current]) == q["label"])-
                      int(top(q["arms"][previous]) == q["label"]) for q in daily[d]) for d in days]
            nd = [math.fsum(-math.log(q["arms"][current][q["label"]])+
                           math.log(q["arms"][previous][q["label"]]) for q in daily[d]) for d in days]
            assert hits-old_hits == len(gain)-len(loss)
            result[current+"__vs__"+previous] = {"name": current, "parent": previous,
                "interpretation": "fixed_three_scale_probability_mean_only", "samples": 258,
                "hits": hits, "parent_hits": old_hits, "gain": len(gain), "loss": len(loss),
                "net": hits-old_hits, "gain_ids": gain, "loss_ids": loss, "nll_delta": math.fsum(nd)/258,
                "paired_day_bootstrap": {"blocks": 31, "draws": 10000, "seed": 2026110133,
                    "accuracy_delta_percentile95_points": np.percentile(
                        np.array(hd)[draw].sum(axis=1)/denominators*100, [2.5, 97.5]).tolist(),
                    "nll_delta_percentile95": np.percentile(
                        np.array(nd)[draw].sum(axis=1)/denominators, [2.5, 97.5]).tolist(),
                    "descriptive_only_multiple_search_not_corrected": True}}
    assert len(result) == 9
    return result


def execute(workspace):
    directory = workspace/"change_direction_round133_2026-10-31"
    output = workspace/"change_direction_round133_multiscale_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round133_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round133_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["parent_invariant_records"] == 264
    assert receipt["gradient_coordinates"] == 5808 and receipt["local_optimizer_fits"] == 2322
    secondary, fields = rebuild(workspace)
    assert fields == load(workspace/"change_direction_round131_market_fields_2026-11-01.json")
    assert len(secondary) == 1433 and fields["independent_field_coordinates"] == 5732
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round133_{s}.json" for s in (
        "preflight_2026-10-31", "verification_2026-10-31", "metrics_2026-10-31",
        "day_risk_audit_2026-10-31", "pipeline_2026-11-01")]
    paths += [Path(__file__).resolve(), ROOT/"scripts/research/round133_independent_multiscale.py"]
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
                for n in range(123, 133)}
    pf = {(f["date"], f["league"]): f for f in load(workspace/"change_direction_round132_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and len(rows[0]["arms"]) == 102
    assert all(set(c) == set(ri) for c in controls.values())
    fits = roots = bfgs_fits = gradient_coordinates = distance_coordinates = 0
    context_coordinates = secondary_coordinates = conditional_coordinates = 0
    maximum = {k: 0. for k in ("projection", "probability", "parameter", "objective", "finite_gradient", "finite_hessian")}
    seen, diagnostics = [], {name: {str(m): [] for m in (.05, .10, .20)} for name in policy["specs"]}
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        training = [features[k] for k in fold["priced_training_ids"]]
        parent = pf[fold["date"], fold["league"]]
        assert fold["target_ids"] == parent["target_ids"] and fold["priced_training_ids"] == parent["priced_training_ids"]
        assert all(q["date"] < fold["date"] and q["league"] == fold["league"] for q in training)
        assert all(q["date"] == fold["date"] and q["league"] == fold["league"] for q in targets)
        seen += fold["target_ids"]
        for name in policy["specs"]:
            record = fold["projections"][name]
            previous = parent["projections"][policy["projection_parents"][name]]
            parent_invariants(record, previous)
            assert record["training_ids"] == record["supervision_ids"] == fold["priced_training_ids"]
            t, tt, wn, pe = geometry(training, targets, raw, markets, secondary, record)
            maximum["projection"] = max(maximum["projection"], pe)
            labels = [raw[q["id"]]["label"] for q in training]
            historical = np.asarray([markets[q["id"]]["market_probability"] for q in training])
            target_markets = np.asarray([markets[q["id"]]["market_probability"] for q in targets])
            ps = [ri[q["id"]]["arms"][name] for q in targets]
            check = verify_scales(t, tt, wn, labels, historical, target_markets, record, ps)
            roots += check["independent_root_solves"]
            bfgs_fits += check["independent_bfgs_fits"]
            for key in ("parameter", "probability", "objective"):
                maximum[key] = max(maximum[key], check["max_"+key+"_error"])
            middle = record["target_scale_diagnostics"][1]
            assert middle["target_kernel_diagnostics"] == previous["target_kernel_diagnostics"]
            assert middle["target_affine_diagnostics"] == previous["target_affine_diagnostics"]
            assert middle["probabilities"] == [controls[132][q["id"]]["arms"][policy["projection_parents"][name]] for q in targets]
            for j, target in enumerate(targets):
                rebuilt = check["probabilities"][j]
                for suffix, base in (("_market25", target_markets[j]), ("_round94_25", ri[target["id"]]["arms"]["round94_best"])):
                    np.testing.assert_allclose([.25*a+.75*b for a, b in zip(rebuilt, base)],
                        ri[target["id"]]["arms"][name+suffix], atol=3e-9, rtol=0)
                for scale_record in record["target_scale_diagnostics"]:
                    mass_goal = scale_record["target_kernel_mass"]
                    saved = scale_record["target_affine_diagnostics"][j]
                    local, v, kernel = scalar_kernel(t, tt[j], wn, mass_goal)
                    u = radial_design(t, tt[j])
                    assert len(saved["beta"]) == policy["coefficient_dimensions"][name]
                    co = coefficients(saved["beta"])
                    np.testing.assert_allclose(co, saved["coefficients"], atol=1e-15, rtol=0)
                    slope = math.sqrt(math.fsum(a*a for row in co[1:] for a in row))
                    offset = max(abs(math.fsum(float(a)*c[k] for a, c in zip(row, co))) for row in u for k in range(3))
                    assert abs(slope-saved["slope_norm"]) < 1e-12 and abs(offset-saved["max_training_offset"]) < 1e-12
                    theta = co[0]
                    np.testing.assert_allclose(theta, saved["intercept_theta"], atol=1e-15, rtol=0)
                    bounded_theta = [.6*math.tanh(a/.6) for a in theta]
                    np.testing.assert_allclose(bounded_theta, saved["bounded_theta"], atol=1e-15, rtol=0)
                    assert abs(max(abs(a-b) for a, b in zip(theta, bounded_theta))-saved["bounded_change_max"]) < 1e-12
                    assert saved["theta_above_bound"] == sum(abs(a) > .6 for a in theta)
                    neffective = 1/math.fsum(a*a for a in v)
                    assert abs(neffective-saved["smoothed_effective_samples"]) < 1e-8
                    logits = [math.log(float(p))+a for p, a in zip(target_markets[j], theta)]
                    ex = [math.exp(a-max(logits)) for a in logits]
                    rawp = [a/math.fsum(ex) for a in ex]
                    bounded = probability(theta, target_markets[j])
                    diagnostics[name][str(mass_goal)].append({"id": target["id"], "date": target["date"],
                        "local_effective_samples": kernel["local_effective_samples"],
                        "bandwidth_above_scott": kernel["bandwidth"] > record["scott_bandwidth"],
                        "slope_norm": slope, "max_training_offset": offset,
                        "intercept_max": max(abs(a) for a in theta),
                        "theta_above_bound": sum(abs(a) > .6 for a in theta),
                        "bound_probability_change": max(abs(a-b) for a, b in zip(rawp, bounded)),
                        "bound_top1_changed": int(np.argmax(rawp) != np.argmax(bounded)),
                        "smoothed_effective_samples": neffective, "newton_iterations": saved["newton_iterations"]})
                    if j == 0:
                        ge, he = derivatives(u, np.log(historical).tolist(), labels, v)
                        maximum["finite_gradient"] = max(maximum["finite_gradient"], ge)
                        maximum["finite_hessian"] = max(maximum["finite_hessian"], he)
                        gradient_coordinates += len(saved["beta"])
            distance_coordinates += 3*len(training)*len(targets)*record["rank"]
            context_coordinates += 3*(len(training)+len(targets))
            secondary_coordinates += 4*(len(training)+len(targets))
            conditional_coordinates += 28*(len(training)+len(targets))
            fits += 1
        print("INDEPENDENT_MULTISCALE", fold["date"], fold["league"], fits, roots, flush=True)
    assert fits == 264 and roots == bfgs_fits == 2322 and gradient_coordinates == 5808
    assert len(seen) == len(set(seen)) == 258
    for a, key in ((distance_coordinates, "scalar_distance_coordinates"),
        (context_coordinates, "independent_market_context_coordinates"),
        (secondary_coordinates, "independent_secondary_context_coordinates"),
        (conditional_coordinates, "independent_conditional_context_coordinates")):
        assert a == receipt[key]
    for name, v in load(directory/"summary.json")["overall"].items():
        assert metrics(rows, name) == v
    for q in rows:
        for n, control in controls.items():
            for name, ps in control[q["id"]]["arms"].items():
                if name.startswith("latent_"):
                    assert q["arms"][f"round{n}_"+name] == ps
    assert render(workspace) in (workspace/"change_direction_research_2026-10-31.md").read_text()
    comparisons = compare(rows, policy["projection_parents"])
    local_risk = {}
    for name, by_scale in diagnostics.items():
        local_risk[name] = {}
        for mass_goal, ds in by_scale.items():
            assert len(ds) == 258
            local_risk[name][mass_goal] = {"samples": len(ds),
                "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
                "median_local_effective_samples": float(np.median([d["local_effective_samples"] for d in ds])),
                "min_smoothed_effective_samples": min(d["smoothed_effective_samples"] for d in ds),
                "bandwidth_above_scott": sum(d["bandwidth_above_scott"] for d in ds),
                "max_slope_norm": max(d["slope_norm"] for d in ds),
                "max_training_offset": max(d["max_training_offset"] for d in ds),
                "max_intercept": max(d["intercept_max"] for d in ds),
                "targets_theta_above_bound": sum(d["theta_above_bound"] > 0 for d in ds),
                "max_bound_probability_change": max(d["bound_probability_change"] for d in ds),
                "bound_top1_changed": sum(d["bound_top1_changed"] for d in ds),
                "max_newton_iterations": max(d["newton_iterations"] for d in ds)}
    text = ["# 第133轮固定三尺度独立比较", "",
        f"264折71维Cholesky投影、2322标量核根、2322全系数BFGS、5808差分坐标与102项指标复读通过。"
        f"投影差{maximum['projection']:.3e}，系数差{maximum['parameter']:.3e}，概率差{maximum['probability']:.3e}。",
        "", "| 固定方案 | 新命中/258 | 父命中 | 新增/丢失 | NLL差 | 整日95%差值区间 |",
        "|---|---:|---:|---:|---:|---:|"]
    for c in comparisons.values():
        lo, hi = c["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {c['name']} | {c['hits']} | {c['parent_hits']} | {c['gain']}/{c['loss']} | "
                    f"{c['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "固定0.05/0.10/0.20各自拟合并生成概率，然后逐类平均。0.10分量恢复父轮。"
        "单尺度仅是审计分量，不能另行择优。完整258目标保持；固定九项配对。"
        "31北京日10000次bootstrap只作描述，未校正多轮搜索，历史队列不是独立留出。不激活生产。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
        "independent_projection_kernel_refits": fits, "independent_root_solves": roots,
        "independent_bfgs_solves": bfgs_fits, "gradient_coordinates": gradient_coordinates,
        "independent_report_rows": 102, "scalar_distance_coordinates": distance_coordinates,
        "independent_market_context_coordinates": context_coordinates,
        "independent_secondary_context_coordinates": secondary_coordinates,
        "independent_conditional_context_coordinates": conditional_coordinates,
        "raw_secondary_market_fields": 5732, "max_projection_error": maximum["projection"],
        "max_probability_error": maximum["probability"], "optimizer_max_errors": maximum,
        "parent_scale_exact_rows": 774, "fixed_kernel_masses": [.05, .10, .20],
        "comparisons": comparisons, "local_risk": local_risk, "optimizer_diagnostics": diagnostics,
        "source_hashes": hashes, "report_sha256": digest(report), "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("MULTISCALE_COMPARISON_PASS", maximum, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
