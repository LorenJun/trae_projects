"""原基础模型上的逐联赛优化路由；本批最优与真实前序选择分开核验。"""
import argparse
from collections import Counter
import copy
from datetime import date, timedelta
import hashlib
import json
import math
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
WORK = ROOT.parent
SOURCES = {
    "initial": "weak_movement_league_state_2026-11-02",
    "focused": "weak_movement_focus_2026-11-02",
}
POLICY = {
    "schema": "weak_league_independent_route_research_v1",
    "scope": "preserve_base_and_optimize_each_league_independently",
    "candidate_sources": SOURCES,
    "minimum_prior_admitted_rows": 20,
    "minimum_candidate_changed_probability_rows": 5,
    "gate": "same_league_prior_actual_OOF_NLL_and_Brier_improve_hits_draw_TP_nonworse_draw_FP_nonincrease",
    "two_chronological_halves": "hits_nonworse_and_NLL_Brier_nonworse_each",
    "selection_objective": "prior_NLL_then_Brier_then_name",
    "probability_only_gain_permitted": True,
    "same_day_excluded": True,
    "retrospective_best": "descriptive_no_acceptance_no_future_selection_claim",
    "policy_requested_after_candidate_results_observed": True,
    "previously_observed_cohort": True, "untouched_holdout": False,
    "future_config": "research_route_only_not_production_activation",
    "production_activation": False,
}


def read(p):
    return json.loads(Path(p).read_text())


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def dump(p, value):
    Path(p).write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)+"\n")


def top(p):
    return max(range(3), key=p.__getitem__)


def metric(rows, arm):
    if not rows:
        return {"rows": 0}
    n = len(rows)
    return {"rows": n, "hits": sum(top(r["arms"][arm]) == r["label"] for r in rows),
            "nll": math.fsum(-math.log(r["arms"][arm][r["label"]]) for r in rows)/n,
            "brier": math.fsum(math.fsum((v-int(k == r["label"]))**2
                              for k, v in enumerate(r["arms"][arm])) for r in rows)/n,
            "draw_hits": sum(top(r["arms"][arm]) == r["label"] == 1 for r in rows),
            "draw_false_positives": sum(top(r["arms"][arm]) == 1 and r["label"] != 1 for r in rows)}


def inputs():
    rows, source_hashes, bindings = {}, {}, {}
    for stage, folder in SOURCES.items():
        directory = WORK/folder
        if read(directory/"verification.json")["status"] != "PASS":
            raise ValueError("candidate_verification_required:"+stage)
        for filename, expected in read(directory/"manifest.json")["files"].items():
            if digest(directory/filename) != expected:
                raise ValueError("candidate_hash_changed:"+filename)
        for p in (directory/"predictions.json", directory/"folds.json",
                  directory/"latest_models.json", directory/"verification.json", directory/"manifest.json"):
            source_hashes[str(p)] = digest(p)
        for r in read(directory/"predictions.json"):
            if r["id"] not in rows:
                rows[r["id"]] = {k: r[k] for k in (
                    "id", "league", "date", "label", "weak", "admitted", "event", "initial_final_switch")}
                rows[r["id"]]["arms"] = {"base": r["arms"]["base"]}
            else:
                assert all(rows[r["id"]][k] == r[k] for k in (
                    "league", "date", "label", "weak", "admitted", "event", "initial_final_switch"))
                assert rows[r["id"]]["arms"]["base"] == r["arms"]["base"]
            for arm, p in r["arms"].items():
                if arm in ("base", "prequential_selected"):
                    continue
                name = stage+":"+arm
                rows[r["id"]]["arms"][name] = p
                bindings[name] = {"source": folder, "arm": arm}
    ordered = sorted(rows.values(), key=lambda r: (r["league"], r["date"], r["id"]))
    source_hashes[str(Path(__file__))] = digest(__file__)
    assert len(ordered) == len(rows) == 257
    assert all(set(r["arms"]) == {"base", *bindings} for r in ordered)
    return ordered, bindings, source_hashes


def quality(m, b, strict=False):
    return (m["hits"] >= b["hits"] and m["draw_hits"] >= b["draw_hits"]
            and m["draw_false_positives"] <= b["draw_false_positives"]
            and m["nll"] <= b["nll"]+1e-12 and m["brier"] <= b["brier"]+1e-12
            and (not strict or (m["nll"] < b["nll"]-1e-12 and m["brier"] < b["brier"]-1e-12)))


def select(prior, names):
    prior = [r for r in prior if r["admitted"]]
    if len(prior) < 20:
        return "base", {"reason": "prior_rows_insufficient", "prior_rows": len(prior)}
    days = sorted({r["date"] for r in prior})
    split = min(days[1:], key=lambda d: abs(sum(r["date"] < d for r in prior)-len(prior)/2))
    halves = [[r for r in prior if r["date"] < split], [r for r in prior if r["date"] >= split]]
    base = metric(prior, "base")
    good, evidence = [], {}
    for name in names:
        count = sum(max(abs(a-b) for a, b in zip(r["arms"][name], r["arms"]["base"])) > 1e-12 for r in prior)
        m = metric(prior, name)
        passed = count >= 5 and quality(m, base, True) and all(
            quality(metric(h, name), metric(h, "base")) for h in halves)
        evidence[name] = {"changed_probability_rows": count, "passed": passed,
                          "metric": m, "half_metrics": [metric(h, name) for h in halves]}
        if passed:
            good.append((m["nll"], m["brier"], name))
    return (min(good)[2] if good else "base"), {
        "reason": "prior_league_probability_quality_gate" if good else "no_prior_qualified_branch",
        "prior_rows": len(prior), "prior_ids": [r["id"] for r in prior],
        "half_split_date": split, "baseline_metric": base,
        "qualified": [g[2] for g in good], "evidence": evidence}


def replay(rows, bindings):
    predictions, folds = [], []
    for league, day in sorted({(r["league"], r["date"]) for r in rows}):
        prior = [r for r in rows if r["league"] == league and r["date"] < day]
        selected, receipt = select(prior, bindings)
        targets = [r for r in rows if r["league"] == league and r["date"] == day]
        folds.append({"league": league, "date": day, "selected": selected, "receipt": receipt,
                      "target_ids": [r["id"] for r in targets]})
        for r in targets:
            p = r["arms"][selected] if r["weak"] and r["admitted"] else r["arms"]["base"]
            predictions.append({k: r[k] for k in ("id", "league", "date", "label", "weak", "admitted", "event")} |
                               {"arms": {"base": r["arms"]["base"], "selected": p}, "selected": selected})
    return predictions, folds


def interval(rows, name):
    days = sorted({r["date"] for r in rows})
    counts = np.array([sum(r["date"] == d for r in rows) for d in days])
    losses = np.array([math.fsum(math.log(r["arms"]["base"][r["label"]])-
                               math.log(r["arms"][name][r["label"]]) for r in rows if r["date"] == d)
                       for d in days])
    weights = np.random.default_rng(20261102).integers(0, len(days), (5000, len(days)))
    values = losses[weights].sum(1)/counts[weights].sum(1)
    return {"delta_NLL": float(losses.sum()/counts.sum()), "date_cluster95": np.quantile(values, [.025, .975]).tolist()}


def run(out):
    if out.exists():
        raise ValueError("output_must_be_new")
    rows, bindings, hashes = inputs()
    out.mkdir()
    dump(out/"registration.json", POLICY | {"source_hashes": hashes})
    predictions, folds = replay(rows, bindings)
    dump(out/"predictions.json", predictions)
    dump(out/"folds.json", folds)
    latest, observed, composite = {}, {}, []
    cutoff = (date.fromisoformat(max(r["date"] for r in rows))+timedelta(days=1)).isoformat()
    for league in sorted({r["league"] for r in rows}):
        subset = [r for r in rows if r["league"] == league]
        baseline = metric(subset, "base")
        # The observed league winner is a descriptive comparison only.
        candidates = [(metric(subset, n)["nll"], metric(subset, n)["brier"], n)
                      for n in bindings if quality(metric(subset, n), baseline, True)]
        winner = min(candidates)[2] if candidates else "base"
        observed[league] = {"branch": winner, "baseline": baseline,
                            "candidate": metric(subset, winner),
                            "interval": interval(subset, winner),
                            "probability_changed_rows": sum(
                                max(abs(a-b) for a, b in zip(r["arms"][winner], r["arms"]["base"])) > 1e-12
                                for r in subset)}
        selected, receipt = select(subset, bindings)
        model = None
        if selected != "base":
            binding = bindings[selected]
            model_path = WORK/binding["source"]/"latest_models.json"
            model = {"path": str(model_path), "sha256": digest(model_path),
                     "league": league, "arm": binding["arm"], "cutoff": cutoff}
        latest[league] = {"branch": selected, "model": model, "receipt": receipt,
                          "as_of_date": cutoff, "research_only": True}
        composite.extend({**r, "arms": {"base": r["arms"]["base"],
                                       "selected": r["arms"][winner]}} for r in subset)
    dump(out/"latest_league_research_routes.json", latest)
    summary = {
        "observed_league_best": observed,
        "observed_composite": {"base": metric(composite, "base"), "selected": metric(composite, "selected")},
        "actual_prequential": {"base": metric(predictions, "base"), "selected": metric(predictions, "selected")},
        "prequential_interval": interval(predictions, "selected"),
        "leagues": {l: {n: metric([r for r in predictions if r["league"] == l], n)
                       for n in ("base", "selected")} for l in latest},
        "selection_counts": dict(Counter(r["selected"] for r in predictions)),
        "probability_changed_targets": sum(r["arms"]["selected"] != r["arms"]["base"] for r in predictions),
        "new_hits": [r["id"] for r in predictions if top(r["arms"]["selected"]) == r["label"]
                     and top(r["arms"]["base"]) != r["label"]],
        "lost_hits": [r["id"] for r in predictions if top(r["arms"]["selected"]) != r["label"]
                      and top(r["arms"]["base"]) == r["label"]],
    }
    dump(out/"summary.json", summary)
    print(json.dumps({"observed": observed, "actual": summary["actual_prequential"],
                      "counts": summary["selection_counts"],
                      "latest_routes": {l: r["branch"] for l, r in latest.items()}}, ensure_ascii=False, indent=2))


def verify(out):
    rows, bindings, hashes = inputs()
    assert hashes == read(out/"registration.json")["source_hashes"]
    actual, folds = replay(rows, bindings)
    assert actual == read(out/"predictions.json") and folds == read(out/"folds.json")
    checks = 0
    for f in folds:
        poisoned = copy.deepcopy(rows)
        for r in poisoned:
            if r["date"] >= f["date"]:
                r["label"] = (r["label"]+1) % 3
        prior = [r for r in poisoned if r["league"] == f["league"] and r["date"] < f["date"]]
        branch, receipt = select(prior, bindings)
        assert branch == f["selected"] and receipt == f["receipt"]
        checks += 1
    for r in actual:
        if not r["weak"] or not r["admitted"]:
            assert r["arms"]["selected"] == r["arms"]["base"]
        assert abs(sum(r["arms"]["selected"])-1) < 1e-12
    summary = read(out/"summary.json")
    for arm in ("base", "selected"):
        independent_hits = sum(max(range(3), key=lambda k: r["arms"][arm][k]) == r["label"] for r in actual)
        independent_nll = sum(-math.log(r["arms"][arm][r["label"]]) for r in actual)/len(actual)
        assert independent_hits == summary["actual_prequential"][arm]["hits"]
        assert abs(independent_nll-summary["actual_prequential"][arm]["nll"]) < 1e-12
    # Latest mapping is independently read back against the qualified candidate set.
    routes = read(out/"latest_league_research_routes.json")
    for league, entry in routes.items():
        expected, receipt = select([r for r in rows if r["league"] == league], bindings)
        assert entry["branch"] == expected and entry["receipt"] == receipt
        if entry["model"]:
            assert digest(entry["model"]["path"]) == entry["model"]["sha256"]
    result = {"status": "PASS", "folds": len(folds), "future_same_day_poison_checks": checks,
              "targets": len(actual), "source_candidates": len(bindings), "nonweak_preserved": True,
              "after_kickoff_targets_preserved": True, "latest_route_readbacks": len(routes),
              "source_training_verified": True, "production_activation": False,
              "policy_devised_on_previously_observed_cohort": True}
    dump(out/"verification.json", result)
    dump(out/"manifest.json", {"files": {p.name: digest(p) for p in sorted(out.iterdir())
                                        if p.is_file() and p.name != "manifest.json"}})
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    (verify if args.verify else run)(args.output)
