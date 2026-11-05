"""Rebuild a uniform full research chain, then fit honest joint 1X2 OOF."""
import argparse
import copy
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import minimize
from scipy.special import softmax, logsumexp
from sklearn.preprocessing import StandardScaler
from scripts.research_change_compact import compact, draw_design
from scripts.research_change_opponent_style import fit_predict as native
from scripts.research_change_opportunity_compact import fit_predict as shot_compact
from scripts.research_change_dynamic_graph import fit_predict as graph
from scripts.research_change_opportunity_gate import fit_predict as opportunity
from scripts.research_change_market_residual import offset_fit_predict
from scripts.research_change_spectral_error_kernel import prepare, fit_predict as spectral
from scripts.research_change_spectral_advantage_gate import fit_predict as advantage
from scripts.research_change_three_seasons import save
from scripts.research_change_direction import summarize

POLICY = {
    "model": "uniform_full_chain_v1",
    "components": ["style_linear03", "shots_boost", "roster_linear03",
                   "compact_shot_linear003", "graph_mixed180",
                   "opportunity_ridge3", "spectral_df10", "spectral_df30",
                   "advantage_ridge3", "joint_NLL", "joint_Brier"],
    "baseline_identity": "reconstituted_architecture_not_numeric_round94_or_production",
    "draw_layer": "prior_priced_compact_symmetric_and_market_offset_ridge1",
    "all_meta_layers": "same_league_strictly_prior_Beijing_day_real_OOF",
    "cold_start": "explicit_ineligible_market_reference",
    "minimum_native": 60, "minimum_priced": 30, "minimum_meta": 30,
    "joint_ridge": 3., "joint_logit_bound": .6,
    "target_postmatch_fields": "not_in_inference_design",
    "market_scope": "postmatch_refetch_research",
    "untouched_holdout": False, "production_activation": False,
    "prospective_acceptance": "pending_future_unobserved_results",
}


def load(p):
    return json.loads(p.read_text())


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def leaves(value):
    if isinstance(value, list):
        for item in value:
            yield from leaves(item)
    else:
        yield value


def restore(work, out):
    archive = work/"_research_archive/research_artifacts_2026-11-01.tar.zst"
    expected = (archive.with_suffix(archive.suffix+".sha256")).read_text().split()[0]
    assert digest(archive) == expected, "archive_digest_changed"
    names = {
        "change_direction_round19_2026-10-31/features.json": "native_features.json",
        "change_direction_recovered_history_2026-10-31/features.json": "spectral_features.json",
        "change_direction_recovered_history_2026-10-31/raw.json": "raw.json",
        "change_direction_round94_2026-10-31/predictions.json": "reference.json",
    }
    proc = subprocess.Popen(["zstd", "-dc", str(archive)], stdout=subprocess.PIPE)
    restored = {}
    with tarfile.open(fileobj=proc.stdout, mode="r|") as t:
        for member in t:
            if member.name in names:
                content = t.extractfile(member).read()
                p = out/names[member.name]
                p.write_bytes(content)
                restored[member.name] = {"restored_path": str(p), "sha256": digest(p)}
    assert proc.wait() == 0 and set(restored) == set(names)
    save(out/"restore_manifest.json", {"archive_sha256": expected, "members": restored})


def joint_vector(r):
    b = np.array(r["arms"]["complete_chain"])
    v = b.tolist()
    for n in ("market", "style", "shots", "roster", "compact", "graph",
              "spectral_df10", "spectral_df30"):
        v += np.log(np.array(r["arms"][n])/b).tolist()
    return v+draw_design(r["change_features"])


def joint_fit(past, targets, loss):
    w = np.array([.25 if r["season"] == "2025" else 1. for r in past])
    scaler = StandardScaler().fit([joint_vector(r) for r in past], sample_weight=w)
    X = np.c_[np.ones(len(past)), scaler.transform([joint_vector(r) for r in past])]
    T = np.c_[np.ones(len(targets)), scaler.transform([joint_vector(r) for r in targets])]
    offsets = np.log([r["arms"]["complete_chain"] for r in past])
    target_offsets = np.log([r["arms"]["complete_chain"] for r in targets])
    y = np.array([r["label"] for r in past])
    truth, wn = np.eye(3)[y], w/w.sum()
    penalty = np.r_[.1, np.full(X.shape[1]-1, POLICY["joint_ridge"])]

    def objective(flat):
        beta = flat.reshape(X.shape[1], 3)
        delta = .6*np.tanh(X@beta/.6)
        z = offsets+delta
        p = softmax(z, axis=1)
        if loss == "NLL":
            value = wn@(logsumexp(z, axis=1)-z[np.arange(len(y)), y])
            dz = p-truth
        else:
            error = p-truth
            value = wn@np.square(error).sum(axis=1)
            dz = 2*p*(error-(p*error).sum(axis=1, keepdims=True))
        grad = X.T@(wn[:, None]*dz*(1-np.square(delta/.6)))+penalty[:, None]*beta
        return float(value+.5*np.sum(penalty[:, None]*beta*beta)), grad.ravel()

    result = minimize(objective, np.zeros(X.shape[1]*3), jac=True,
                      method="L-BFGS-B", options={"maxiter": 600, "ftol": 1e-12})
    assert result.success, result.message
    beta = result.x.reshape(X.shape[1], 3)
    return softmax(target_offsets+.6*np.tanh(T@beta/.6), axis=1).tolist(), (
        scaler, beta, objective)


def run(work):
    out = work/"complete_chain_oof_2026-11-01"
    out.mkdir(exist_ok=True)
    save(out/"policy.json", POLICY)
    if not (out/"restore_manifest.json").exists():
        restore(work, out)
    native_rows = load(out/"native_features.json")
    raw = load(out/"raw.json")
    sf = {r["id"]: r for r in load(out/"spectral_features.json")}
    markets = load(work/"change_direction_round39_2026-10-31/features.json")
    nf = {r["id"]: r for r in native_rows}
    reference = {r["id"]: r for r in load(out/"reference.json")}
    raw_index = {r["id"]: r for r in raw}
    input_paths = [out/n for n in ("native_features.json", "spectral_features.json", "raw.json")]
    input_paths += [work/"change_direction_round39_2026-10-31/features.json", Path(__file__)]
    input_paths += [ROOT/"scripts"/n for n in (
        "research_change_compact.py", "research_change_opponent_style.py",
        "research_change_opportunity_compact.py", "research_change_dynamic_graph.py",
        "research_change_opportunity_gate.py", "research_change_market_residual.py",
        "research_change_spectral_error_kernel.py", "research_change_spectral_advantage_gate.py",
        "research_change_market_error_kernel.py", "research_change_local_error_kernel.py")]
    hashes = {str(p): digest(p) for p in input_paths}
    if (out/"source_hashes.json").exists():
        assert hashes == load(out/"source_hashes.json"), "resume_input_changed"
    save(out/"source_hashes.json", hashes)
    dependencies = 0
    for r in native_rows+list(sf.values()):
        for k in ("adjusted_dependency_ids", "process_dependency_ids",
                  "style_dependency_ids", "shot_dependency_ids", "roster_dependency_ids"):
            for rid in leaves(r.get(k, [])):
                q = raw_index[rid]
                assert q["date"] < r["date"] and q["league"] == r["league"], (r["id"], k, rid)
                dependencies += 1
    data = []
    for m in markets:
        r = sf[m["id"]]
        assert all(r[k] == m[k] for k in ("id", "date", "league", "label", "goals"))
        market = m["arms"]["market"]
        data.append({**r, "market_probability": market,
                     "arms": {"market": market},
                     "residual_features": compact(r["change_features"])+
                         draw_design(r["change_features"])+m["market_features"][:15],
                     "market_fields_complete": bool(np.isfinite(m["market_features"][:10]).all())})
    rows = load(out/"oof.json") if (out/"oof.json").exists() else []
    folds = load(out/"folds.json") if (out/"folds.json").exists() else []
    done = {(f["date"], f["league"]) for f in folds}
    checks = load(out/"checks.json") if (out/"checks.json").exists() else {
        "dependency_edges": dependencies, "target_mutations": 0,
        "gradient_coordinates": 0, "scalar_joint_predictions": 0}
    for day, league in sorted({(r["date"], r["league"]) for r in data}):
        if (day, league) in done:
            continue
        targets = [r for r in data if r["date"] == day and r["league"] == league]
        past = [r for r in data if r["date"] < day and r["league"] == league]
        training = [r for r in native_rows if r["date"] < day and r["league"] == league]
        previous = [r for r in rows if r["date"] < day and r["league"] == league and r["eligible"]]
        eligible = (len(training) >= 60 and len(past) >= 30 and
                    {r["label"] for r in training} == {0, 1, 2} and
                    all(r["id"] in nf for r in targets))
        fold = {"date": day, "league": league, "target_ids": [r["id"] for r in targets],
                "native_training_ids": [r["id"] for r in training],
                "priced_training_ids": [r["id"] for r in past],
                "meta_training_ids": [r["id"] for r in previous], "eligible": eligible}
        arms = {}
        if eligible:
            ts = [nf[r["id"]] for r in targets]
            pd = np.array(offset_fit_predict(past, targets, 1., "draw"))[:, 1]
            def blend(values, weight):
                p = (1-weight)*np.array([r["market_probability"] for r in targets])+weight*np.array(values)
                ratio = p[:, 0]/(p[:, 0]+p[:, 2])
                return np.c_[(1-pd)*ratio, pd, (1-pd)*(1-ratio)].tolist()
            arms["style"] = blend(native(training, ts, ("linear", .03, .25)), .5)
            def adapt(rs, scope):
                return [{**r, "style_features": r["shot_features"] if scope == "shot" else
                         r["style_features"]+r["roster_features"]} for r in rs]
            arms["shots"] = blend(native(adapt(training, "shot"), adapt(ts, "shot"),
                                         ("boost", 15., .25)), .5)
            arms["roster"] = blend(native(adapt(training, "roster"), adapt(ts, "roster"),
                                          ("linear", .03, .25)), .25)
            arms["compact"] = blend(shot_compact(training, ts, ("linear", .003)), .25)
            gp = [r for r in raw if r["league"] == league and r["date"] < day]
            arms["graph"] = blend(graph(gp, ts, day, (180., .5, .015))[0], .25)
            for i, r in enumerate(targets):
                r["probs"] = {"round13_best": arms["style"][i],
                              **{n: arms[n][i] for n in ("shots", "roster", "compact", "graph")}}
            prior_gate = [{**r, "probs": {"round13_best": r["arms"]["style"],
                          **{n: r["arms"][n] for n in ("shots", "roster", "compact", "graph")}}}
                          for r in previous]
            arms["opportunity"] = opportunity(prior_gate, targets, 3.) if len(prior_gate) >= 20 else arms["style"]
            prep = prepare(past, targets)
            fold["spectrum"] = {}
            for name, df in (("spectral_df10", 10.), ("spectral_df30", 30.)):
                arms[name], fold["spectrum"][name], _ = spectral(past, targets, df, prep)
            for i, r in enumerate(targets):
                r["arms"].update({n: p[i] for n, p in arms.items()})
                r["baseline"] = r["arms"]["opportunity"]
            prior_gain = [{**r, "baseline": r["arms"]["opportunity"]} for r in previous]
            arms["complete_chain"], fold["advantage"], _ = advantage(prior_gain, targets, 3.)
            for i, r in enumerate(targets):
                r["arms"]["complete_chain"] = arms["complete_chain"][i]
            joint_ready = len(previous) >= 30 and {r["label"] for r in previous} == {0, 1, 2}
            fold["joint_eligible"] = joint_ready
            for loss in ("NLL", "Brier"):
                name = "joint_"+loss
                if joint_ready:
                    arms[name], info = joint_fit(previous, targets, loss)
                    scaler, beta, objective = info
                    for i, r in enumerate(targets):
                        x = np.r_[1., scaler.transform([joint_vector(r)])[0]]
                        z = np.log(r["arms"]["complete_chain"])+.6*np.tanh(x@beta/.6)
                        np.testing.assert_allclose(softmax(z), arms[name][i], atol=1e-12)
                        checks["scalar_joint_predictions"] += 1
                    if not any(loss in f.get("joint_probed", []) and f["league"] == league for f in folds):
                        changed = copy.deepcopy(targets)
                        for r in changed:
                            r.update(label=2, goals=[90, 80], xg=[50., 60.],
                                     process_statistics=[[99.]*8]*2)
                        other, _ = joint_fit(previous, changed, loss)
                        np.testing.assert_allclose(other, arms[name], atol=1e-12)
                        checks["target_mutations"] += 1
                        q = np.linspace(-.005, .005, beta.size)
                        grad = objective(q)[1]
                        for k in (0, len(q)//2, len(q)-1):
                            hi, lo = q.copy(), q.copy()
                            hi[k] += 1e-5
                            lo[k] -= 1e-5
                            assert abs((objective(hi)[0]-objective(lo)[0])/2e-5-grad[k]) < 1e-6
                            checks["gradient_coordinates"] += 1
                        fold.setdefault("joint_probed", []).append(loss)
                else:
                    arms[name] = arms["complete_chain"]
        else:
            arms = {n: [r["market_probability"] for r in targets] for n in (
                "style", "shots", "roster", "compact", "graph", "opportunity",
                "spectral_df10", "spectral_df30", "complete_chain", "joint_NLL", "joint_Brier")}
            fold["joint_eligible"] = False
        for i, r in enumerate(targets):
            rows.append({**r, "eligible": eligible, "joint_eligible": fold["joint_eligible"],
                         "reference_target": r["id"] in reference,
                         "arms": {"market": r["market_probability"], **{n: p[i] for n, p in arms.items()}}})
        folds.append(fold)
        save(out/"oof.json", rows)
        save(out/"folds.json", folds)
        save(out/"checks.json", checks)
        save(out/"status.json", {"status": "running", "completed_rows": len(rows),
             "expected_rows": len(data), "latest_day": day, "latest_league": league})
        print(day, league, len(rows), "/", len(data), "eligible", eligible, flush=True)
    assert len(rows) == len(data) == 1433
    names = list(rows[0]["arms"])
    scopes = {"all": rows, "fitted": [r for r in rows if r["eligible"]],
              "current_258": [r for r in rows if r["reference_target"]],
              "current_fields_complete": [r for r in rows if r["reference_target"] and r["market_fields_complete"]]}
    summary = {n: summarize(rs, names) for n, rs in scopes.items()}
    save(out/"summary.json", summary)
    save(out/"verification.json", {"status": "PASS_RESEARCH", **checks,
         "folds": len(folds), "cold_start": sum(not r["eligible"] for r in rows),
         "incomplete_market_fields": [r["id"] for r in rows if not r["market_fields_complete"]],
         "source_hashes": hashes, "production_activation": False})
    save(out/"status.json", {"status": "research_complete", "completed_rows": len(rows),
         "completed_at": datetime.now(timezone.utc).isoformat(), "future_acceptance": "pending"})
    print(json.dumps(summary["current_258"]["overall"], ensure_ascii=False), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
