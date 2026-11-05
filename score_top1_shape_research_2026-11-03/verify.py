"""Independent full-grid projection, denominator and metric audit."""
import research as r
import low_score as low
import numpy as np
import json


def read(name):
    return json.loads((r.OUT/name).read_text())


def reverse_ipf(q, theta, names):
    z = q*np.exp(r.F[:, names]@theta)
    total = np.bincount(r.joint.T, weights=q)
    p = np.bincount(r.joint.O, weights=q)
    for _ in range(1000):
        current = np.bincount(r.joint.T, weights=z)
        ratio = np.divide(total, current, out=np.ones_like(current), where=current > 0)
        z *= ratio[r.joint.T]
        z *= (p/np.bincount(r.joint.O, weights=z))[r.joint.O]
        if np.max(np.abs(np.bincount(r.joint.T, weights=z)-total)) < 2e-13:
            return z
    raise ValueError("independent_full_grid_ipf_not_converged")


def run():
    markets = r.read("fotmob_market_score_verified_2026-11-02/training_rows.json")
    history = r.read("fotmob_direction_training_2026-11-02/training_rows.json")
    directions = {x["id"]: x["arms"]["recommended"] for x in
                  r.read("league_data_routes_verified_2026-11-02/predictions.json")}
    clean_rows = {x["id"]: x for x in r.read("joint_clean_shot_ablation_2026-11-03/input_rows.json")}
    clean_folds = {(x["league"], x["date"]): x for x in
                   r.read("joint_clean_shot_ablation_2026-11-03/folds.json")}
    queues = {x["id"]: x for x in markets}
    first, second = read("predictions.json"), read("low_predictions.json")
    assert len(first) == len(second) == len(queues) == 257
    assert {x["id"] for x in first} == {x["id"] for x in second} == set(queues)
    folds = [{(f["league"], f["date"]): f for f in read(name)}
             for name in ("folds.json", "low_folds.json")]
    for ff in folds:
        emitted = []
        for (league, day), f in ff.items():
            expected = {x["id"] for x in markets if x["league"] == league and x["date"] < day}
            assert expected == set(f["training_ids"]) == set(f["prior_selector_ids"])
            assert all(set(m["training_ids"]) == expected for m in f["models"].values())
            targets = {x["id"] for x in markets if x["league"] == league and x["date"] == day}
            assert targets == set(f["target_ids"])
            assert not (targets & expected)
            emitted += f["target_ids"]
        assert len(emitted) == len(set(emitted)) == 257
    for policy in ("policy.json", "low_policy.json"):
        for p, expected in read(policy)["sources"].items():
            assert r.joint.sha(p) == expected
    errors = {"shape_full_grid": 0., "low_bisection": 0., "score_nll": 0., "score_brier": 0.}
    cached = {}
    checks = 0
    for i, rec in enumerate(first):
        row = queues[rec["id"]]
        key = row["league"], row["date"]
        if key not in cached:
            cached[key] = r.score.fit(*key, history, markets)
        p = directions[row["id"]]
        q = r.joint.base_matrix(cached[key], row["direction_features"], p)
        if row["league"] == "premier_league" and row["id"] in clean_rows:
            p, mean = r.clean.predict(clean_rows[row["id"]], clean_folds[key]["models"]["clean_joint"])
            q = r.joint.project(q, p, mean)
        assert row["maximum_dependency_date"] < row["date"]
        lowrec = next(x for x in second if x["id"] == row["id"])
        for arm, names in r.ARMS.items():
            theta = np.array(folds[0][key]["models"][arm]["beta"])
            z = reverse_ipf(q, theta, names)
            own = r.project(q, theta, names)
            errors["shape_full_grid"] = max(errors["shape_full_grid"], float(np.max(np.abs(z-own))))
            val = r.evaluate(z, row["goals"])
            expected = rec["arms"][arm]
            assert val["hits"] == expected["hits"]
            assert [x[0] for x in val["scores"]] == [x[0] for x in expected["scores"]]
            for k in ("nll", "brier"):
                errors["score_"+k] = max(errors["score_"+k], abs(val[k]-expected[k]))
            checks += 1
        for arm, names in low.ARMS.items():
            theta = np.array(folds[1][key]["models"][arm]["beta"])
            mean = float(q@r.joint.T)
            features = np.c_[(r.joint.T <= 1), (r.joint.O == 1)&(r.joint.T == 0),
                             (r.joint.O == 1)&(r.joint.T == 2),
                             np.log1p((r.joint.T-mean)**2)]
            raw = q*np.exp(features[:, names]@theta)
            z = r.joint.project(raw, p, mean, independent=True)
            own = low.project(row, q, theta, names)
            errors["low_bisection"] = max(errors["low_bisection"], float(np.max(np.abs(z-own))))
            val = r.evaluate(z, row["goals"])
            expected = lowrec["arms"][arm]
            assert val["hits"] == expected["hits"]
            assert [x[0] for x in val["scores"]] == [x[0] for x in expected["scores"]]
            for k in ("nll", "brier"):
                errors["score_"+k] = max(errors["score_"+k], abs(val[k]-expected[k]))
            poisoned = row | {"goals": [9, 8], "label": 2, "xg": [99., 99.]}
            assert np.array_equal(low.project(poisoned, q, theta, names), own)
            checks += 1
        if (i+1) % 50 == 0:
            print("independent targets", i+1, "checks", checks, flush=True)
    assert max(errors.values()) < 1e-9
    for name, records, arms in (("summary.json", first, r.ARMS),
                                ("low_summary.json", second, low.ARMS)):
        summary = read(name)
        for league, values in summary["groups"].items():
            rr = records if league == "all" else [x for x in records if x["league"] == league]
            for arm in ("baseline", *arms, "selected"):
                rebuilt = r.metrics(rr, arm)
                assert rebuilt == {k: values[arm][k] for k in rebuilt}
    r.save("independent_verification.json", {"status": "PASS", "unique_targets": 257,
           "full_grid_checks": checks, "folds_per_phase": [len(f) for f in folds],
           "maximum_errors": errors, "target_label_and_xg_poison": "PASS",
           "independent_same_league_strict_date_denominator": "PASS",
           "source_hashes": "PASS", "metric_recount": "PASS",
           "production_activation": False})
    print("INDEPENDENT AUDIT PASS", errors, flush=True)


if __name__ == "__main__":
    run()
