"""在实际 round94 逐场概率上学习联赛内、更早日期的有界二阶段残差。"""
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
from scipy.special import expit

POLICY = {
    "baseline": "actual_round94_best_from_round139_preserved_predictions",
    "denominator": 258, "training": "earlier_current_targets_only_same_league",
    "same_beijing_day_exclusive": True, "old_market_transfer": False,
    "heads": ["draw", "home_given_not_draw"], "minimum_rows": 12,
    "minimum_binary_classes": 2, "ridge": {"residual03": .3, "residual3": 3.},
    "intercept_penalty": .1, "prior_effective_rows": 40,
    "maximum_logit_correction": .35,
    "prior_gate": "at_least_20_earlier_predictions_gain_gt_loss_and_NLL_not_worse",
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "production_activation": False,
}


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")


def design(r, head):
    b, p, x = np.array(r["baseline"]), np.array(r["recent_poisson"]), r["change_features"]
    if head == "draw":
        return [abs(np.log(b[0]/b[2])), b[1], p[1],
                abs(np.log(p[0]/p[2])), x[51], x[55], abs(x[50]),
                abs(x[54]), x[68]+x[92], x[69]+x[93]]
    return [np.log(b[0]/b[2]), np.log(p[0]/p[2]), x[50], x[54],
            x[56], x[57], x[108], x[109], x[116], x[117]]


def offset(r, head):
    b = r["baseline"]
    return float(np.log(b[1]/(1-b[1])) if head == "draw" else np.log(b[0]/b[2]))


def objective(beta, X, y, offsets, penalty):
    z = offsets+X@beta
    return (float(np.mean(np.logaddexp(0, z)-y*z)+.5*np.sum(penalty*beta**2)),
            X.T@(expit(z)-y)/len(y)+penalty*beta)


def fit(past, head, ridge):
    rows = [r for r in past if head == "draw" or r["label"] != 1]
    y = np.array([r["label"] == (1 if head == "draw" else 0) for r in rows], float)
    if len(rows) < POLICY["minimum_rows"] or len(set(y)) < 2:
        return None, None
    a = np.array([design(r, head) for r in rows])
    mean, scale = a.mean(axis=0), a.std(axis=0)
    scale[scale < 1e-12] = 1.
    X = np.c_[np.ones(len(rows)), (a-mean)/scale]
    offsets = np.array([offset(r, head) for r in rows])
    penalty = np.r_[POLICY["intercept_penalty"], np.full(a.shape[1], ridge)]
    args = X, y, offsets, penalty
    result = minimize(objective, np.zeros(X.shape[1]), args=args, jac=True,
                      method="L-BFGS-B", options={"gtol": 1e-9, "ftol": 1e-13, "maxiter": 400})
    assert result.success, result.message
    model = {"mean": mean.tolist(), "scale": scale.tolist(), "beta": result.x.tolist(),
             "training_ids": [r["id"] for r in rows], "n": len(rows)}
    return model, args


def predict(models, r):
    values = []
    for head in POLICY["heads"]:
        m = models[head]
        delta = 0.
        if m:
            x = np.r_[1., (np.array(design(r, head))-m["mean"])/m["scale"]]
            delta = np.clip(x@np.array(m["beta"])*m["n"]/(m["n"]+40), -.35, .35)
        values.append(float(expit(offset(r, head)+delta)))
    d, h = values
    return [(1-d)*h, d, (1-d)*(1-h)]


def stats(rows, arm):
    p = np.array([r["arms"][arm] for r in rows])
    y = np.array([r["label"] for r in rows])
    top = p.argmax(axis=1)
    confusion = [[int(np.sum((y == i)&(top == j))) for j in range(3)] for i in range(3)]
    return {"n": len(rows), "hits": int(np.sum(top == y)),
            "accuracy": float(np.mean(top == y)),
            "nll": float(-np.log(p[np.arange(len(y)), y]).mean()),
            "brier": float(np.sum((p-np.eye(3)[y])**2, axis=1).mean()),
            "mean_probabilities": p.mean(axis=0).tolist(),
            "confusion": confusion, "draw_hits": confusion[1][1],
            "draw_missed": sum(confusion[1])-confusion[1][1],
            "draw_false_alarms": confusion[0][1]+confusion[2][1]}


def changes(rows, arm):
    base = [np.argmax(r["arms"]["round94_best"]) == r["label"] for r in rows]
    candidate = [np.argmax(r["arms"][arm]) == r["label"] for r in rows]
    return {"gained_ids": [r["id"] for r, b, c in zip(rows, base, candidate) if c and not b],
            "lost_ids": [r["id"] for r, b, c in zip(rows, base, candidate) if b and not c]}


def execute(source, output, verify=False):
    paths = [source/"features.json", source/"predictions.json", Path(__file__)]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    raw = json.loads(paths[0].read_text())
    original = json.loads(paths[1].read_text())
    fi = {r["id"]: r for r in raw}
    data = []
    for r in original:
        f = fi[r["id"]]
        assert all(r[k] == f[k] for k in ("id", "date", "league", "label", "goals"))
        data.append({**f, "baseline": r["arms"]["round94_best"]})
    assert len(data) == len({r["id"] for r in data}) == 258
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert POLICY == json.loads((output/"policy.json").read_text())
        saved = json.loads((output/"predictions.json").read_text())
        saved_folds = json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    checks = {"target_mutation": 0, "gradient_coordinates": 0, "maximum_gradient_error": 0.,
              "folds": 0, "model_refits": 0, "prior_gates": 0}
    probes = set()
    for day in sorted({r["date"] for r in data}):
        for league in sorted({r["league"] for r in data if r["date"] == day}):
            past = [r for r in data if r["date"] < day and r["league"] == league]
            targets = [r for r in data if r["date"] == day and r["league"] == league]
            prior_predictions = [r for r in rows if r["date"] < day and r["league"] == league]
            fold = {"date": day, "league": league, "training_ids": [r["id"] for r in past],
                    "target_ids": [r["id"] for r in targets], "models": {}, "gates": {}}
            results = {}
            for name, ridge in POLICY["ridge"].items():
                models = {}
                for head in POLICY["heads"]:
                    m, args = fit(past, head, ridge)
                    models[head] = m
                    checks["model_refits"] += int(m is not None)
                    if verify and args is not None and (league, head, name) not in probes:
                        beta = np.random.default_rng(731).normal(0, .02, 11)
                        _, grad = objective(beta, *args)
                        for k in range(len(beta)):
                            hi, lo = beta.copy(), beta.copy()
                            hi[k] += 1e-5
                            lo[k] -= 1e-5
                            error = abs((objective(hi, *args)[0]-objective(lo, *args)[0])/2e-5-grad[k])
                            assert error < 1e-6
                            checks["maximum_gradient_error"] = max(checks["maximum_gradient_error"], error)
                            checks["gradient_coordinates"] += 1
                        probes.add((league, head, name))
                fold["models"][name] = models
                gate = False
                if len(prior_predictions) >= 20:
                    b, c = stats(prior_predictions, "round94_best"), stats(prior_predictions, name)
                    gate = c["hits"] > b["hits"] and c["nll"] <= b["nll"]
                fold["gates"][name] = {"enabled": gate,
                                      "prior_prediction_ids": [r["id"] for r in prior_predictions]}
                checks["prior_gates"] += int(gate)
                results[name] = [predict(models, r) for r in targets]
                if verify:
                    dirty = copy.deepcopy(targets)
                    for r in dirty:
                        r.update(label=2, goals=[999, 998], xg=[999., 998.],
                                 process_statistics=[[999.]*8]*2)
                    assert [predict(models, r) for r in dirty] == results[name]
                    checks["target_mutation"] += len(targets)
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            checks["folds"] += 1
            for i, r in enumerate(targets):
                arms = {"round94_best": r["baseline"]}
                for name in POLICY["ridge"]:
                    arms[name] = results[name][i]
                    arms[name+"_prior_gate"] = (results[name][i] if fold["gates"][name]["enabled"]
                                               else r["baseline"])
                row = {**{k:r[k] for k in ("id", "date", "league", "label", "home", "away")}, "arms": arms}
                for p in arms.values():
                    assert np.isfinite(p).all() and min(p) > 0 and abs(sum(p)-1) < 1e-12
                rows.append(row)
        print(day, len(rows), "verified" if verify else "trained", flush=True)
    names = list(rows[0]["arms"])
    summary = {"overall": {n:stats(rows, n) for n in names},
               "by_league": {l:{n:stats([r for r in rows if r["league"] == l], n) for n in names}
                             for l in sorted({r["league"] for r in rows})},
               "changes": {n:changes(rows, n) for n in names},
               "queue_sha256": hashlib.sha256("\n".join(r["id"] for r in rows).encode()).hexdigest()}
    assert summary["overall"]["round94_best"]["hits"] == 153
    assert summary["overall"]["round94_best"]["draw_hits"] == 8
    if verify:
        assert rows == saved and summary == json.loads((output/"summary.json").read_text())
        save(output/"verification.json", {"status": "PASS", **checks, "source_hashes": hashes})
    else:
        save(output/"predictions.json", rows)
        save(output/"folds.json", folds)
        save(output/"summary.json", summary)
    print(json.dumps(summary["overall"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    execute(args.source.resolve(), args.output.resolve(), args.verify)
