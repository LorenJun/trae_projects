"""Use all validated native feature history for independent compact outcome models."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from catboost import CatBoostClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import compact, draw_design
from scripts.research.research_joint_top1_utility import read, save, digest
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {"native_linear": ("linear", 0), "native_tree2": ("tree", 2),
         "native_tree4": ("tree", 4)}


def vector(r):
    # Narrow descriptors retain process, opportunity quality and roster continuity.
    return compact(r["change_features"])+draw_design(r["change_features"])+[
        r["shot_features"][k] for k in (0, 1, 2, 8, 11, 13, 14, 15, 21, 24,
                                       26, 28, 39, 41, 78, 79, 80, 86, 91, 92, 93, 99)]+[
        r["roster_features"][k] for k in (1, 3, 4, 10, 15, 16, 18, 19, 25, 46, 48, 49, 55)]


def fit(past, today, name):
    mode, depth = SPECS[name]
    X, T = [vector(r) for r in past], [vector(r) for r in today]
    y = [r["label"] for r in past]
    w = [.25 if r["season"] == "2025" else 1. for r in past]
    if mode == "linear":
        sc = StandardScaler().fit(X, sample_weight=w)
        model = LogisticRegression(C=.003, max_iter=600)
        model.fit(sc.transform(X), y, sample_weight=w)
        p = model.predict_proba(sc.transform(T))
    else:
        model = CatBoostClassifier(iterations=120, depth=depth, learning_rate=.025,
            l2_leaf_reg=30, loss_function="MultiClass", boosting_type="Ordered",
            has_time=True, random_seed=731, thread_count=1, verbose=False,
            allow_writing_files=False, bootstrap_type="No", random_strength=0)
        model.fit(X, y, sample_weight=w)
        p = model.predict_proba(T)
    assert list(model.classes_) == [0, 1, 2]
    return p.tolist()


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    raw = read(source/"oof.json")
    native = sorted(read(source/"native_features.json"), key=lambda r: (r["date"], r["id"]))
    nf = {r["id"]: r for r in native}
    paths = [source/"oof.json", source/"native_features.json", Path(__file__)]
    out = work/"joint_native_expansion_2026-11-02"
    out.mkdir(exist_ok=True)
    hashes = {str(p): digest(p) for p in paths}
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"schema": "all_native_history_expansion_v1",
        "native_rows": len(native), "minimum_train": 60, "old_weight": .25,
        "candidate_specs": SPECS, "fixed_logpool_weights": [.25, .5],
        "same_day_excluded": True, "league_independent": True,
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
        ready = len(past) >= 60 and all(r["id"] in nf for r in today)
        prior = [r for r in rows if r["date"] < day and r["league"] == league and r["fitted"]][-120:]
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
                      "target_ids": [r["id"] for r in today], "selection": selection})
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
            print(day, league, len(rows), "/1433", "native_train", len(past), flush=True)
    assert len(rows) == 1433
    target = [r for r in rows if r["reference_target"]]
    assert len(target) == 258
    metrics = {n: stats(target, n) for n in ("complete_chain", *names, "selected")}
    save(out/"summary.json", {"current": metrics})
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"verification.json", {"status": "COMPLETE_PENDING_INDEPENDENT_REFIT",
                                 "rows": 1433, "targets": 258})
    lines = ["# 完整原生历史扩容训练", "",
        "独立模型使用全部1867条已验证原生历史特征，"
        "训练严格排除目标北京时间当天。独立线性/浅树输出与完整链做固定对数概率融合；"
        "模型选择只用此前真实OOF。完整固定258场，非未观察赛前验收。",
        "", "|模型|命中/258|准确率|NLL|Brier|主/平/客命中|",
        "|---|---:|---:|---:|---:|---|"]
    for n, m in metrics.items():
        lines.append(f"|{n}|{m['hits']}|{100*m['hits']/258:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['class_hits']}|")
    lines += ["", "独立重拟合核验完成前保持研究候选；65%需要168场。",
              "[预测](predictions.json)、[日期折](folds.json)、[输入指纹](source_hashes.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    print(json.dumps(metrics, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
