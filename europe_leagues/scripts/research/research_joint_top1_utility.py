"""Prior-day joint OOF optimization of smooth Top1 utility with an NLL anchor."""
import argparse
import copy
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import draw_design
from scripts.research.research_joint_hit_diagnosis import stats

SPECS = {f"utility_t{t}_r{r}": (t, r)
         for t in (.3, .7) for r in (.03, .3)}
COMPONENTS = ("market", "style", "shots", "roster", "compact", "graph",
              "spectral_df10", "spectral_df30")
POLICY = {
    "schema": "joint_top1_utility_v1", "fixed_candidate_specs": SPECS,
    "utility": "negative_softmax_true_class_at_temperature_plus_0.2_NLL",
    "base_offset": "complete_chain_real_prior_day_OOF",
    "features": "component_logratios_draw_symmetric_shot_roster",
    "minimum_training": 60, "old_season_weight": .25,
    "league_independent": True, "same_Beijing_day_exclusive": True,
    "selection": "prior_120_candidate_OOF_min60_netgain3_NLL_Brier_not_worse",
    "candidate_search_uses_current_labels": False,
    "target_rows": 258, "required_hits_for_65_percent": 168,
    "observed_historical_research": True, "untouched_holdout": False,
    "production_activation": False,
}


def read(p):
    return json.loads(p.read_text())


def save(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2)+"\n")


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def design(r, native):
    base = np.array(r["arms"]["complete_chain"])
    result = []
    for n in COMPONENTS:
        delta = np.log(np.array(r["arms"][n])/base)
        result.extend((delta[0]-delta[2], delta[1]-delta[2]))
    result.extend(draw_design(r["change_features"]))
    result.extend(native[r["id"]]["shot_features"])
    result.extend(native[r["id"]]["roster_features"])
    return result


def loss(flat, X, offset, y, w, temp, ridge):
    b = flat.reshape(X.shape[1], 3)
    z = offset+X@b
    p, q = softmax(z, axis=1), softmax(z/temp, axis=1)
    truth = np.eye(3)[y]
    success = q[np.arange(len(y)), y]
    dz = (q-truth)*success[:, None]/temp+.2*(p-truth)
    penalty = np.r_[.05, np.full(X.shape[1]-1, ridge)]
    value = w@(-success+.2*(logsumexp(z, axis=1)-z[np.arange(len(y)), y]))
    return float(value+.5*np.sum(penalty[:, None]*b*b)), (
        X.T@(w[:, None]*dz)+penalty[:, None]*b).ravel()


def train(rows, native, name):
    w = np.array([.25 if r["season"] == "2025" else 1. for r in rows])
    sc = StandardScaler().fit([design(r, native) for r in rows], sample_weight=w)
    X = np.c_[np.ones(len(rows)), sc.transform([design(r, native) for r in rows])]
    offset = np.log([r["arms"]["complete_chain"] for r in rows])
    y = np.array([r["label"] for r in rows])
    args = (X, offset, y, w/w.sum(), *SPECS[name])
    result = minimize(loss, np.zeros(X.shape[1]*3), args=args, jac=True,
                      method="L-BFGS-B", options={"maxiter": 500, "ftol": 1e-11})
    assert result.success, result.message
    b = result.x.reshape(-1, 3)
    model = {"beta": b.tolist(), "mean": sc.mean_.tolist(),
             "scale": sc.scale_.tolist(), "iterations": result.nit,
             "objective": float(result.fun)}
    return model, args


def predict(model, rows, native):
    X = (np.array([design(r, native) for r in rows])-model["mean"])/model["scale"]
    X = np.c_[np.ones(len(rows)), X]
    z = np.log([r["arms"]["complete_chain"] for r in rows])+X@np.array(model["beta"])
    return softmax(z, axis=1).tolist()


def select(previous):
    previous = sorted(previous, key=lambda r: (r["date"], r["id"]))[-120:]
    if len(previous) < 60:
        return "complete_chain", {"n": len(previous)}
    base = stats(previous, "complete_chain")
    measured = {n: stats(previous, n) for n in SPECS}
    qualified = [n for n, m in measured.items()
                 if m["hits"] >= base["hits"]+3 and m["nll"] <= base["nll"]
                 and m["brier"] <= base["brier"]]
    chosen = max(qualified, key=lambda n: (measured[n]["hits"], -measured[n]["nll"])) if qualified else "complete_chain"
    return chosen, {"n": len(previous), "ids": [r["id"] for r in previous],
                    "base": base, "metrics": measured, "qualified": qualified}


def report(out, rows):
    targets = [r for r in rows if r["reference_target"]]
    names = ["complete_chain", *SPECS, "selected"]
    measured = {n: stats(targets, n) for n in names}
    if len(targets) == 258:
        for n, m in measured.items():
            good = np.array([np.argmax(r["arms"][n]) == r["label"] for r in targets])
            base = np.array([np.argmax(r["arms"]["complete_chain"]) == r["label"]
                             for r in targets])
            m.update(gain=int((good & ~base).sum()), loss=int((base & ~good).sum()))
    save(out/"summary.json", {"current": measured, "rows": len(rows),
        "by_league": {l: {n: stats([r for r in targets if r["league"] == l], n)
                          for n in names} for l in sorted({r["league"] for r in targets})}})
    lines = ["# Top1效用联合训练：逐日OOF结果", "",
        "固定四候选直接优化平滑Top1成功效用，并保留0.2倍NLL锚定。"
        "以重构完整链真实OOF为基底，使用分量相对对数概率、独立平局对称特征、"
        "历史射门与阵容特征。每个联赛独立重拟合，训练和选择均排除目标北京日。",
        f"当前已完成{len(rows)}/1433行，目标样本{len(targets)}/258行。"
        "65%需要至少168/258；部分批次不得宣称达标。",
        "", "|方案|命中|准确率|NLL|Brier|主/平/客命中|新增/丢失|",
        "|---|---:|---:|---:|---:|---|---|"]
    for n, m in measured.items():
        if m["n"]:
            lines.append(f"|{n}|{m['hits']}/{m['n']}|{100*m['hits']/m['n']:.2f}%|"
                f"{m['nll']:.6f}|{m['brier']:.6f}|{m['class_hits']}|"
                f"{m.get('gain','待完整')}/{m.get('loss','待完整')}|")
    lines += ["", "这些258场已经观察，不是独立赛前验收；"
        "新损失目标可能改善排名同时恶化概率质量，两者必须同时报告。"
        "选择器只能消费此前候选OOF，不能根据本表事后挑联赛或改规则。"
        "本轮不替换生产模型。",
        "", "来源：[真实完整链OOF](../complete_chain_oof_2026-11-01/oof.json)、"
        "[历史原生特征](../complete_chain_oof_2026-11-01/native_features.json)、"
        "[输入指纹](source_hashes.json)、[逐行结果](predictions.json)、"
        "[日期折与选择依据](folds.json)。"]
    (out/"report.md").write_text("\n".join(lines)+"\n")
    return measured


def run(work):
    source = work/"complete_chain_oof_2026-11-01"
    paths = [source/"oof.json", source/"native_features.json",
             source/"final_verification.json", Path(__file__)]
    assert read(paths[2])["status"] == "PASS_RESEARCH_READBACK"
    raw = read(paths[0])
    native = {r["id"]: r for r in read(paths[1])}
    assert len(raw) == 1433 and all(r["id"] in native for r in raw if r["eligible"])
    out = work/"joint_top1_utility_2026-11-02"
    out.mkdir(exist_ok=True)
    hashes = {str(p): digest(p) for p in paths}
    if (out/"source_hashes.json").exists():
        assert hashes == read(out/"source_hashes.json")
    save(out/"source_hashes.json", hashes)
    save(out/"policy.json", POLICY)
    rows = read(out/"predictions.json") if (out/"predictions.json").exists() else []
    folds = read(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    checked = {(f["league"], n) for f in folds for n in f.get("probed", [])}
    for day, league in sorted({(r["date"], r["league"]) for r in raw}):
        if (day, league) in done:
            continue
        today = [r for r in raw if r["date"] == day and r["league"] == league]
        past = [r for r in raw if r["date"] < day and r["league"] == league and r["eligible"]]
        prior = [r for r in rows if r["date"] < day and r["league"] == league and r["fitted"]]
        ready = len(past) >= 60 and all(r["eligible"] for r in today)
        choice, selection = select(prior)
        fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                "targets": [r["id"] for r in today], "fitted": ready,
                "selection": selection, "choice": choice, "probed": []}
        arms = {}
        for name in SPECS:
            if ready:
                model, args = train(past, native, name)
                arms[name] = predict(model, today, native)
                if (league, name) not in checked:
                    changed = copy.deepcopy(today)
                    for r in changed:
                        r.update(label=(r["label"]+1)%3, goals=[999, 999],
                                 xg=[999., 999.], process_statistics=[[999.]*8]*2)
                    assert arms[name] == predict(model, changed, native)
                    beta = np.array(model["beta"]).ravel()
                    _, gradient = loss(beta, *args)
                    for k in (0, len(beta)//2, len(beta)-1):
                        hi, lo = beta.copy(), beta.copy()
                        hi[k] += 1e-5
                        lo[k] -= 1e-5
                        assert abs((loss(hi, *args)[0]-loss(lo, *args)[0])/2e-5-gradient[k]) < 1e-6
                    checked.add((league, name))
                    fold["probed"].append(name)
                fold.setdefault("models", {})[name] = model
            else:
                arms[name] = [r["arms"]["complete_chain"] for r in today]
        for i, r in enumerate(today):
            a = {"complete_chain": r["arms"]["complete_chain"],
                 **{n: p[i] for n, p in arms.items()}}
            a["selected"] = a[choice]
            assert all(min(p) > 0 and abs(sum(p)-1) < 1e-10 for p in a.values())
            rows.append({k: r[k] for k in ("id", "date", "league", "season", "label",
                         "reference_target", "market_fields_complete")} |
                        {"arms": a, "choice": choice, "fitted": ready})
        folds.append(fold)
        save(out/"predictions.json", rows)
        save(out/"folds.json", folds)
        save(out/"status.json", {"status": "running", "rows": len(rows),
                                "expected_rows": 1433, "date": day, "league": league})
        if len(rows) % 40 < len(today) or day >= "2026-08-01":
            report(out, rows)
            print(day, league, len(rows), "/1433", flush=True)
    assert len(rows) == 1433 and len({r["id"] for r in rows}) == 1433
    index = {r["id"]: r for r in raw}
    for f in folds:
        for rid in f["training_ids"]+f["selection"].get("ids", []):
            assert index[rid]["date"] < f["date"] and index[rid]["league"] == f["league"]
    measured = report(out, rows)
    assert hashes == {str(p): digest(p) for p in paths}
    save(out/"verification.json", {"status": "PASS_PRIOR_DAY_UTILITY",
         "rows": 1433, "targets": 258, "folds": len(folds),
         "gradient_and_pollution_model_probes": len(checked),
         "target_reached": measured["selected"]["hits"] >= 168,
         "source_hashes": hashes})
    save(out/"status.json", {"status": "complete", "rows": 1433,
                            "current": measured})
    print(json.dumps(measured, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, default=ROOT.parent)
    run(parser.parse_args().work.resolve())
