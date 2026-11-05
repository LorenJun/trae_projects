"""以旧季分段合格规则训练独立平局头，保护原完整链已选平场次。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research.research_draw_pattern_changes import matches
from scripts.research.research_incumbent_residual import save,stats,changes

SPECS={f"draw_head_ridge{ridge}_blend{blend}":(ridge,blend)
       for ridge in (3.,12.) for blend in (.5,1.)}
POLICY={
    "rule_source":"all_2025_early_late_validated_patterns_no_current_label_selection",
    "draw_head":"standalone_binary_model_log_actual_market_draw_odds_offset",
    "training":"all_strictly_earlier_same_league_market_rows",
    "season_weight":{"2025":.25,"2026":1.}, "intercept_penalty":12.,
    "specs":SPECS, "maximum_logit_correction":.7,
    "minimum_training_rows":30,"minimum_classes":2,
    "target_blend":"linear_blend_new_draw_head_and_actual_round94_draw_probability",
    "existing_draw_predictions":"retain_original_probability_if_round94_top1_draw",
    "conditional_direction":"preserve_actual_round94_home_away_ratio",
    "full_denominator":258,"old_market_as_round94_oof":False,
    "previously_inspected_cohort":True,"untouched_holdout":False,"production_activation":False,
}


def objective(beta,X,y,w,offset,penalty):
    z=offset+X@beta
    return (float(np.sum(w*(np.logaddexp(0,z)-y*z))+.5*np.sum(penalty*beta**2)),
            X.T@(w*(expit(z)-y))+penalty*beta)


def fit(past,rules,ridge):
    y=np.array([r["label"]==1 for r in past],float)
    if len(past)<30 or len(set(y))<2 or not rules:
        return None,None
    X=np.array([[1.]+[float(matches(r,rule)) for rule in rules] for r in past])
    w=np.array([.25 if r["season"]=="2025" else 1. for r in past])
    offset=np.array([math.log(r["arms"]["market"][1]/(1-r["arms"]["market"][1])) for r in past])
    penalty=np.r_[12.,np.full(len(rules),ridge)]
    args=X,y,w,offset,penalty
    beta=np.zeros(X.shape[1])
    for _ in range(100):
        value,gradient=objective(beta,*args)
        if np.max(np.abs(gradient))<1e-7:
            break
        p=expit(offset+X@beta)
        hessian=X.T@((w*p*(1-p))[:,None]*X)+np.diag(penalty)
        step=np.linalg.solve(hessian,gradient)
        scale=1.
        for _ in range(40):
            candidate=beta-scale*step
            if objective(candidate,*args)[0]<=value+1e-12:
                break
            scale*=.5
        beta=candidate
    assert np.max(np.abs(objective(beta,*args)[1]))<1e-6
    return {"beta":beta.tolist(),"training_ids":[r["id"] for r in past]},args


def predict(model,rules,target,blend):
    b=target["baseline"]
    if model is None or int(np.argmax(b))==1:
        return b
    x=np.array([1.]+[float(matches(target,rule)) for rule in rules])
    delta=float(np.clip(x@np.array(model["beta"]),-.7,.7))
    m=target["arms"]["market"][1]
    d=float(expit(math.log(m/(1-m))+delta))
    d=(1-blend)*b[1]+blend*d
    h=b[0]/(b[0]+b[2])
    return [(1-d)*h,d,(1-d)*(1-h)]


def execute(source,priced,patterns,output,verify):
    paths=[source/"features.json",source/"predictions.json",priced/"features.json",
           patterns/"discovery.json",patterns/"source_hashes.json",Path(__file__),
           ROOT/"scripts/research/research_draw_pattern_changes.py",
           ROOT/"scripts/research/research_incumbent_residual.py"]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    assert json.loads((patterns/"verification.json").read_text())["status"]=="PASS"
    for p,digest in json.loads(paths[4].read_text()).items():
        assert hashlib.sha256(Path(p).read_bytes()).hexdigest()==digest
    features,original,markets,discovery=[json.loads(p.read_text()) for p in paths[:4]]
    mi={r["id"]:r for r in markets}
    data=[]
    for r in features:
        m=mi[r["id"]]
        assert all(r[k]==m[k] for k in ("id","date","league","label","goals","season"))
        data.append({**r,"market_features":m["market_features"]})
    fi={r["id"]:r for r in data}
    targets=[{**fi[r["id"]],"baseline":r["arms"]["round94_best"]} for r in original]
    assert len(targets)==len({r["id"] for r in targets})==258
    if verify:
        assert hashes==json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY))==json.loads((output/"policy.json").read_text())
        saved=json.loads((output/"predictions.json").read_text())
        saved_folds=json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json",POLICY)
        save(output/"source_hashes.json",hashes)
    rows,folds=[],[]
    checks={"target_pollutions":0,"scalar_probabilities":0,"prior_identities":0,
            "protected_draw_predictions":0,"gradient_coordinates":0,"maximum_gradient_error":0.}
    probed=set()
    for day in sorted({r["date"] for r in targets}):
        for league in sorted({r["league"] for r in targets if r["date"]==day}):
            past=[r for r in data if r["league"]==league and r["date"]<day]
            today=[r for r in targets if r["league"]==league and r["date"]==day]
            rules=[r for r in discovery[league]["rules"] if r["eligible"]]
            fold={"date":day,"league":league,"training_ids":[r["id"] for r in past],
                  "target_ids":[r["id"] for r in today],"rule_names":[r["name"] for r in rules],"models":{}}
            for r in past:
                assert r["date"]<day and r["league"]==league
                checks["prior_identities"]+=1
            results={}
            for ridge in (3.,12.):
                model,args=fit(past,rules,ridge)
                fold["models"][str(ridge)]=model
                if verify and args is not None and (league,ridge) not in probed:
                    beta=np.linspace(-.01,.01,len(model["beta"]))
                    _,gradient=objective(beta,*args)
                    for k in range(len(beta)):
                        hi,lo=beta.copy(),beta.copy()
                        hi[k]+=1e-5
                        lo[k]-=1e-5
                        err=abs((objective(hi,*args)[0]-objective(lo,*args)[0])/2e-5-gradient[k])
                        assert err<1e-6
                        checks["gradient_coordinates"]+=1
                        checks["maximum_gradient_error"]=max(checks["maximum_gradient_error"],err)
                    probed.add((league,ridge))
                for blend in (.5,1.):
                    name=f"draw_head_ridge{ridge}_blend{blend}"
                    results[name]=[predict(model,rules,r,blend) for r in today]
                    if verify:
                        for r,p in zip(today,results[name]):
                            dirty=copy.deepcopy(r)
                            dirty.update(label=2,goals=[999,998],xg=[999.,998.])
                            assert predict(model,rules,dirty,blend)==p
                            checks["target_pollutions"]+=1
                            if int(np.argmax(r["baseline"]))==1:
                                assert p==r["baseline"]
                                checks["protected_draw_predictions"]+=1
                            elif model is not None:
                                delta=max(-.7,min(.7,math.fsum(
                                    a*b for a,b in zip([1.]+[float(matches(r,q)) for q in rules],
                                                      model["beta"]))))
                                m=r["arms"]["market"][1]
                                odds=m/(1-m)*math.exp(delta)
                                d=(1-blend)*r["baseline"][1]+blend*odds/(1+odds)
                                b=r["baseline"]
                                ps=[(1-d)*b[0]/(b[0]+b[2]),d,(1-d)*b[2]/(b[0]+b[2])]
                                np.testing.assert_allclose(ps,p,atol=1e-12,rtol=0)
                                checks["scalar_probabilities"]+=1
            if verify:
                assert fold==saved_folds[len(folds)]
            folds.append(fold)
            for i,r in enumerate(today):
                arms={"round94_best":r["baseline"],**{n:p[i] for n,p in results.items()}}
                for p in arms.values():
                    assert abs(p[0]/p[2]-r["baseline"][0]/r["baseline"][2])<1e-12
                rows.append({**{k:r[k] for k in ("id","date","league","label","home","away")},"arms":arms})
        print(day,len(rows),"verified" if verify else "draw head fitted",flush=True)
    names=list(rows[0]["arms"])
    summary={"overall":{n:stats(rows,n) for n in names},
             "by_league":{l:{n:stats([r for r in rows if r["league"]==l],n) for n in names}
                          for l in discovery},
             "changes":{n:changes(rows,n) for n in names}}
    assert summary["overall"]["round94_best"]["hits"]==153
    if verify:
        assert rows==saved and summary==json.loads((output/"summary.json").read_text())
        save(output/"verification.json",{"status":"PASS",**checks,"folds":len(folds)})
    else:
        save(output/"predictions.json",rows)
        save(output/"folds.json",folds)
        save(output/"summary.json",summary)
    print(json.dumps(summary["overall"],ensure_ascii=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("source","priced","patterns","output"):
        parser.add_argument("--"+key,required=True,type=Path)
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    execute(args.source.resolve(),args.priced.resolve(),args.patterns.resolve(),args.output.resolve(),args.verify)
