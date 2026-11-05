"""冻结研究残差折参数并序列化重载复算，不激活生产。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import joblib
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from scripts.research_change_opportunity_gate import design


def run(current, output):
    current, output = Path(current).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    rows = json.loads((current/"predictions.json").read_text())
    folds = json.loads((current/"folds.json").read_text())
    verification = current.parent/"change_direction_round22_verification_2026-10-31.json"
    assert json.loads(verification.read_text())["status"] == "PASS"
    output.mkdir()
    packages, probes = {}, []
    for fold in folds:
        past = [r for r in rows if r["id"] in fold["training_ids"]]
        targets = [r for r in rows if r["league"] == fold["league"] and r["date"] == fold["date"]]
        assert all(r["date"] < fold["date"] and r["league"] == fold["league"] for r in past)
        state = {"date": fold["date"], "training_ids": fold["training_ids"],
                 "trained": fold["fit"]}
        if fold["fit"]:
            X = np.array([design(r) for r in past])
            scaler = StandardScaler().fit(X)
            X = np.c_[np.ones(len(X)), scaler.transform(X)]
            y = np.array([r["label"] for r in past])
            offset = np.log([r["probs"]["round13_best"] for r in past])
            def objective(flat):
                b = flat.reshape(3, X.shape[1])
                logits = offset+X@b.T
                grad = (softmax(logits, axis=1)-np.eye(3)[y]).T@X/len(X)+3*b
                loss = np.mean(logsumexp(logits, axis=1)-logits[np.arange(len(y)), y])
                return loss+1.5*np.sum(b*b), grad.ravel()
            fitted = minimize(objective, np.zeros(3*X.shape[1]), jac=True, method="L-BFGS-B")
            assert fitted.success
            state.update({"scaler": scaler, "coef": fitted.x.reshape(3, X.shape[1])})
        packages.setdefault(fold["league"], []).append(state)
    for league, states in packages.items():
        payload = {"scope": "research_only_frozen_historical_residual_folds",
                   "production_activation": False, "ridge": 3.,
                   "maximum_logit_correction": .6,
                   "base_candidate_binding": "round13_best",
                   "candidate_selection": "posthoc_not_untouched",
                   "folds": states}
        path = output/(league+".joblib")
        joblib.dump(payload, path)
        loaded = joblib.load(path)
        for state in loaded["folds"]:
            targets = [r for r in rows if r["league"] == league and r["date"] == state["date"]]
            base = np.array([r["probs"]["round13_best"] for r in targets])
            if state["trained"]:
                T = state["scaler"].transform(np.array([design(r) for r in targets]))
                correction = np.c_[np.ones(len(T)), T]@state["coef"].T
                correction -= correction.mean(axis=1, keepdims=True)
                p = softmax(np.log(base)+np.clip(correction, -.6, .6), axis=1)
            else:
                p = base
            np.testing.assert_allclose(p, [r["arms"]["gate_ridge3.0"] for r in targets],
                                       rtol=0, atol=1e-12)
            probes.extend(r["id"] for r in targets)
    assert len(probes) == len(set(probes)) == 258
    paths = [current/"predictions.json", current/"folds.json", current/"summary.json",
             verification, Path(__file__), ROOT/"scripts/research_change_opportunity_gate.py"]
    manifest = {"scope": "research_only", "production_activation": False,
                "folds": 88, "serialized_prediction_probes": 258,
                "probe_scope": "saved_historical_fold_reload_not_new_accuracy",
                "base_model_packages_required": True,
                "packages": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                             for p in output.glob("*.joblib")},
                "source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}}
    (output/"manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(manifest, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--current", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.current, a.output)
