"""Train-window-only feature compression for joint NLL and Top1 utility."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.decomposition import PCA
from sklearn.preprocessing import StandardScaler
from scripts.research.research_joint_top1_utility import design, read, save, digest, loss
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {f"{mode}_pc{k}": (mode, k) for mode in ("NLL", "utility") for k in (8, 16)}


def objective(beta, X, offset, y, w, mode):
    if mode == "utility":
        return loss(beta, X, offset, y, w, .3, .3)
    b = beta.reshape(X.shape[1], 3)
    z = offset+X@b
    p = softmax(z, axis=1)
    penalty = np.r_[.05, np.full(X.shape[1]-1, .3)]
    return float(w@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])+
                 .5*np.sum(penalty[:, None]*b*b)), (
        X.T@(w[:, None]*(p-np.eye(3)[y]))+penalty[:, None]*b).ravel()


def fit(past, today, native, mode, width):
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    sc = StandardScaler().fit([design(r, native) for r in past], sample_weight=w)
    old = sc.transform([design(r, native) for r in past])
    pca = PCA(n_components=width, svd_solver="full").fit(old)
    pcsc = StandardScaler().fit(pca.transform(old), sample_weight=w)
    X = np.c_[np.ones(len(past)), pcsc.transform(pca.transform(old))]
    T = np.c_[np.ones(len(today)), pcsc.transform(
        pca.transform(sc.transform([design(r, native) for r in today])))]
    offset = np.log([r["arms"]["complete_chain"] for r in past])
    y = np.array([r["label"] for r in past])
    args = X, offset, y, w/w.sum(), mode
    result = minimize(objective, np.zeros(X.shape[1]*3), args=args, jac=True,
                      method="L-BFGS-B", options={"maxiter": 500, "ftol": 1e-12})
    assert result.success
    beta = result.x.reshape(-1, 3)
    p = softmax(np.log([r["arms"]["complete_chain"] for r in today])+T@beta, axis=1)
    model = {"mean": sc.mean_.tolist(), "scale": sc.scale_.tolist(),
             "pca_mean": pca.mean_.tolist(), "components": pca.components_.tolist(),
             "pc_mean": pcsc.mean_.tolist(), "pc_scale": pcsc.scale_.tolist(),
             "beta": beta.tolist(), "mode": mode,
             "explained_variance": float(pca.explained_variance_ratio_.sum())}
    return p.tolist(), model, args


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    raw = read(source/"oof.json")
    native = {r["id"]: r for r in read(source/"native_features.json")}
    out = work/"joint_reduced_utility_2026-11-02"
    out.mkdir(exist_ok=True)
    paths = [source/"oof.json", source/"native_features.json", Path(__file__),
             ROOT/"scripts/research/research_joint_top1_utility.py"]
    hashes = {str(p): digest(p) for p in paths}
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"specs": SPECS, "ridge": .3, "utility_temperature": .3,
         "old_weight": .25, "minimum_train": 60, "PCA_fit": "prior_training_only",
         "same_day_excluded": True, "league_independent": True,
         "target_denominator": 258, "required_hits": 168,
         "production_activation": False, "untouched_holdout": False})
    rows = read(out/"predictions.json") if (out/"predictions.json").exists() else []
    folds = read(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    probed = {(f["league"], n) for f in folds for n in f.get("probed", [])}
    for day, league in sorted({(r["date"], r["league"]) for r in raw}):
        if (day, league) in done:
            continue
        today = [r for r in raw if r["date"] == day and r["league"] == league]
        past = [r for r in raw if r["date"] < day and r["league"] == league and r["eligible"]]
        prior = [r for r in rows if r["date"] < day and r["league"] == league and r["fitted"]][-120:]
        ready = len(past) >= 60 and all(r["eligible"] for r in today)
        choice = "complete_chain"
        selection = {"ids": [r["id"] for r in prior]}
        if len(prior) >= 60:
            m = {n: stats(prior, n) for n in SPECS}
            b = stats(prior, "complete_chain")
            qualified = [n for n, v in m.items() if v["hits"] >= b["hits"]+3
                         and v["nll"] <= b["nll"] and v["brier"] <= b["brier"]]
            if qualified:
                choice = max(qualified, key=lambda n: (m[n]["hits"], -m[n]["nll"]))
            selection.update(metrics=m, base=b, qualified=qualified)
        fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "target_ids": [r["id"] for r in today], "models": {},
                "selection": selection, "choice": choice, "probed": []}
        arms = {}
        for n, (mode, width) in SPECS.items():
            if ready:
                arms[n], model, args = fit(past, today, native, mode, width)
                fold["models"][n] = model
                if (league, n) not in probed:
                    beta = np.array(model["beta"]).ravel()
                    gradient = objective(beta, *args)[1]
                    for k in range(len(beta)):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-6
                        lo[k] -= 1e-6
                        assert abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-6-gradient[k]) < 1e-6
                    probed.add((league, n))
                    fold["probed"].append(n)
            else:
                arms[n] = [r["arms"]["complete_chain"] for r in today]
        for i, r in enumerate(today):
            a = {"complete_chain": r["arms"]["complete_chain"],
                 **{n: p[i] for n, p in arms.items()}}
            a["selected"] = a[choice]
            rows.append({k: r[k] for k in ("id", "date", "league", "season", "label",
                 "reference_target", "market_fields_complete")} |
                {"fitted": ready, "choice": choice, "arms": a})
        folds.append(fold)
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"status.json", {"status": "running", "rows": len(rows), "date": day})
        if len(rows) % 80 < len(today) or day >= "2026-08-01":
            print(day, league, len(rows), "/1433", flush=True)
    assert len(rows) == 1433
    index = {r["id"]: r for r in raw}
    for f in folds:
        for rid in f["training_ids"]+f["selection"]["ids"]:
            assert index[rid]["date"] < f["date"] and index[rid]["league"] == f["league"]
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    names = ["complete_chain", *SPECS, "selected"]
    measured = {n: stats(targets, n) for n in names}
    for n, m in measured.items():
        m["gain"] = sum(np.argmax(r["arms"][n]) == r["label"] and
                       np.argmax(r["arms"]["complete_chain"]) != r["label"] for r in targets)
        m["loss"] = sum(np.argmax(r["arms"][n]) != r["label"] and
                       np.argmax(r["arms"]["complete_chain"]) == r["label"] for r in targets)
        m["gain"], m["loss"] = int(m["gain"]), int(m["loss"])
    save(out/"summary.json", {"current": measured,
         "by_league": {l: {n: stats([r for r in targets if r["league"] == l], n)
                           for n in names} for l in sorted({r["league"] for r in targets})}})
    lines = ["# 前序窗口压缩联合训练", "",
        "201维真实历史输入仅在每个此前训练窗口拟合PCA，压缩到8/16维。"
        "NLL与效用损失分别固定正则0.3。没有目标当日标签或全量PCA。"
        "五联赛独立重拟合，选择器只看前序120条真实OOF。",
        "", "|模型|命中/258|准确率|NLL|Brier|主/平/客命中|新增/丢失|",
        "|---|---:|---:|---:|---:|---|---|"]
    for n, m in measured.items():
        lines.append(f"|{n}|{m['hits']}|{m['hits']/258*100:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['class_hits']}|{m['gain']}/{m['loss']}|")
    lines += ["", "已观察历史研究，非未触碰验收；不激活生产。65%需168/258。",
        "[逐场结果](predictions.json)、[日期依赖与模型参数](folds.json)、"
        "[输入与源码指纹](source_hashes.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"verification.json", {"status": "PASS_PRIOR_ONLY_REDUCED",
         "rows": 1433, "targets": 258, "model_gradient_probes": len(probed),
         "source_hashes": hashes})
    save(out/"status.json", {"status": "complete", "current": measured})
    print(json.dumps(measured, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    run(parser.parse_args().work.resolve())
