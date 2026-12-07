"""Independent vectorized verification of actual D0 inputs and exported results."""
import argparse
import collections
import csv
import hashlib
import itertools
import json
from pathlib import Path

import numpy as np


def load(path):
    return json.loads(Path(path).read_text())


def file_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--source", required=True)
    args = parser.parse_args()
    root = Path(args.source)
    output = load(root/"results.json")
    records = load(root/"development_records.json")
    assert len(records) == len({r["id"] for r in records}) == 215
    for path, expected in output["source_sha256"].items():
        assert file_hash(path) == expected, "input_or_runner_changed:"+path
    p, j, c = [np.array([r["prematch_inputs"][k] for r in records]) for k in ("p","j","c")]
    labels = np.array([r["label"] for r in records])
    primary = p.argmax(axis=1)
    assert np.allclose(p.sum(axis=1), 1, rtol=0, atol=1e-12)
    assert np.array_equal(primary,np.array([r["prematch_inputs"]["primary"] for r in records]))
    original = np.argsort(-p,axis=1,kind="stable")[:,:2]
    b = np.array([[i for i in range(3) if i != a][0] for a in primary])
    d = np.array([[i for i in range(3) if i != a][1] for a in primary])
    index = np.arange(len(records))
    u, v, w = [np.clip(x[index,b]/(x[index,b]+x[index,d]),1e-6,1-1e-6)
               for x in (p,j,c)]
    # Cross-ratio arithmetic is independent of the runner's logit implementation.
    odds = u/(1-u)*(v/(1-v)/(w/(1-w)))**.25
    q = odds/(1+odds)
    qref = .75*u+.25*v
    formula_checks = invariant_checks = 0
    for k,r in enumerate(records):
        for arm,qs in (("A1",q),("A2",qref)):
            expected = {int(primary[k]), int(b[k] if qs[k]>.5 else d[k])}
            if qs[k] == .5:
                expected = set(original[k])
            assert expected == set(r["mechanism"][arm]["selections"]),r["id"]
            assert abs(qs[k]-r["mechanism"][arm]["score"]["q"]) < 1e-12
            formula_checks += 2
        pre = r["prematch_inputs"]
        for arm in ("B1","B2"):
            expected = set(original[k])
            if (r["league"]=="la_liga" and primary[k]!=1 and 1 not in expected
                    and pre["p"][1]>=.25 and pre["asian_line"] is not None
                    and abs(pre["asian_line"])<=.25 and pre["totals_line"] is not None
                    and pre["totals_line"]<=2.75):
                other = next(a for a in expected if a!=primary[k])
                ratios = [x[k,1]/(x[k,1]+x[k,other]) for x in (p,j,c)]
                ratios = [min(1-1e-6,max(1e-6,z)) for z in ratios]
                x,y,z = ratios
                od = x/(1-x)*(y/(1-y)/(z/(1-z)))**.25
                score = od/(1+od) if arm=="B1" else x
                if score>=.51:
                    expected = {int(primary[k]),1}
            assert expected == set(r["mechanism"][arm]["selections"]),r["id"]
            formula_checks += 1
        for layer in ("mechanism","reconstructed_current_policy"):
            base = r[layer]["baseline"]
            for arm in ("A1","A2","B1","B2"):
                candidate = r[layer][arm]["selections"]
                assert int(primary[k]) in candidate
                assert len(candidate)==len(base)
                if layer == "reconstructed_current_policy":
                    assert set(r[layer]["mandatory"]).issubset(candidate)
                if primary[k]==1 or (arm.startswith("B") and 1 in base):
                    assert 1 in candidate
                invariant_checks += 3
        assert not any(k in pre for k in ("label","goals","actual","result"))
        raw = json.dumps(pre,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
        assert hashlib.sha256(raw).hexdigest()==r["selector_input_sha256"]
    stat_checks = 0
    for layer in ("mechanism","reconstructed_current_policy"):
        for league, arms in output["measurements"][layer].items():
            queue = records if league=="all" else [r for r in records if r["league"]==league]
            for arm, expected in arms.items():
                before=np.array([r["label"] in r[layer]["baseline"] for r in queue],int)
                after=np.array([r["label"] in r[layer][arm]["selections"] for r in queue],int)
                change=after-before
                assert int(before.sum())==expected["baseline_covered"]
                assert int(after.sum())==expected["candidate_covered"]
                assert int((change==1).sum())==expected["gain"]
                assert int((change==-1).sum())==expected["loss"]
                day=collections.OrderedDict()
                for r,ch in zip(queue,change):
                    day.setdefault(r["date"],[]).append(int(ch))
                totals=np.array([sum(v) for v in day.values()],float)
                counts=np.array([len(v) for v in day.values()],float)
                rng=np.random.default_rng(20261106)
                selections=rng.integers(0,len(day),(10000,len(day)))
                means=totals[selections].sum(axis=1)/counts[selections].sum(axis=1)
                ci=np.percentile(means,[2.5,97.5])
                assert np.allclose(ci,expected["date_bootstrap_95"],rtol=0,atol=1e-12)
                active=totals[totals!=0]
                exact=[abs(sum(s*v for s,v in zip(signs,active)))
                       for signs in itertools.product((-1,1),repeat=len(active))]
                value=sum(v>=abs(change.sum())-1e-12 for v in exact)/len(exact)
                assert abs(value-expected["date_sign_p"])<1e-12
                stat_checks+=6
    with (root/"paired_outcomes.csv").open(encoding="utf-8-sig",newline="") as f:
        exported=list(csv.DictReader(f))
    assert len(exported)==len(records)*8
    acceptance={
        "schema":"second_option_laliga_acceptance_v1",
        "evaluation_class":"D0_POSTHOC_DEVELOPMENT",
        "independent_confirmation_evaluable_n":0,
        "protocol_main_acceptance":"NOT_EVALUABLE",
        "reason":[
            "historical_targets_are_development_not_new_independent_freezes",
            "historical_original_full_execution_policy_missing",
            "no_replaceable_double_under_reconstructed_current_policy",
            "T30_capture_and_complete_baseline_fields_not_ready"],
        "development_signals":{
            "A1_net_covered":2,"A1_net_gain_rate":2/215,
            "A1_all_date95":output["measurements"]["mechanism"]["all"]["A1"]["date_bootstrap_95"],
            "A1_main_development_Holm_p":{
                key:output["measurements"]["mechanism"][league][arm]["development_holm_p"]
                for key,league,arm in (("A1_premier_league","premier_league","A1"),
                    ("A1_la_liga","la_liga","A1"),("B1_la_liga","la_liga","B1"))},
            "B1_actual_swaps":0,
            "B1_conclusion":"no_effect_on_development_queue_not_a_proven_fix"},
        "production_activation":False,"changed_model_probabilities":False}
    verification={
        "status":"PASS","targets":len(records),"source_hash_checks":len(output["source_sha256"]),
        "independent_formula_checks":formula_checks,"invariant_checks":invariant_checks,
        "independent_statistics_checks":stat_checks,"csv_rows":len(exported),
        "label_free_selector_inputs":True,
        "original_policy_not_fabricated":all(not r["historical_original_selection_policy_available"]
                                           for r in records)}
    (root/"acceptance.json").write_text(json.dumps(acceptance,ensure_ascii=False,indent=2)+"\n")
    (root/"verification.json").write_text(json.dumps(verification,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(verification,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
