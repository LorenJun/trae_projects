"""变化特征的分层胜平负和真实三盘残差；完整逐日独立联赛研究。"""
import argparse
import gzip
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, LogisticRegression, StandardScaler, summarize
from scipy.optimize import minimize
from scipy.special import expit, logsumexp, softmax
from domain.market_quality import assess_full_real_market

POLICY = {
    "schema": "change_market_residual_research_v1",
    "same_beijing_day_exclusive": True, "league_independent": True,
    "old_weight": .25, "minimum_market_rows": 20, "residual_ridges": [.3, 1., 3.],
    "maximum_logit_correction": .5, "production_activation": False,
    "previously_inspected_cohort": True, "untouched_holdout": False,
    "scope": "posthoc_observed_initial_final_not_online_frozen_acceptance",
    "initial_missing_policy": "prior_day_median_and_missing_indicator",
}
TREND_INDICES = [16+4, 16+5, 16+8, 16+14, 16+15,
                 38+4, 38+5, 38+8, 38+14, 38+15, 82, 83, 84, 85, 86, 87]


def snapshot_index(path):
    document = json.loads(gzip.decompress(path.read_bytes()))
    indexed = {}
    for job in document["jobs"]:
        snapshot = job["repaired_snapshot"]
        digest = hashlib.sha256(json.dumps(snapshot, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        indexed[digest] = snapshot
    return indexed


def market_features(row, indexed, hashes):
    binding = row["market_binding"]
    snapshot = indexed.get(binding.get("snapshot_sha256"))
    evidence = {"canonical_snapshot_sha256": binding.get("snapshot_sha256")}
    if snapshot is None:
        source = binding.get("repaired_snapshot") or binding.get("retained_source_path")
        if not source:
            raise ValueError("market_snapshot_not_found:"+row["id"])
        path = Path(source)
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        expected = binding.get("repaired_snapshot_sha256") or binding["raw_sha256"]
        if digest != expected:
            raise ValueError("market_snapshot_hash_changed")
        hashes[str(path)] = digest
        snapshot = json.loads(raw)
        evidence = {"path": str(path), "sha256": digest}
    gate = assess_full_real_market(snapshot)
    if not gate["passed"]:
        raise ValueError("market_quality_changed:"+row["id"])
    euro, asian, totals = (snapshot[k] for k in ("欧赔", "亚值", "大小球"))
    inverse = np.array([1/euro["final"][k] for k in ("home", "draw", "away")])
    mp = inverse/inverse.sum()
    if not np.allclose(mp, binding["market_prob"], rtol=0, atol=1e-10):
        raise ValueError("market_prob_binding_changed")
    # A missing historical initial value is retained as missing, not asserted
    # to be a flat market. No inferred legacy water is compared across formats.
    initial = euro.get("initial") or {}
    if all(initial.get(k, 0) > 0 for k in ("home", "draw", "away")):
        inv = np.array([1/initial[k] for k in ("home", "draw", "away")])
        delta = (mp-inv/inv.sum()).tolist()
    else:
        delta = [float("nan")]*3
    af, ai = asian["final"], asian.get("initial") or {}
    tf, ti = totals["final"], totals.get("initial") or {}
    def line(block, name):
        v = block.get(name)
        return float(v) if isinstance(v, (int, float)) else float("nan")
    ah, ou = line(af, "handicap_value"), line(tf, "line")
    ah_change, ou_change = ah-line(ai, "handicap_value"), ou-line(ti, "line")
    companies = []
    for c in euro.get("companies") or []:
        v = c.get("final") or {}
        if all(v.get(k, 0) > 0 for k in ("home", "draw", "away")):
            ps = np.array([1/v[k] for k in ("home", "draw", "away")])
            companies.append(ps/ps.sum())
    dispersion = np.std(companies, axis=0).tolist() if companies else [float("nan")]*3
    return [*mp, *delta, ah, ah_change, ou, ou_change, *dispersion,
            abs(mp[0]-mp[2]), mp[1]/max(mp[0], mp[2])], evidence


def offset_fit_predict(past, target, ridge, mode):
    X = np.array([r["residual_features"] for r in past])
    T = np.array([r["residual_features"] for r in target])
    missing_x, missing_t = np.isnan(X), np.isnan(T)
    med = []
    for j in range(X.shape[1]):
        valid = X[:, j][~missing_x[:, j]]
        med.append(float(np.median(valid)) if len(valid) else 0.)
    X, T = np.where(missing_x, med, X), np.where(missing_t, med, T)
    scaler = StandardScaler().fit(X)
    X = np.column_stack([np.ones(len(X)), scaler.transform(X), missing_x])
    T = np.column_stack([np.ones(len(T)), scaler.transform(T), missing_t])
    y = np.array([r["label"] for r in past])
    offset = np.log([r["arms"]["market"] for r in past])
    target_offset = np.log([r["arms"]["market"] for r in target])
    bound = POLICY["maximum_logit_correction"]
    if mode == "multiclass":
        def objective(flat):
            beta = flat.reshape(3, X.shape[1])
            logits = offset+X@beta.T
            p = softmax(logits, axis=1)
            loss = np.mean(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
            truth = np.eye(3)[y]
            grad = (p-truth).T@X/len(X)+ridge*beta
            return loss+.5*ridge*np.sum(beta**2), grad.ravel()
        fitted = minimize(objective, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
        if not fitted.success:
            raise ValueError("residual_optimizer_failed:"+fitted.message)
        correction = T@fitted.x.reshape(3, X.shape[1]).T
        correction -= correction.mean(axis=1, keepdims=True)
        correction = np.clip(correction, -bound, bound)
        return softmax(target_offset+correction, axis=1).tolist()
    draw_offset = offset[:, 1]-logsumexp(offset[:, [0, 2]], axis=1)
    def objective(beta):
        logits = draw_offset+X@beta
        truth = (y == 1).astype(float)
        loss = np.mean(np.logaddexp(0, logits)-truth*logits)+.5*ridge*np.sum(beta**2)
        return loss, X.T@(expit(logits)-truth)/len(X)+ridge*beta
    fitted = minimize(objective, np.zeros(X.shape[1]), jac=True, method="L-BFGS-B")
    if not fitted.success:
        raise ValueError("draw_optimizer_failed")
    td = target_offset[:, 1]-logsumexp(target_offset[:, [0, 2]], axis=1)
    pd = expit(td+np.clip(T@fitted.x, -bound, bound))
    conditional = softmax(target_offset[:, [0, 2]], axis=1)
    return np.column_stack([(1-pd)*conditional[:, 0], pd,
                            (1-pd)*conditional[:, 1]]).tolist()


def hierarchical(past, target, C):
    X = np.array([r["change_features"] for r in past])
    T = np.array([r["change_features"] for r in target])
    y = np.array([r["label"] for r in past])
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit(X, sample_weight=w)
    X, T = scaler.transform(X), scaler.transform(T)
    draw = LogisticRegression(C=C, max_iter=350).fit(X, y == 1, sample_weight=w)
    non = y != 1
    direction = LogisticRegression(C=C, max_iter=350).fit(
        X[non], y[non] == 0, sample_weight=w[non])
    pd, ph = draw.predict_proba(T)[:, 1], direction.predict_proba(T)[:, 1]
    return np.column_stack([(1-pd)*ph, pd, (1-pd)*(1-ph)]).tolist()


def run(source, audit, output):
    source, audit, output = map(lambda p: Path(p).resolve(), (source, audit, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    binding_path = source.parent/"direction_market_repair_2026-10-31/verified/predictions.json"
    paths = [source/"features.json", source/"predictions.json", audit, Path(__file__),
             binding_path,
             ROOT/"scripts/research_change_direction.py", ROOT/"domain/market_quality.py"]
    hashes = {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    features, rows = [json.loads(p.read_text()) for p in paths[:2]]
    bindings = {r["id"]: r["market_binding"] for r in json.loads(binding_path.read_text())}
    indexed, snapshots = {r["id"]: r for r in features}, snapshot_index(audit)
    for row in rows:
        row["market_binding"] = bindings[row["id"]]
        market, evidence = market_features(row, snapshots, hashes)
        row["residual_features"] = [
            *[indexed[row["id"]]["change_features"][j] for j in TREND_INDICES], *market]
        row["market_evidence"] = evidence
    if len(features) != 1390 or len(rows) != 258:
        raise ValueError("denominator_changed")
    output.mkdir()
    predictions, folds = [], []
    names = ["market", "hierarchical_006", "hierarchical_06"]
    names += [n+"_blend25" for n in names[1:]]
    names += [mode+"_"+str(ridge) for mode in ("residual", "draw_residual")
              for ridge in POLICY["residual_ridges"]]
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            market_past = [r for r in rows if r["league"] == league and r["date"] < day]
            target = [r for r in rows if r["league"] == league and r["date"] == day]
            ft = [indexed[r["id"]] for r in target]
            probs = {"hierarchical_006": hierarchical(past, ft, .006),
                     "hierarchical_06": hierarchical(past, ft, .06)}
            for mode in ("residual", "draw_residual"):
                for ridge in POLICY["residual_ridges"]:
                    name = mode+"_"+str(ridge)
                    probs[name] = (offset_fit_predict(market_past, target, ridge,
                        "multiclass" if mode == "residual" else "draw")
                        if len(market_past) >= 20 else [r["arms"]["market"] for r in target])
            folds.append({"date": day, "league": league,
                          "training_ids": [r["id"] for r in past],
                          "market_training_ids": [r["id"] for r in market_past]})
            for j, row in enumerate(target):
                mp = row["arms"]["market"]
                arms = {"market": mp, **{name: values[j] for name, values in probs.items()}}
                for n in ("hierarchical_006", "hierarchical_06"):
                    arms[n+"_blend25"] = [.75*m+.25*p for m, p in zip(mp, arms[n])]
                predictions.append({**{k: row[k] for k in (
                    "id", "date", "league", "label", "home", "away", "goals")},
                    "residual_features": row["residual_features"],
                    "market_evidence": row["market_evidence"], "arms": arms})
        current = summarize(predictions, names)["overall"]
        print(day, len(predictions), {n: r["hits"] for n, r in current.items()}, flush=True)
    summary = {**summarize(predictions, names), "policy": POLICY}
    for name, data in (("predictions", predictions), ("folds", folds), ("summary", summary),
                       ("source_hashes", hashes)):
        (output/(name+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(summary["overall"], ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--audit", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.audit, a.output)
