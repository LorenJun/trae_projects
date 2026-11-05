"""导出对位变化研究候选并重算历史最佳折，不触碰生产资格。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import joblib
from scipy.special import expit
from sklearn.linear_model import LogisticRegression
from scripts.research_change_direction import np, StandardScaler
from scripts.research_change_compact import compact
from scripts.research_change_opponent_style import fit_predict, SPECS
from scripts.train_change_research_packages import fit_draw


def predict(package, row, residual_features, market_prob):
    mp = np.array(market_prob)
    if mp.shape != (3,) or min(mp) <= 0 or not np.isfinite(mp).all() or abs(mp.sum()-1) > 1e-9:
        raise ValueError("invalid_market_probability")
    change, style = row["change_features"], row["style_features"]
    if len(change) != 132 or len(style) != 40:
        raise ValueError("invalid_feature_shape")
    x = np.array([compact(change)+style])
    if not np.isfinite(x).all():
        raise ValueError("invalid_feature_values")
    model_p = package["model"].predict_proba(package["scaler"].transform(x))[0]
    p = .5*mp+.5*model_p
    dm = package["draw_model"]
    v = np.array(residual_features)
    if v.shape != dm["median"].shape or np.isinf(v).any():
        raise ValueError("invalid_residual_shape")
    missing = np.isnan(v)
    design = np.r_[1., dm["scaler"].transform(
        np.where(missing, dm["median"], v).reshape(1, -1))[0], missing]
    pd = expit(np.log(mp[1]/(mp[0]+mp[2]))+np.clip(design@dm["coefficients"], -.5, .5))
    c = p[[0, 2]]/p[[0, 2]].sum()
    return [(1-pd)*c[0], pd, (1-pd)*c[1]]


def run(round2, round13, output):
    round2, round13, output = [Path(p).resolve() for p in (round2, round13, output)]
    assert not output.exists() and output.parent.is_dir()
    paths = [round13/"features.json", round13/"predictions.json", round13/"summary.json",
             round2/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_opponent_style.py",
             ROOT/"scripts/train_change_research_packages.py",
             ROOT/"scripts/research_change_compact.py"]
    features, rows, summary, residual = [json.loads(p.read_text()) for p in paths[:4]]
    fi, ri = {r["id"]: r for r in features}, {r["id"]: r for r in residual}
    assert len(fi) == 1867 and len(rows) == len(ri) == 258
    cutoff, arm = "2026-10-31", "style_linear03_blend50_draw"
    # Verify the actual leading classifier on every saved historical fold.
    refits = 0
    for day in sorted({r["date"] for r in rows}):
        for league in sorted({r["league"] for r in rows if r["date"] == day}):
            past = [r for r in features if r["league"] == league and r["date"] < day]
            targets = [r for r in rows if r["league"] == league and r["date"] == day]
            ps = fit_predict(past, [fi[r["id"]] for r in targets], SPECS["style_linear03"])
            np.testing.assert_allclose(ps, [r["arms"]["style_linear03"] for r in targets],
                                       rtol=0, atol=1e-12)
            refits += 1
    assert refits == 88 and all(r["date"] < cutoff for r in features+residual)
    output.mkdir()
    packages = []
    for league in sorted({r["league"] for r in features}):
        past = [r for r in features if r["league"] == league]
        market = [r for r in residual if r["league"] == league]
        x = np.array([compact(r["change_features"])+r["style_features"] for r in past])
        w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
        scaler = StandardScaler().fit(x, sample_weight=w)
        model = LogisticRegression(C=.03, max_iter=600, random_state=731)
        model.fit(scaler.transform(x), [r["label"] for r in past], sample_weight=w)
        package = {"schema": "opponent_style_change_package_v1", "league": league,
                   "cutoff_exclusive": cutoff, "research_only": True,
                   "production_activation": False, "model": model, "scaler": scaler,
                   "draw_model": fit_draw(market), "training_ids": [r["id"] for r in past],
                   "draw_training_ids": [r["id"] for r in market]}
        path = output/(league+".joblib")
        joblib.dump(package, path)
        loaded = joblib.load(path)
        probes = []
        for r in market:
            a = predict(package, fi[r["id"]], r["residual_features"], r["arms"]["market"])
            b = predict(loaded, fi[r["id"]], r["residual_features"], r["arms"]["market"])
            np.testing.assert_allclose(a, b, rtol=0, atol=1e-12)
            assert min(b) > 0 and abs(sum(b)-1) < 1e-12
            probes.append({"id": r["id"], "probabilities": b})
        (output/(league+"_serialization_probes.json")).write_text(json.dumps(probes, indent=2)+"\n")
        packages.append({"league": league, "path": str(path), "training_rows": len(past),
                         "draw_rows": len(market), "reload_probes": len(probes),
                         "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    manifest = {"research_only": True, "production_activation": False,
                "cutoff_exclusive": cutoff, "evaluated_policy": arm,
                "historical_research_metric": summary["overall"][arm],
                "untouched_holdout": False, "online_acceptance": False,
                "refit_probes_are_not_accuracy": True, "historical_fold_refits": refits,
                "packages": packages, "prediction_entry": "train_change_style_packages.predict",
                "feature_builder": "research_change_opponent_style.build_features",
                "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    (output/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for n in ("round2", "round13", "output"):
        p.add_argument("--"+n, required=True)
    a = p.parse_args()
    run(a.round2, a.round13, a.output)
