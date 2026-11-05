"""Prior-day hierarchical draw and decisive-result heads on three-season history."""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.preprocessing import StandardScaler
from scipy.special import softmax
from scripts.research.research_joint_history_expansion import vector, WEIGHTS
from scripts.research_change_compact import draw_design
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {"hierarchical_linear003": ("linear", .003),
         "hierarchical_linear03": ("linear", .03),
         "hierarchical_leaf40": ("tree", 40), "hierarchical_leaf60": ("tree", 60)}
OUTPUT = "joint_hierarchical_history_2026-11-02"


def fit(past, today, name):
    mode, strength = SPECS[name]
    X, T = np.array([vector(r) for r in past]), np.array([vector(r) for r in today])
    D = np.array([draw_design(r["change_features"])+r["style_features"] for r in past])
    DT = np.array([draw_design(r["change_features"])+r["style_features"] for r in today])
    assert X.shape[1] == 119 and D.shape[1] == 61
    assert all(np.isfinite(a).all() for a in (X, T, D, DT))
    y = np.array([r["label"] for r in past])
    w = np.array([WEIGHTS[r["season"]] for r in past])
    decisive = y != 1
    def predict(A, AT, labels, weights):
        if mode == "linear":
            sc = StandardScaler().fit(A, sample_weight=weights)
            model = LogisticRegression(C=strength, max_iter=600, random_state=731)
            model.fit(sc.transform(A), labels, sample_weight=weights)
            p = model.predict_proba(sc.transform(AT))
        else:
            model = HistGradientBoostingClassifier(max_iter=100, max_leaf_nodes=4,
                min_samples_leaf=strength, l2_regularization=30, learning_rate=.025,
                early_stopping=False, random_state=731)
            model.fit(A, labels, sample_weight=weights)
            p = model.predict_proba(AT)
        assert list(model.classes_) == [0, 1]
        return p[:, 1]
    pd = predict(D, DT, (y == 1).astype(int), w)
    pa = predict(X[decisive], T, (y[decisive] == 2).astype(int), w[decisive])
    return np.c_[(1-pd)*(1-pa), pd, (1-pd)*pa].tolist()


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    raw = read(source/"oof.json")
    native = sorted(read(source/"spectral_features.json"), key=lambda r: (r["date"], r["id"]))
    nf = {r["id"]: r for r in native}
    paths = [source/"oof.json", source/"spectral_features.json", Path(__file__),
        ROOT/"scripts/research/research_joint_history_expansion.py",
        ROOT/"scripts/research_change_compact.py",
        ROOT/"scripts/research/research_joint_top1_utility.py",
        ROOT/"scripts/research/research_joint_hit_diagnosis.py",
        work/"joint_hierarchical_history_method_2026-11-02.md"]
    assert len(native) == len(nf) == 3686 and all(r["id"] in nf for r in raw)
    hashes = {str(p): digest(p) for p in paths}
    out = work/OUTPUT
    out.mkdir(exist_ok=True)
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"schema": "hierarchical_three_season_history_v1",
        "specs": SPECS, "season_weights": WEIGHTS, "draw_dimensions": 61,
        "decisive_dimensions": 119, "minimum_train": 60, "logpool_weights": [.25, .5],
        "selection_minimum": 60, "selection_window": 120, "required_net_gain": 3,
        "same_Beijing_day_excluded": True, "league_independent": True,
        "production_activation": False, "untouched_holdout": False})
    rows = read(out/"predictions.json") if (out/"predictions.json").exists() else []
    folds = read(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    names = [n+s for n in SPECS for s in ("", "_blend25", "_blend50")]
    for day, league in sorted({(r["date"], r["league"]) for r in raw}):
        if (day, league) in done:
            continue
        today = [r for r in raw if r["date"] == day and r["league"] == league]
        past = [r for r in native if r["date"] < day and r["league"] == league]
        ready = len(past) >= 60 and {r["label"] for r in past} == {0, 1, 2}
        prior = [r for r in rows if r["date"] < day and
                 r["league"] == league and r["fitted"]][-120:]
        selection = {"ids": [r["id"] for r in prior]}
        choice = "complete_chain"
        if len(prior) >= 60:
            b, m = stats(prior, "complete_chain"), {n: stats(prior, n) for n in names}
            q = [n for n in names if m[n]["hits"] >= b["hits"]+3 and
                 m[n]["nll"] <= b["nll"] and m[n]["brier"] <= b["brier"]]
            if q:
                choice = max(q, key=lambda n: (m[n]["hits"], -m[n]["nll"]))
            selection.update(base=b, metrics=m, qualified=q)
        arms = {}
        for n in SPECS:
            if ready:
                p = fit(past, [nf[r["id"]] for r in today], n)
                arms[n] = p
                for weight, suffix in ((.25, "_blend25"), (.5, "_blend50")):
                    arms[n+suffix] = softmax(
                        (1-weight)*np.log([r["arms"]["complete_chain"] for r in today])+
                        weight*np.log(p), axis=1).tolist()
            else:
                for suffix in ("", "_blend25", "_blend50"):
                    arms[n+suffix] = [r["arms"]["complete_chain"] for r in today]
        folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past],
                      "target_ids": [r["id"] for r in today], "selection": selection,
                      "choice": choice})
        for i, r in enumerate(today):
            a = {"complete_chain": r["arms"]["complete_chain"],
                 **{n: ps[i] for n, ps in arms.items()}}
            a["selected"] = a[choice]
            rows.append({k: r[k] for k in ("id", "date", "league", "season", "label",
                 "reference_target", "market_fields_complete")} |
                {"arms": a, "choice": choice, "fitted": ready})
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"status.json", {"status": "running", "rows": len(rows), "date": day})
        if len(rows) % 80 < len(today) or day >= "2026-08-01":
            print(day, league, len(rows), "/1433", "hierarchical_train", len(past), flush=True)
    assert len(rows) == len({r["id"] for r in rows}) == 1433
    targets = [r for r in rows if r["reference_target"]]
    assert len(targets) == 258
    all_names = ["complete_chain", *names, "selected"]
    metrics = {n: stats(targets, n) for n in all_names}
    for n, m in metrics.items():
        m["gain"] = int(sum(np.argmax(r["arms"][n]) == r["label"] and
                           np.argmax(r["arms"]["complete_chain"]) != r["label"] for r in targets))
        m["loss"] = int(sum(np.argmax(r["arms"][n]) != r["label"] and
                           np.argmax(r["arms"]["complete_chain"]) == r["label"] for r in targets))
    save(out/"summary.json", {"current": metrics, "by_league": {
        v: {n: stats([r for r in targets if r["league"] == v], n) for n in all_names}
        for v in sorted({r["league"] for r in targets})}})
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"verification.json", {"status": "COMPLETE_PENDING_INDEPENDENT_REFIT",
                                 "rows": 1433, "targets": 258})
    lines = ["# 平局与主客方向分层训练", "",
        "平局头61维、非平局方向头119维，三季3686条历史逐日拟合。"
        "当前258场已观察历史研究，65%需168命中，不自动上线。",
        "", "|候选|命中/258|准确率|NLL|Brier|主/平/客命中|新增/丢失|",
        "|---|---:|---:|---:|---:|---|---|"]
    for n, m in metrics.items():
        lines.append(f"|{n}|{m['hits']}|{100*m['hits']/258:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['class_hits']}|{m['gain']}/{m['loss']}|")
    lines += ["", "独立重拟合核验前不视为验收。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"status.json", {"status": "complete_pending_independent_refit", "current": metrics})
    print(metrics, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
