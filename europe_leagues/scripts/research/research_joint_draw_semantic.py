"""Low-dimensional independent draw residual with prior-day OOF only."""
import argparse
import copy
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.preprocessing import StandardScaler
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {f"{mode}_r{r}": (mode, r) for mode in ("NLL", "utility") for r in (.1, .5)}


def design(r, native):
    s = native[r["id"]]["shot_features"]
    # Averaged long-run for/against attempt descriptors (last 26 shot fields).
    avg = s[78:]
    shot = [avg[0]+avg[13], avg[1]+avg[14], avg[2]+avg[15],
            avg[8]+avg[21], avg[9]+avg[22], avg[11]+avg[24],
            abs(s[0]), abs(s[2]), abs(s[8]),
            abs(s[26])+abs(s[39]), abs(s[28])+abs(s[41])]
    p = r["arms"]["market"]
    return shot+[abs(p[0]-p[2]), p[1]]


def objective(beta, X, offset, y, w, mode, ridge):
    z = offset+X@beta
    p = expit(z)
    nll = np.logaddexp(0, z)-y*z
    if mode == "utility":
        q = expit(z/.5)
        success = y*q+(1-y)*(1-q)
        value = -success+.5*nll
        dz = -(2*y-1)*q*(1-q)/.5+.5*(p-y)
    else:
        value, dz = nll, p-y
    penalty = np.r_[.05, np.full(X.shape[1]-1, ridge)]
    return float(w@value+.5*np.sum(penalty*beta*beta)), X.T@(w*dz)+penalty*beta


def fit(past, targets, native, mode, ridge):
    weights = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    sc = StandardScaler().fit([design(r, native) for r in past], sample_weight=weights)
    X = np.c_[np.ones(len(past)), sc.transform([design(r, native) for r in past])]
    T = np.c_[np.ones(len(targets)), sc.transform([design(r, native) for r in targets])]
    y = np.array([r["label"] == 1 for r in past], dtype=float)
    p = np.array([r["arms"]["complete_chain"][1] for r in past])
    offset = np.log(p/(1-p))
    args = X, offset, y, weights/weights.sum(), mode, ridge
    result = minimize(objective, np.zeros(X.shape[1]), args=args, jac=True,
                      method="L-BFGS-B", options={"ftol": 1e-12, "maxiter": 500})
    assert result.success
    base = np.array([r["arms"]["complete_chain"] for r in targets])
    pd = expit(np.log(base[:, 1]/(1-base[:, 1]))+T@result.x)
    ratio = base[:, 0]/(base[:, 0]+base[:, 2])
    ps = np.c_[(1-pd)*ratio, pd, (1-pd)*(1-ratio)].tolist()
    return ps, {"beta": result.x.tolist(), "mean": sc.mean_.tolist(),
                "scale": sc.scale_.tolist()}, args


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    raw = read(source/"oof.json")
    native = {r["id"]: r for r in read(source/"native_features.json")}
    paths = [source/"oof.json", source/"native_features.json", Path(__file__)]
    out = work/"joint_draw_semantic_2026-11-02"
    out.mkdir(exist_ok=True)
    hashes = {str(p): digest(p) for p in paths}
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"schema": "independent_semantic_draw_v1",
         "specs": SPECS, "features": 13, "prior_day_only": True,
         "league_independent": True, "old_weight": .25,
         "home_away_conditional_ratio": "preserved_complete_chain",
         "untouched_holdout": False, "production_activation": False})
    rows = read(out/"predictions.json") if (out/"predictions.json").exists() else []
    folds = read(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    checked = {(f["league"], n) for f in folds for n in f.get("probed", [])}
    for day, league in sorted({(r["date"], r["league"]) for r in raw}):
        if (day, league) in done:
            continue
        past = [r for r in raw if r["league"] == league and r["date"] < day and r["eligible"]]
        today = [r for r in raw if r["league"] == league and r["date"] == day]
        ready = len(past) >= 60 and all(r["eligible"] for r in today)
        fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "target_ids": [r["id"] for r in today], "models": {}, "probed": []}
        arms = {}
        for n, (mode, ridge) in SPECS.items():
            if ready:
                arms[n], model, args = fit(past, today, native, mode, ridge)
                fold["models"][n] = model
                if (league, n) not in checked:
                    beta = np.array(model["beta"])
                    grad = objective(beta, *args)[1]
                    for k in range(len(beta)):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-6
                        lo[k] -= 1e-6
                        assert abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-6-grad[k]) < 1e-6
                    dirty = copy.deepcopy(today)
                    for r in dirty:
                        r.update(label=2, goals=[99, 99], xg=[99., 99.])
                    assert all(design(a, native) == design(b, native)
                               for a, b in zip(today, dirty))
                    checked.add((league, n))
                    fold["probed"].append(n)
            else:
                arms[n] = [r["arms"]["complete_chain"] for r in today]
        for i, r in enumerate(today):
            rows.append({k: r[k] for k in ("id", "date", "league", "season", "label",
                         "reference_target", "market_fields_complete")} |
                        {"arms": {"complete_chain": r["arms"]["complete_chain"],
                                  **{n: p[i] for n, p in arms.items()}}})
        folds.append(fold)
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        if len(rows) % 80 < len(today) or day >= "2026-08-01":
            print(day, league, len(rows), "/1433", flush=True)
    targets = [r for r in rows if r["reference_target"]]
    assert len(rows) == 1433 and len(targets) == 258
    names = ["complete_chain", *SPECS]
    m = {n: stats(targets, n) for n in names}
    save(out/"summary.json", {"current": m})
    save(out/"verification.json", {"status": "PASS_PRIOR_SEMANTIC_DRAW",
         "rows": 1433, "targets": 258, "probed": len(checked)})
    lines = ["# 独立低维平局残差训练", "",
        "13项历史射门对称/差距/近期变化与盘口均衡特征，"
        "学习完整链平局对数几率残差，保留主客条件比例。"
        "五联赛逐日独立训练，仅使用目标北京日期以前的真实OOF。",
        "", "|方案|命中/258|准确率|NLL|Brier|主/平/客命中|",
        "|---|---:|---:|---:|---:|---|"]
    for n, v in m.items():
        lines.append(f"|{n}|{v['hits']}|{100*v['hits']/258:.2f}%|{v['nll']:.6f}|"
                     f"{v['brier']:.6f}|{v['class_hits']}|")
    lines += ["", "已观察历史研究，65%需168/258；不激活生产。",
        "[原始预测](predictions.json)、[训练依赖与参数](folds.json)、"
        "[输入指纹](source_hashes.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    print(m, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
