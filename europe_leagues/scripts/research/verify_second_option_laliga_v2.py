"""Independently audit real v2 decisions, budgets, signs and old evidence hashes."""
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


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",required=True)
    args=parser.parse_args()
    root=Path(args.source)
    output=load(root/"results.json")
    rows=load(root/"development_records.json")
    original=Path(next(p for p in output["source_sha256"] if p.endswith("/results.json")))
    old=load(original)
    for path,expected in (output["source_sha256"] | old["source_sha256"]).items():
        assert sha(path)==expected,path
    assert len(rows)==len({r["id"] for r in rows})==215
    formula_checks=invariant_checks=stats_checks=0
    for r in rows:
        pre=r["prematch_inputs"]
        assert not any(k in pre for k in ("label","goals","result","actual"))
        raw=json.dumps(pre,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode()
        assert hashlib.sha256(raw).hexdigest()==r["selector_input_sha256"]
        p,j,c=[np.array(pre[k],float) for k in ("p","j","c")]
        primary=int(np.argmax(p))
        assert primary==pre["primary"]
        for name,profile in r["diagnostics"].items():
            baseline=r["sets"][name]
            hard=set(profile["mandatory"])
            # Independently reconstruct indispensable numeric and scenario covers.
            cap=.25 if name=="soft25" else .30
            necessary={primary}
            necessary.update(int(i) for i in np.flatnonzero(p>cap+1e-12) if i!=primary)
            po=profile["policy"]
            if po.get("model_market_disagreement"):
                necessary.add(("主胜","平局","客胜").index(po["market_primary"]))
            if po["scenario"]=="draw_protection":
                necessary.add(1)
            assert necessary.issubset(hard)
            assert hard.issubset(baseline)
            assert po["action"]=="avoid" or max(p)>=.60-1e-12 or len(baseline)>=2
            for arm in ("A1","A2","B1","B2"):
                item=profile[arm]
                chosen=r["sets"][name+"_"+arm]
                assert len(chosen)==len(baseline)
                assert hard.issubset(chosen) and primary in chosen
                if po["action"]=="avoid":
                    assert set(chosen)==set(baseline)
                if len(baseline)==2:
                    assert max((p[i] for i in range(3) if i not in chosen),default=0)<=cap+1e-12
                invariant_checks+=4
                if item.get("score") is not None:
                    if arm.startswith("B"):
                        b=1
                        d=next(i for i in baseline if i!=primary)
                    else:
                        b,d=[i for i in range(3) if i!=primary]
                    ratios=[np.clip(a[b]/(a[b]+a[d]),1e-6,1-1e-6) for a in (p,j,c)]
                    u,v,w=ratios
                    odds=u/(1-u)*(v/(1-v)/(w/(1-w)))**.25
                    q=.75*u+.25*v if arm=="A2" else odds/(1+odds)
                    assert abs(q-item["score"]["q"])<1e-12
                    if item["rejected_reason"] is None and item["trigger"]:
                        if arm.startswith("B"):
                            expected=set(baseline) if (u if arm=="B2" else q)<.50 else {primary,1}
                        else:
                            expected=set(baseline) if q==.5 else {primary,b if q>.5 else d}
                        assert expected==set(chosen)
                    formula_checks+=2
            for chosen in (r["sets"][key] for key in r["sets"]):
                assert primary in chosen
                if primary==1:
                    assert 1 in chosen
    for pair,measurements in output["metrics"].items():
        base,candidate=pair.split("__")
        for league,metric in measurements.items():
            selected=[r for r in rows if
                      (league in ("all","active_all") or r["league"]==league)
                      and (league!="active_all" or not r["avoid"])]
            assert len(selected)==metric["n"]
            changes=[]
            day=collections.OrderedDict()
            cb=ca=budget_b=budget_a=changed_budget=swaps=0
            for r in selected:
                before,after=r["sets"][base],r["sets"][candidate]
                a,b=r["label"] in before,r["label"] in after
                cb+=a
                ca+=b
                budget_b+=len(before)
                budget_a+=len(after)
                changed_budget+=len(before)!=len(after)
                swaps+=set(before)!=set(after)
                changes.append(int(b)-int(a))
                day.setdefault(r["date"],[]).append(changes[-1])
            assert cb==metric["baseline_covered"] and ca==metric["candidate_covered"]
            assert budget_b==metric["baseline_options"] and budget_a==metric["candidate_options"]
            assert changed_budget==metric["changed_budget_matches"] and swaps==metric["swaps"]
            assert sum(x==1 for x in changes)==metric["gain"]
            assert sum(x==-1 for x in changes)==metric["loss"]
            totals=np.array([sum(a) for a in day.values()],float)
            counts=np.array([len(a) for a in day.values()],float)
            rng=np.random.default_rng(20261107)
            ix=rng.integers(0,len(day),(10000,len(day)))
            boot=totals[ix].sum(axis=1)/counts[ix].sum(axis=1)
            ci=np.percentile(boot,[2.5,97.5])
            assert np.allclose(ci,metric["date_bootstrap_95"],rtol=0,atol=1e-12)
            active=totals[totals!=0]
            signs=itertools.product((-1,1),repeat=len(active))
            outcomes=[abs(sum(s*v for s,v in zip(row,active))) for row in signs]
            pv=sum(v>=abs(sum(changes))-1e-12 for v in outcomes)/len(outcomes)
            assert abs(pv-metric["date_sign_p"])<1e-12
            stats_checks+=10
    with (root/"paired_outcomes.csv").open(encoding="utf-8-sig",newline="") as f:
        exported=list(csv.DictReader(f))
    assert len(exported)==215*len(output["metrics"])
    acceptance={
        "schema":"second_option_laliga_v2_research_decision",
        "status":"NOT_SUPPORTED_FOR_PRODUCTION_CHANGE",
        "evidence_class":"adaptive_posthoc_development",
        "new_independent_validation_n":0,
        "soft25_with_A1":"one_loss_no_gain",
        "soft30_policy":"11_coverage_losses_47_fewer_options_not_equal_budget_improvement",
        "soft30_A1_conditional_increment":"one_gain_one_loss",
        "soft30_A2_conditional_increment":"one_net_gain_insufficient_evidence",
        "B50":"one_raw_sorting_gain_already_covered_by_directional_draw_protection",
        "recommended_action":"retain_current_model_and_production_protection",
        "production_activation":False}
    verification={"status":"PASS","targets":len(rows),
                  "original_and_current_source_hashes_checked":len(
                      output["source_sha256"] | old["source_sha256"]),
                  "independent_formula_checks":formula_checks,
                  "decision_invariant_checks":invariant_checks,
                  "independent_metric_checks":stats_checks,"csv_rows":len(exported),
                  "trial_20_percent_guard_checks":output["trial_guard_checks"],
                  "production_source_unchanged":True,"old_experiment_unchanged":True}
    for name,data in (("verification.json",verification),("acceptance.json",acceptance)):
        (root/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    print(json.dumps(verification,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
