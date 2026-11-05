"""旧季分段发现高平局数据变化，本季真实完整链前序误差修正。"""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.special import expit
from scripts.research.research_incumbent_residual import save, stats, changes

NAMES = [
    "market_draw", "market_balance_gap", "asian_depth", "totals_line",
    "draw_probability_change", "totals_line_change", "asian_depth_change",
    "expected_goals_gap", "expected_goals_total", "recent_goals_gap",
    "recent_goals_total", "pace_change", "balance_gap_change",
    "joint_attack_change", "joint_defense_change", "joint_npxg_change",
    "joint_npxga_change", "joint_pressing_change", "joint_deep_change",
    "conversion_gap",
]
LABELS = [
    "真实盘口平局概率", "欧赔主客概率差", "亚盘绝对深度", "真实大小球线",
    "平赔隐含概率变化", "大小球升降盘", "亚盘绝对深度变化",
    "预计进球主客差", "预计总进球", "近期预计进球主客差",
    "近期预计总进球", "近期总进球预期变化", "近期强弱差收窄/扩大",
    "双方进攻变化合计", "双方防守失球预期变化合计", "双方非点球xG变化合计",
    "双方非点球失球xG变化合计", "双方压迫指标变化合计", "双方深度进攻变化合计",
    "近期进球转化率差",
]
SPECS = {f"pattern_{mode}_prior{prior}": (mode, prior)
         for mode in ("raise", "signed") for prior in (4., 12.)}
POLICY = {
    "features":dict(zip(NAMES, LABELS)), "specs":SPECS,
    "discovery":"2025_same_league_first60percent_dates_train_last40percent_validate",
    "bin_edges":"early_old_season_tertiles_only_missing_values_excluded",
    "old_pattern_minimum_rows":[15, 10],
    "pattern_requirement":"draw_rate_above_segment_base_and_mean_market_draw_in_both_segments",
    "maximum_patterns_per_league":3,
    "ranking":"minimum_segment_excess_above_market_then_validation_support_then_fixed_order",
    "rule_interactions":[["market_balance_gap","totals_line"],
                         ["balance_gap_change","pace_change"]],
    "correction_training":"same_league_actual_current_round94_OOF_before_target_beijing_day_only",
    "correction_rows":"union_of_current_past_matches_matching_target_triggered_patterns_no_duplicates",
    "minimum_correction_rows":8, "minimum_correction_draws":2,
    "loss":"sum_binary_log_loss_on_actual_round94_draw_offset_plus_prior_delta_squared_over2",
    "maximum_absolute_log_odds_shift":.5,
    "conditional_home_away":"preserve_actual_round94_ratio",
    "full_target_denominator":258, "old_market_to_round94_error_transfer":False,
    "previously_inspected_cohort":True, "untouched_holdout":False,
    "production_activation":False,
}


def vector(r):
    x, m = r["change_features"], r["market_features"]
    v = [m[1], abs(m[0]-m[2]), abs(m[6]), m[8], m[4], m[9],
         abs(m[6])-abs(m[6]-m[7]), abs(x[50]), x[51], abs(x[54]), x[55],
         x[55]-x[51], abs(x[54])-abs(x[50]), x[2]+x[18], x[3]+x[19],
         x[68]+x[92], x[69]+x[93], x[70]+x[94], x[72]+x[96], abs(x[58])]
    assert len(v) == len(NAMES)
    return v


def matches(r, rule):
    v = vector(r)
    for field, bucket, edges in rule["conditions"]:
        value = v[field]
        if not math.isfinite(value) or int(np.searchsorted(edges, value, side="right")) != bucket:
            return False
    return True


def bucket_stats(rows):
    n = len(rows)
    return {"n":n, "draws":sum(r["label"]==1 for r in rows),
            "draw_rate":sum(r["label"]==1 for r in rows)/n if n else None,
            "mean_market_draw":math.fsum(r["arms"]["market"][1] for r in rows)/n if n else None}


def discover(old):
    days = sorted({r["date"] for r in old})
    cut = days[max(1,int(len(days)*.6))]
    early, late = [r for r in old if r["date"]<cut], [r for r in old if r["date"]>=cut]
    assert len(early)>=30 and len(late)>=30
    early_base, late_base = bucket_stats(early), bucket_stats(late)
    a = np.array([vector(r) for r in early])
    edges = []
    for j in range(len(NAMES)):
        valid = a[:,j][np.isfinite(a[:,j])]
        edges.append(np.unique(np.quantile(valid,[1/3,2/3])).tolist() if len(valid) else [])
    rules = []
    for j,name in enumerate(NAMES):
        for bucket in range(len(edges[j])+1):
            rules.append({"name":f"{name}_bin{bucket}",
                          "conditions":[[j,bucket,edges[j]]]})
    for pair in POLICY["rule_interactions"]:
        j,k = [NAMES.index(n) for n in pair]
        # Fixed low-low interaction; no outcome-driven threshold search.
        rules.append({"name":"_low_and_".join(pair),
                      "conditions":[[j,0,edges[j]],[k,0,edges[k]]]})
    for order,rule in enumerate(rules):
        e = bucket_stats([r for r in early if matches(r,rule)])
        l = bucket_stats([r for r in late if matches(r,rule)])
        eligible = (e["n"]>=15 and l["n"]>=10 and
                    e["draw_rate"]>max(early_base["draw_rate"],e["mean_market_draw"]) and
                    l["draw_rate"]>max(late_base["draw_rate"],l["mean_market_draw"]))
        strength = (min(e["draw_rate"]-e["mean_market_draw"],
                        l["draw_rate"]-l["mean_market_draw"]) if eligible else None)
        rule.update(early=e, validation=l, eligible=eligible, strength=strength, order=order)
    ranked = sorted([r for r in rules if r["eligible"]],
                    key=lambda r:(-r["strength"],-r["validation"]["n"],r["order"]))
    return {"cutoff":cut, "early_ids":[r["id"] for r in early],
            "validation_ids":[r["id"] for r in late], "early_base":early_base,
            "validation_base":late_base, "rules":rules,
            "selected":ranked[:3], "edges":edges}


def delta_fit(past, prior, scalar=False):
    offsets = [math.log(r["baseline"][1]/(1-r["baseline"][1])) for r in past]
    y = [int(r["label"]==1) for r in past]
    def gradient(delta):
        if scalar:
            return math.fsum(1/(1+math.exp(-o-delta))-k for o,k in zip(offsets,y))+prior*delta
        return float(np.sum(expit(np.array(offsets)+delta)-np.array(y))+prior*delta)
    lo,hi = -.5,.5
    if gradient(lo)>=0:
        return lo
    if gradient(hi)<=0:
        return hi
    for _ in range(70):
        mid=(lo+hi)/2
        if gradient(mid)>0:
            hi=mid
        else:
            lo=mid
    return (lo+hi)/2


def predict(past,target,discovery,spec,scalar=False):
    mode,prior = spec
    triggered = [r for r in discovery["selected"] if matches(target,r)]
    fit_rows = [r for r in past if any(matches(r,rule) for rule in triggered)]
    draws = sum(r["label"]==1 for r in fit_rows)
    eligible = len(fit_rows)>=8 and draws>=2 and len(fit_rows)-draws>=2
    delta = delta_fit(fit_rows,prior,scalar) if eligible else 0.
    if mode=="raise":
        delta=max(0.,delta)
    b=target["baseline"]
    if delta==0:
        p=b
    else:
        d=float(expit(math.log(b[1]/(1-b[1]))+delta))
        h=b[0]/(b[0]+b[2])
        p=[(1-d)*h,d,(1-d)*(1-h)]
    return p,{"triggered":[r["name"] for r in triggered],
              "training_ids":[r["id"] for r in fit_rows], "n":len(fit_rows),
              "draws":draws, "learned":eligible, "delta":delta}


def execute(source,priced,output,verify):
    paths=[source/"features.json",source/"predictions.json",priced/"features.json",Path(__file__),
           ROOT/"scripts/research/research_incumbent_residual.py"]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    features,original,markets=[json.loads(p.read_text()) for p in paths[:3]]
    mi={r["id"]:r for r in markets}
    data=[]
    for f in features:
        m=mi[f["id"]]
        assert all(f[k]==m[k] for k in ("id","league","date","label","goals","season"))
        assert np.allclose(f["arms"]["market"],m["arms"]["market"],atol=1e-12,rtol=0)
        data.append({**f,"market_features":m["market_features"]})
    fi={r["id"]:r for r in data}
    targets=[]
    for r in original:
        f=fi[r["id"]]
        assert all(r[k]==f[k] for k in ("date","league","label","goals"))
        targets.append({**f,"baseline":r["arms"]["round94_best"]})
    assert len(targets)==len({r["id"] for r in targets})==258
    discovery={l:discover([r for r in data if r["league"]==l and r["season"]=="2025"])
               for l in sorted({r["league"] for r in targets})}
    assert all(fi[rid]["date"]<min(r["date"] for r in targets) for d in discovery.values()
               for rid in d["early_ids"]+d["validation_ids"])
    if verify:
        assert hashes==json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY))==json.loads((output/"policy.json").read_text())
        assert discovery==json.loads((output/"discovery.json").read_text())
        saved=json.loads((output/"predictions.json").read_text())
        saved_folds=json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json",POLICY)
        save(output/"source_hashes.json",hashes)
        save(output/"discovery.json",discovery)
    rows,folds=[],[]
    checks={"scalar_delta_checks":0,"target_pollutions":0,"prior_identity_checks":0,
            "conditional_ratio_checks":0,"learned_target_arms":0}
    for day in sorted({r["date"] for r in targets}):
        for league in sorted({r["league"] for r in targets if r["date"]==day}):
            past=[r for r in targets if r["league"]==league and r["date"]<day]
            today=[r for r in targets if r["league"]==league and r["date"]==day]
            d=discovery[league]
            fold={"date":day,"league":league,"training_ids":[r["id"] for r in past],
                  "target_ids":[r["id"] for r in today],"rules":{}}
            for r in past:
                assert r["date"]<day and r["league"]==league
                checks["prior_identity_checks"]+=1
            for r in today:
                arms={"round94_best":r["baseline"]}
                metas={}
                for name,spec in SPECS.items():
                    p,meta=predict(past,r,d,spec)
                    arms[name],metas[name]=p,meta
                    checks["learned_target_arms"]+=int(meta["learned"])
                    assert abs(p[0]/p[2]-r["baseline"][0]/r["baseline"][2])<1e-12
                    checks["conditional_ratio_checks"]+=1
                    if verify:
                        ps,ms=predict(past,r,d,spec,scalar=True)
                        np.testing.assert_allclose(ps,p,atol=1e-12,rtol=0)
                        assert abs(ms["delta"]-meta["delta"])<1e-12
                        assert ms["training_ids"]==meta["training_ids"]
                        dirty=copy.deepcopy(r)
                        dirty.update(label=2,goals=[999,998],xg=[999.,998.],
                                     process_statistics=[[999.]*8]*2)
                        assert predict(past,dirty,d,spec)==(p,meta)
                        checks["scalar_delta_checks"]+=1
                        checks["target_pollutions"]+=1
                rows.append({**{k:r[k] for k in ("id","date","league","label","home","away")},
                             "arms":arms})
                fold["rules"][r["id"]]=metas
            if verify:
                assert fold==saved_folds[len(folds)]
            folds.append(fold)
        print(day,len(rows),"verified" if verify else "pattern predicted",flush=True)
    names=list(rows[0]["arms"])
    summary={"overall":{n:stats(rows,n) for n in names},
             "by_league":{l:{n:stats([r for r in rows if r["league"]==l],n) for n in names}
                          for l in discovery},
             "changes":{n:changes(rows,n) for n in names},
             "pattern_target_statistics":{
                 l:[{**rule,"current_descriptive":bucket_stats(
                     [r for r in targets if r["league"]==l and matches(r,rule)])}
                    for rule in d["rules"]] for l,d in discovery.items()}}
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
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--priced",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    execute(args.source.resolve(),args.priced.resolve(),args.output.resolve(),args.verify)
