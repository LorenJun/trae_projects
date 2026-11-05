"""导出第三轮固定研究组合的五联赛制品，不改变生产激活记录。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.research_change_direction import np, StandardScaler, FEATURE_NAMES
from scripts.research_change_compact import compact
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.svm import SVC
from scipy.optimize import minimize
from scipy.special import expit, logsumexp
import joblib


def fit_draw(rows):
    X = np.array([r["residual_features"] for r in rows])
    missing = np.isnan(X)
    median = np.array([np.median(X[:, j][~missing[:, j]]) if (~missing[:, j]).any() else 0.
                       for j in range(X.shape[1])])
    X = np.where(missing, median, X)
    scaler = StandardScaler().fit(X)
    design = np.column_stack([np.ones(len(X)), scaler.transform(X), missing])
    offset = np.log([r["arms"]["market"] for r in rows])
    offset = offset[:, 1]-logsumexp(offset[:, [0, 2]], axis=1)
    truth = np.array([r["label"] == 1 for r in rows]).astype(float)
    def objective(beta):
        logits = offset+design@beta
        loss = np.mean(np.logaddexp(0, logits)-truth*logits)+.5*np.sum(beta**2)
        return loss, design.T@(expit(logits)-truth)/len(rows)+beta
    fitted = minimize(objective, np.zeros(design.shape[1]), jac=True, method="L-BFGS-B")
    if not fitted.success:
        raise ValueError("draw_fit_failed")
    return {"median": median, "scaler": scaler, "coefficients": fitted.x,
            "maximum_logit_correction": .5, "ridge": 1.}


def predict(package, change_features, residual_features, market_prob):
    mp = np.array(market_prob)
    if mp.shape != (3,) or not np.isfinite(mp).all() or min(mp) <= 0 or abs(mp.sum()-1) > 1e-9:
        raise ValueError("invalid_market_prob")
    change = np.array(change_features, dtype=float)
    if change.shape != (package["input_feature_count"],) or not np.isfinite(change).all():
        raise ValueError("invalid_change_features")
    x = (package["direction_scaler"].transform(np.array(compact(change)).reshape(1, -1))
         if package["mode"] == "compact_svc" else change.reshape(1, -1))
    p = package["direction_model"].predict_proba(x)[0]
    weight = package["direction_weight"]
    q = (1-weight)*mp+weight*p
    draw = package["draw_model"]
    residual = np.array(residual_features)
    if residual.shape != draw["median"].shape or np.isinf(residual).any():
        raise ValueError("invalid_residual_features")
    missing = np.isnan(residual)
    filled = np.where(missing, draw["median"], residual).reshape(1, -1)
    design = np.r_[1., draw["scaler"].transform(filled)[0], missing]
    correction = np.clip(design@draw["coefficients"], -.5, .5)
    pd = expit(np.log(mp[1]/(mp[0]+mp[2]))+correction)
    conditional = q[[0, 2]]/q[[0, 2]].sum()
    return [(1-pd)*conditional[0], pd, (1-pd)*conditional[1]]


def run(round1, round2, round3, output, mode="boost"):
    round1, round2, round3, output = map(lambda p: Path(p).resolve(), (round1, round2, round3, output))
    if output.exists() or not output.parent.is_dir():
        raise ValueError("output_must_be_new")
    paths = [round1/"features.json", round2/"predictions.json", round3/"summary.json",
             Path(__file__), ROOT/"scripts/research_change_compact.py"]
    features, market, summary = [json.loads(p.read_text()) for p in paths[:3]]
    if len(features) != 1390 or len(market) != 258:
        raise ValueError("denominator_changed")
    cutoff = "2026-10-31"
    if any(r["date"] >= cutoff for r in features+market):
        raise ValueError("cutoff_violation")
    output.mkdir()
    packages = []
    for league in sorted({r["league"] for r in features}):
        rows = [r for r in features if r["league"] == league]
        mr = [r for r in market if r["league"] == league]
        X = np.array([r["change_features"] for r in rows])
        weights = np.array([.25 if r["season"] == "2025" else 1. for r in rows])
        scaler = None
        if mode == "compact_svc":
            X = np.array([compact(x) for x in X])
            scaler = StandardScaler().fit(X, sample_weight=weights)
            X = scaler.transform(X)
            model = SVC(C=1., kernel="rbf", gamma="scale", probability=True, random_state=731)
        else:
            model = HistGradientBoostingClassifier(max_iter=90, max_leaf_nodes=4,
                min_samples_leaf=25, l2_regularization=10., learning_rate=.04,
                early_stopping=False, random_state=731)
        model.fit(X, [r["label"] for r in rows], sample_weight=weights)
        package = {
            "schema": "change_direction_composite_research_package_v1",
            "league": league, "cutoff_exclusive": cutoff, "research_only": True,
            "production_activation": False, "mode": mode,
            "input_feature_count": len(rows[0]["change_features"]),
            "feature_names": FEATURE_NAMES if mode == "boost" else None,
            "direction_scaler": scaler,
            "direction_model": model, "draw_model": fit_draw(mr),
            "direction_weight": .5 if mode == "compact_svc" else .25,
            "training_ids": [r["id"] for r in rows],
            "draw_training_ids": [r["id"] for r in mr],
            "maximum_training_date": max(r["date"] for r in rows),
        }
        artifact = output/(league+".joblib")
        joblib.dump(package, artifact)
        reloaded = joblib.load(artifact)
        index = {r["id"]: r for r in rows}
        probes = []
        for r in mr:
            a = predict(package, index[r["id"]]["change_features"], r["residual_features"], r["arms"]["market"])
            b = predict(reloaded, index[r["id"]]["change_features"], r["residual_features"], r["arms"]["market"])
            np.testing.assert_allclose(a, b, rtol=0, atol=1e-12)
            assert abs(sum(b)-1) < 1e-12 and min(b) > 0
            probes.append({"id": r["id"], "probabilities": b})
        (output/(league+"_serialization_probes.json")).write_text(json.dumps(probes, indent=2)+"\n")
        packages.append({"league": league, "path": str(artifact),
            "sha256": hashlib.sha256(artifact.read_bytes()).hexdigest(),
            "training_rows": len(rows), "draw_rows": len(mr), "reload_probes": len(probes),
            "maximum_training_date": package["maximum_training_date"]})
    manifest = {
        "schema": "change_research_manifest_v1", "research_only": True,
        "production_activation": False, "cutoff_exclusive": cutoff,
        "evaluated_policy": ("compact_svc1_blend50_draw_residual" if mode == "compact_svc"
                             else "direction_draw_composite"),
        "historical_research_metric": summary["overall"][
            "compact_svc1_blend50_draw_residual" if mode == "compact_svc" else "direction_draw_composite"],
        "refit_metrics_are_not_out_of_fold": True,
        "online_acceptance": False, "packages": packages,
        "input_builder": ("research_change_adjusted_state_then_research_change_process.build_features"
                          if mode == "compact_svc" else "research_change_direction.build_features"),
        "residual_builder": "research_change_market_residual.market_features_and_TREND_INDICES",
        "prediction_entry": "train_change_research_packages.predict",
        "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths},
    }
    (output/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--round1", required=True)
    p.add_argument("--round2", required=True)
    p.add_argument("--round3", required=True)
    p.add_argument("--output", required=True)
    p.add_argument("--mode", choices=("boost", "compact_svc"), default="boost")
    a = p.parse_args()
    run(a.round1, a.round2, a.round3, a.output, a.mode)
