"""第125轮独立Cholesky共享投影及标量局部分布重建。"""
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.diagnose_change_shared_latent_comparison import scale
from scripts.research_change_group_information import prepare_inputs


def rebuild_kernel(t, tt, w, labels, markets, target_markets):
    """从标量距离和类别质量独立重建，不导入候选估计函数。"""
    neff = 1/math.fsum(float(v)**2 for v in w)
    h = neff**(-1/(len(t[0])+4))
    prior = [math.fsum(float(v)*int(y == k) for v, y in zip(w, labels)) for k in range(3)]
    rho = ([math.fsum(float(v)*float(m[k]) for v, m in zip(w, markets))
            for k in range(3)] if markets is not None else None)
    outputs, diagnostic = [], []
    for j, target in enumerate(tt):
        d = [math.fsum((float(a)-float(b))**2 for a, b in zip(target, row)) for row in t]
        u = [float(v)*math.exp(-distance/(2*h*h)) for v, distance in zip(w, d)]
        mass = math.fsum(u)
        actual = [(math.fsum(v*int(y == k) for v, y in zip(u, labels))+.05*prior[k])/(mass+.05)
                  for k in range(3)]
        if markets is not None:
            expected = [(math.fsum(v*float(m[k]) for v, m in zip(u, markets))+.05*rho[k])/(mass+.05)
                        for k in range(3)]
            correction = [.6*math.tanh((math.log(actual[k])-math.log(expected[k]))/.6)
                          for k in range(3)]
            logits = [math.log(target_markets[j][k])+correction[k] for k in range(3)]
            exponentials = [math.exp(v-max(logits)) for v in logits]
            ps = [v/math.fsum(exponentials) for v in exponentials]
        else:
            expected, correction, ps = None, None, actual
        assert all(v > 0 for v in ps) and abs(math.fsum(ps)-1) < 1e-12
        diagnostic.append({"kernel_mass": mass,
                           "local_effective_samples": mass*mass/math.fsum(v*v for v in u) if mass else 0.,
                           "prior_fraction": .05/(mass+.05), "actual_probability": actual,
                           "market_expectation": expected, "bounded_residual": correction})
        outputs.append(ps)
    return outputs, diagnostic, neff, h, prior, rho


def execute(workspace):
    directory = workspace/"change_direction_round125_2026-10-31"
    output = workspace/"change_direction_round125_local_comparison_2026-11-01.json"
    report = output.with_suffix(".md")
    assert not output.exists() and not report.exists()
    assert load(workspace/"change_direction_round125_pipeline_2026-11-01.json")["status"] == "PASS"
    receipt = load(workspace/"change_direction_round125_verification_2026-10-31.json")
    assert receipt["status"] == "PASS" and receipt["independent_projection_subspaces"] == 264
    assert receipt["gradient_coordinates"] == 0
    hashes = dict(load(directory/"source_hashes.json"))
    paths = [directory/(n+".json") for n in ("features", "predictions", "summary", "folds", "policy",
                                            "causal_history", "source_hashes")]
    paths += [workspace/f"change_direction_round125_{s}.json" for s in (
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
    controls = {n: {q["id"]: q for q in load(workspace/f"change_direction_round{n}_2026-10-31/predictions.json")}
                for n in (123, 124)}
    parent_folds = {(f["date"], f["league"]): f for f in load(
        workspace/"change_direction_round123_2026-10-31/folds.json")}
    policy = load(directory/"policy.json")
    assert len(rows) == len(ri) == 258 and all(set(c) == set(ri) for c in controls.values())
    seen, fits, auxiliary_coordinates, distance_coordinates = [], 0, 0, 0
    max_projection_error = max_probability_error = max_latent_scale_error = 0.
    diagnostics = {n: [] for n in policy["specs"]}
    for fold in load(directory/"folds.json"):
        targets = [features[k] for k in fold["target_ids"]]
        seen += fold["target_ids"]
        parent_fold = parent_folds[fold["date"], fold["league"]]
        assert fold["target_ids"] == parent_fold["target_ids"]
        for name, spec in policy["specs"].items():
            record = fold["projections"][name]
            parent_record = parent_fold["projections"][policy["projection_parents"][name]]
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
                auxiliary_coordinates += 6*len(training)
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
            ps, dr, neff, h, prior, rho = rebuild_kernel(
                t, tt, wn, [q["label"] for q in training],
                [market[k] for k in ids] if spec[1] else None,
                [market[q["id"]] for q in targets] if spec[1] else None)
            np.testing.assert_allclose([neff, h], [record["effective_training_samples"], record["bandwidth"]],
                                       atol=1e-10, rtol=0)
            np.testing.assert_allclose(prior, record["actual_prior"], atol=1e-12, rtol=0)
            if spec[1]:
                np.testing.assert_allclose(rho, record["market_prior"], atol=1e-12, rtol=0)
            else:
                assert record["market_prior"] is None
            for a, b in zip(dr, record["target_kernel_diagnostics"]):
                for k in a:
                    if a[k] is None:
                        assert b[k] is None
                    else:
                        np.testing.assert_allclose(a[k], b[k], atol=1e-8, rtol=0)
            expected = [ri[q["id"]]["arms"][name] for q in targets]
            pe = float(np.max(abs(np.array(ps)-expected)))
            assert pe < 1e-9, (name, fold["date"], pe)
            max_probability_error = max(max_probability_error, pe)
            distance_coordinates += len(training)*len(targets)*rank
            diagnostics[name] += [{**d, "id": q["id"], "date": q["date"]} for q, d in zip(targets, dr)]
            fits += 1
        print("INDEPENDENT_LOCAL", fold["date"], fold["league"], fits, flush=True)
    assert fits == 264 and len(seen) == len(set(seen)) == 258
    assert distance_coordinates == receipt["scalar_distance_coordinates"]
    comparisons = {}
    for name, parent in policy["projection_parents"].items():
        for suffix in ("", "_market25", "_round94_25"):
            for number, pname in ((123, parent), (124, parent.replace("latent_", "latent_quadratic_"))):
                current, baseline = name+suffix, f"round{number}_"+pname+suffix
                gain, loss, nh, oh, nll = [], [], 0, 0, 0.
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
                comparisons[current+f"_vs_{number}"] = {
                    "name": current, "parent": baseline, "samples": 258, "hits": nh, "parent_hits": oh,
                    "gain": len(gain), "loss": len(loss), "net": len(gain)-len(loss),
                    "gain_ids": gain, "loss_ids": loss, "nll_delta": nll/258}
                assert nh-oh == len(gain)-len(loss)
    assert len(comparisons) == 18
    # 配对整日重采样保持当天全部比赛一起，不将逐场样本冒称独立。
    days = sorted({q["date"] for q in rows})
    daily = {day: [q for q in rows if q["date"] == day] for day in days}
    draw = np.random.default_rng(2026110125).integers(0, len(days), (10000, len(days)))
    sizes = np.array([len(daily[d]) for d in days])
    denominators = sizes[draw].sum(axis=1)
    for r in comparisons.values():
        hit_delta, nll_delta = [], []
        for day in days:
            hd, nd = 0, 0.
            for q in daily[day]:
                a, b, y = q["arms"][r["name"]], q["arms"][r["parent"]], q["label"]
                hd += int(max(range(3), key=lambda k: a[k]) == y)
                hd -= int(max(range(3), key=lambda k: b[k]) == y)
                nd += -math.log(a[y])+math.log(b[y])
            hit_delta.append(hd)
            nll_delta.append(nd)
        delta = np.array(hit_delta)[draw].sum(axis=1)/denominators*100
        loss_delta = np.array(nll_delta)[draw].sum(axis=1)/denominators
        r["paired_day_bootstrap"] = {
            "blocks": len(days), "draws": 10000, "seed": 2026110125,
            "accuracy_delta_percentile95_points": np.percentile(delta, [2.5, 97.5]).tolist(),
            "nll_delta_percentile95": np.percentile(loss_delta, [2.5, 97.5]).tolist(),
            "descriptive_only_multiple_search_not_corrected": True}
    for q in rows:
        for n, c in controls.items():
            for name, probability in c[q["id"]]["arms"].items():
                if name.startswith("latent_"):
                    assert q["arms"][f"round{n}_"+name] == probability
    local_risk = {name: {
        "samples": len(ds), "min_kernel_mass": min(d["kernel_mass"] for d in ds),
        "min_local_effective_samples": min(d["local_effective_samples"] for d in ds),
        "effective_samples_below_10": sum(d["local_effective_samples"] < 10 for d in ds),
        "prior_fraction_above_half": sum(d["prior_fraction"] > .5 for d in ds)}
        for name, ds in diagnostics.items()}
    assert all(r["samples"] == 258 for r in local_risk.values())
    text = ["# 第125轮共享局部分布的独立比较", "",
            f"264折独立Cholesky投影重建通过，投影最大差异{max_projection_error:.3e}，"
            f"潜在缩放最大差异{max_latent_scale_error:.3e}，标量概率最大差异{max_probability_error:.3e}。"
            f"独立复算{distance_coordinates}个距离坐标与{auxiliary_coordinates}个历史辅助标量。"
            "没有拟合分类器，梯度计数为0。", "",
            "| 方案 | 固定对照 | 命中/258 | 对照命中 | 新增/丢失 | 净变化 | NLL差 | 配对整日95%差值区间 |",
            "|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in comparisons.values():
        lo, hi = r["paired_day_bootstrap"]["accuracy_delta_percentile95_points"]
        text.append(f"| {r['name']} | {r['parent']} | {r['hits']} | {r['parent_hits']} | "
                    f"{r['gain']}/{r['loss']} | {r['net']:+d} | {r['nll_delta']:+.6f} | {lo:+.4f}至{hi:+.4f} |")
    text += ["", "| 局部规格 | 最小核质量 | 最小局部有效样本 | 有效样本<10 | 先验占比>50% |",
             "|---|---:|---:|---:|---:|"]
    for n, r in local_risk.items():
        text.append(f"| {n} | {r['min_kernel_mass']:.6g} | {r['min_local_effective_samples']:.4f} | "
                    f"{r['effective_samples_below_10']} | {r['prior_fraction_above_half']} |")
    text += ["", "全部258目标保留，核质量弱时回到历史先验；风险计数不用于筛样。"
             "主流水线另证258三盘、264目标删除/扰动不变及88同日未来扰动不变。"
             "已多轮查看的队列仍为历史探索，超过65%需168命中；不自动激活或拼接联赛赢家。", ""]
    report.write_text("\n".join(text))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    result = {"status": "PASS_DIAGNOSTIC_ONLY", "full_target_denominator": 258,
              "independent_projection_kernel_refits": fits, "auxiliary_scalar_targets": auxiliary_coordinates,
              "scalar_distance_coordinates": distance_coordinates, "gradient_coordinates": 0,
              "max_projection_error": max_projection_error, "max_probability_error": max_probability_error,
              "max_latent_scale_error": max_latent_scale_error, "local_risk": local_risk,
              "comparisons": comparisons, "source_hashes": hashes, "report_sha256": digest(report),
              "production_activation": False}
    save(output, result)
    assert load(output) == result and digest(report) == result["report_sha256"]
    print("LOCAL_COMPARISON_PASS", local_risk, flush=True)


if __name__ == "__main__":
    execute(ROOT.parent)
