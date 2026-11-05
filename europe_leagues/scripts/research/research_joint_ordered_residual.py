"""Shallow ordered boosting from complete-chain prior OOF log-probabilities."""
import argparse
import copy
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import softmax
from catboost import CatBoostClassifier, Pool
from scripts.research.research_joint_top1_utility import design, read, save, digest
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {f"ordered_d{d}_l2{l2}": (d, l2) for d in (2, 4) for l2 in (15, 50)}


def fit(past, today, native, depth, ridge):
    X = np.array([design(r, native) for r in past])
    T = np.array([design(r, native) for r in today])
    offset = np.log([r["arms"]["complete_chain"] for r in past])
    target_offset = np.log([r["arms"]["complete_chain"] for r in today])
    model = CatBoostClassifier(iterations=120, depth=depth, learning_rate=.025,
        l2_leaf_reg=ridge, loss_function="MultiClass", boosting_type="Ordered",
        has_time=True, random_seed=731, thread_count=1, verbose=False,
        allow_writing_files=False, bootstrap_type="No", random_strength=0)
    pool = Pool(X, label=[r["label"] for r in past],
                weight=[.25 if r["season"] == "2025" else 1. for r in past],
                baseline=offset)
    model.fit(pool)
    correction = np.asarray(model.predict(T, prediction_type="RawFormulaVal"))
    # Explicitly confirm held-out baseline handling instead of assuming it.
    with_baseline = np.asarray(model.predict(Pool(T, baseline=target_offset),
                                            prediction_type="RawFormulaVal"))
    # CatBoost Pool stores baseline entries as float32; compare that representation.
    np.testing.assert_allclose(with_baseline, correction+target_offset.astype(np.float32),
                               atol=1e-12, rtol=0)
    return softmax(target_offset+correction, axis=1).tolist(), correction, model


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    raw = read(source/"oof.json")
    native = {r["id"]: r for r in read(source/"native_features.json")}
    paths = [source/"oof.json", source/"native_features.json", Path(__file__),
             ROOT/"scripts/research/research_joint_top1_utility.py"]
    out = work/"joint_ordered_residual_2026-11-02"
    out.mkdir(exist_ok=True)
    hashes = {str(p): digest(p) for p in paths}
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", {"schema": "full_chain_ordered_residual_v1",
        "specs": SPECS, "iterations": 120, "learning_rate": .025,
        "ordered_has_time": True, "minimum_prior_rows": 120,
        "prior_Beijing_day_only": True, "league_independent": True,
        "old_weight": .25, "production_activation": False, "untouched_holdout": False})
    rows = read(out/"predictions.json") if (out/"predictions.json").exists() else []
    folds = read(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    checked = {(f["league"], n) for f in folds for n in f.get("probed", [])}
    names = [n+suffix for n in SPECS for suffix in ("", "_half")]
    for day, league in sorted({(r["date"], r["league"]) for r in raw}):
        if (day, league) in done:
            continue
        today = [r for r in raw if r["date"] == day and r["league"] == league]
        past = [r for r in raw if r["date"] < day and r["league"] == league and r["eligible"]]
        prior = [r for r in rows if r["date"] < day and r["league"] == league and r["fitted"]][-120:]
        ready = len(past) >= 120 and all(r["eligible"] for r in today)
        choice = "complete_chain"
        selection = {"ids": [r["id"] for r in prior]}
        if len(prior) >= 60:
            measured = {n: stats(prior, n) for n in names}
            base = stats(prior, "complete_chain")
            qualified = [n for n, m in measured.items() if m["hits"] >= base["hits"]+3
                         and m["nll"] <= base["nll"] and m["brier"] <= base["brier"]]
            if qualified:
                choice = max(qualified, key=lambda n: (measured[n]["hits"], -measured[n]["nll"]))
            selection.update(metrics=measured, base=base, qualified=qualified)
        fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "target_ids": [r["id"] for r in today], "selection": selection,
                "choice": choice, "probed": [], "models": {}}
        arms = {}
        for n, (depth, ridge) in SPECS.items():
            if ready:
                arms[n], correction, model = fit(past, today, native, depth, ridge)
                arms[n+"_half"] = softmax(
                    np.log([r["arms"]["complete_chain"] for r in today])+
                    .5*correction, axis=1).tolist()
                if (league, n) not in checked:
                    dirty = copy.deepcopy(today)
                    for r in dirty:
                        r.update(label=2, goals=[99, 98], xg=[99., 98.],
                                 process_statistics=[[99.]*8]*2)
                    np.testing.assert_array_equal(
                        [design(r, native) for r in today], [design(r, native) for r in dirty])
                    scalar = []
                    for r, delta in zip(today, correction):
                        z = [np.log(r["arms"]["complete_chain"][k])+delta[k] for k in range(3)]
                        ex = [float(np.exp(v-max(z))) for v in z]
                        scalar.append([v/sum(ex) for v in ex])
                    np.testing.assert_allclose(arms[n], scalar, atol=1e-12)
                    checked.add((league, n))
                    fold["probed"].append(n)
                # Preserve latest model per league, alongside per-fold outputs and dependencies.
                filename = f"{league}_{n}.cbm"
                model.save_model(str(out/filename))
                fold["models"][n] = {"correction": correction.tolist(),
                                    "latest_model_path": filename}
            else:
                arms[n] = arms[n+"_half"] = [r["arms"]["complete_chain"] for r in today]
        for i, r in enumerate(today):
            a = {"complete_chain": r["arms"]["complete_chain"],
                 **{n: p[i] for n, p in arms.items()}}
            a["selected"] = a[choice]
            rows.append({k: r[k] for k in ("id", "date", "league", "season", "label",
                         "reference_target", "market_fields_complete")} |
                        {"arms": a, "fitted": ready, "choice": choice})
        folds.append(fold)
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"status.json", {"status": "running", "rows": len(rows), "date": day})
        if len(rows) % 80 < len(today) or day >= "2026-08-01":
            print(day, league, len(rows), "/1433", flush=True)
    targets = [r for r in rows if r["reference_target"]]
    assert len(rows) == 1433 and len(targets) == 258
    index = {r["id"]: r for r in raw}
    for f in folds:
        for rid in f["training_ids"]+f["selection"]["ids"]:
            assert index[rid]["date"] < f["date"] and index[rid]["league"] == f["league"]
    measured = {n: stats(targets, n) for n in ("complete_chain", *names, "selected")}
    for n, m in measured.items():
        m["gain"] = int(sum(np.argmax(r["arms"][n]) == r["label"] and
                           np.argmax(r["arms"]["complete_chain"]) != r["label"] for r in targets))
        m["loss"] = int(sum(np.argmax(r["arms"][n]) != r["label"] and
                           np.argmax(r["arms"]["complete_chain"]) == r["label"] for r in targets))
    save(out/"summary.json", {"current": measured})
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"verification.json", {"status": "PASS_ORDERED_RESIDUAL",
        "rows": 1433, "targets": 258, "model_probes": len(checked),
        "required_hits": 168, "reached": measured["selected"]["hits"] >= 168})
    lines = ["# 完整链概率起点的浅树残差训练", "",
        "固定Ordered CatBoost四配置，基于此前真实完整链OOF对数概率，"
        "学习201维历史变化输入的非线性修正；同时保留半幅修正。"
        "每日期每联赛重新拟合，至少120行，前序选择器只消费此前OOF。",
        "", "|模型|命中/258|准确率|NLL|Brier|主/平/客命中|新增/丢失|",
        "|---|---:|---:|---:|---:|---|---|"]
    for n, m in measured.items():
        lines.append(f"|{n}|{m['hits']}|{100*m['hits']/258:.2f}%|{m['nll']:.6f}|"
                     f"{m['brier']:.6f}|{m['class_hits']}|{m['gain']}/{m['loss']}|")
    lines += ["", "历史研究队列已观察，不自动激活生产；65%需168/258。",
        "[结果](predictions.json)、[依赖与修正](folds.json)、[源码指纹](source_hashes.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    save(out/"status.json", {"status": "complete", "current": measured})
    print(json.dumps(measured, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
