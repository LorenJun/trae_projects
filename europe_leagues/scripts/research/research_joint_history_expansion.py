"""Three-season strictly prior-day compact and opponent-style outcome research."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from catboost import CatBoostClassifier
from scripts.research_change_compact import compact, draw_design
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {"history_linear003": ("linear", .003),
         "history_linear03": ("linear", .03),
         "history_tree2": ("tree", 2), "history_tree4": ("tree", 4)}
WEIGHTS = {"2024": .1, "2025": .25, "2026": 1.}
OUTPUT = "joint_history_expansion_2026-11-02"


def vector(r):
    return compact(r["change_features"])+draw_design(r["change_features"])+r["style_features"]


def fit(past, today, name):
    kind, strength = SPECS[name]
    X, T = np.asarray([vector(r) for r in past]), np.asarray([vector(r) for r in today])
    assert X.shape[1] == T.shape[1] == 119
    assert np.isfinite(X).all() and np.isfinite(T).all()
    w = [WEIGHTS[r["season"]] for r in past]
    y = [r["label"] for r in past]
    if kind == "linear":
        sc = StandardScaler().fit(X, sample_weight=w)
        model = LogisticRegression(C=strength, max_iter=600, random_state=731)
        model.fit(sc.transform(X), y, sample_weight=w)
        p = model.predict_proba(sc.transform(T))
    else:
        model = CatBoostClassifier(iterations=120, depth=strength, learning_rate=.025,
            l2_leaf_reg=30, loss_function="MultiClass", boosting_type="Ordered",
            has_time=True, random_seed=731, thread_count=1, verbose=False,
            allow_writing_files=False, bootstrap_type="No", random_strength=0)
        model.fit(X, y, sample_weight=w)
        p = model.predict_proba(T)
    assert list(model.classes_) == [0, 1, 2]
    return p.tolist()


def sources(work):
    base = work/"complete_chain_oof_2026-11-01"
    return [base/"oof.json", base/"spectral_features.json", base/"raw.json",
            Path(__file__), ROOT/"scripts/research_change_compact.py",
            ROOT/"scripts/research/research_joint_top1_utility.py",
            ROOT/"scripts/research/research_joint_hit_diagnosis.py",
            work/"joint_history_expansion_method_2026-11-02.md"]


def run(work):
    paths = sources(work)
    raw = read(paths[0])
    native = sorted(read(paths[1]), key=lambda r: (r["date"], r["id"]))
    nf = {r["id"]: r for r in native}
    historical = {r["id"]: r for r in read(paths[2])}
    assert len(native) == len(nf) == 3686
    assert all(r["id"] in nf for r in raw)
    dependencies = 0
    for r in native:
        assert len(vector(r)) == 119 and np.isfinite(vector(r)).all()
        ids = r["adjusted_dependency_ids"]+r["style_dependency_ids"]+[
            rid for group in r["process_dependency_ids"] for rid in group]
        for rid in ids:
            h = historical[rid]
            assert h["date"] < r["date"] and h["league"] == r["league"]
            dependencies += 1
    hashes = {str(p): digest(p) for p in paths}
    out = work/OUTPUT
    out.mkdir(exist_ok=True)
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"schema": "three_season_history_expansion_v1",
        "history_rows": len(native), "feature_dimensions": 119,
        "verified_feature_dependency_edges": dependencies,
        "minimum_train": 60, "season_weights": WEIGHTS, "specs": SPECS,
        "logpool_weights": [.25, .5], "selection_window": 120,
        "selection_minimum": 60, "required_hit_gain": 3,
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
        ready = len(past) >= 60 and len({r["label"] for r in past}) == 3
        prior = [r for r in rows if r["date"] < day and
                 r["league"] == league and r["fitted"]][-120:]
        selection = {"ids": [r["id"] for r in prior]}
        choice = "complete_chain"
        if len(prior) >= 60:
            b = stats(prior, "complete_chain")
            m = {n: stats(prior, n) for n in names}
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
            print(day, league, len(rows), "/1433", "history_train", len(past), flush=True)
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
    groups = {}
    for field in ("league", "season", "market_fields_complete"):
        groups[field] = {str(v): {n: stats([r for r in rows if r[field] == v], n)
                                  for n in all_names}
                         for v in sorted({r[field] for r in rows})}
    save(out/"summary.json", {"current": metrics, "all_oof_groups": groups,
        "current_leagues": {v: {n: stats([r for r in targets if r["league"] == v], n)
                               for n in all_names}
                            for v in sorted({r["league"] for r in targets})}})
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"verification.json", {"status": "COMPLETE_PENDING_INDEPENDENT_REFIT",
                                 "rows": 1433, "targets": 258})
    lines = ["# 三季历史扩容研究", "",
        "3686条真实历史特征，119维紧凑变化、平局描述和对手风格。"
        "各联赛逐日扩展训练，排除目标北京日；2024/2025/2026权重0.1/0.25/1。"
        "当前固定258场已观察，属于历史研究，65%需至少168命中。",
        "", "|候选|命中/258|准确率|NLL|Brier|主/平/客命中|新增/丢失|",
        "|---|---:|---:|---:|---:|---|---|"]
    for n, m in metrics.items():
        lines.append(f"|{n}|{m['hits']}|{100*m['hits']/258:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['class_hits']}|{m['gain']}/{m['loss']}|")
    lines += ["", "独立复拟合核验前不视为验收；研究结果不自动激活。",
              "[逐场结果](predictions.json)、[前序依赖](folds.json)、[指纹](source_hashes.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"status.json", {"status": "complete_pending_independent_refit",
                            "current": metrics})
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
