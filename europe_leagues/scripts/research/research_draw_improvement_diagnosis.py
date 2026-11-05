"""平局识别、条件方向保留与严格前序决策对照；固定完整研究分母。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import numpy as np
from sklearn.metrics import roc_auc_score
from scripts.research.research_incumbent_residual import save, stats, changes

SPECS = {f"draw_market{int(w*100)}_mult{m}": (w, m)
         for w in (0., .5, 1.) for m in (1., 1.25, 1.5, 2.)}
POLICY = {
    "full_denominator":258, "same_beijing_day_exclusive":True, "league_independent":True,
    "baseline":"actual_round94_best", "specs":SPECS,
    "draw_head":"fixed_linear_blend_baseline_market_then_fixed_draw_odds_multiplier",
    "conditional_home_away":"exact_original_baseline_ratio",
    "selector":"minimum20_prior_predictions_positive_hit_gain_no_more_draw_false_alarms",
    "probability_gate":"draw_binary_NLL_and_draw_binary_Brier_not_worse_than_baseline",
    "ranking_bins":"fixed_probability_bins_descriptive_only",
    "previously_inspected_cohort":True, "untouched_holdout":False,
    "production_activation":False,
}


def prob(b, market, spec):
    weight, multiplier = spec
    d = (1-weight)*b[1]+weight*market[1]
    d = multiplier*d/(1-d+multiplier*d)
    h = b[0]/(b[0]+b[2])
    return [(1-d)*h, d, (1-d)*(1-h)]


def draw_stats(rows, arm):
    p = [r["arms"][arm][1] for r in rows]
    y = [int(r["label"] == 1) for r in rows]
    return {
        "mean_draw_probability":math.fsum(p)/len(rows),
        "auc":float(roc_auc_score(y, p)) if len(set(y)) == 2 else None,
        "binary_nll":math.fsum(-math.log(q if label else 1-q) for q,label in zip(p,y))/len(rows),
        "binary_brier":math.fsum((q-label)**2 for q,label in zip(p,y))/len(rows)}


def execute(source, output, verify):
    path = source/"predictions.json"
    paths = [path, Path(__file__), ROOT/"scripts/research/research_incumbent_residual.py"]
    hashes = {str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    original = json.loads(path.read_text())
    assert len(original) == len({r["id"] for r in original}) == 258
    if verify:
        assert hashes == json.loads((output/"source_hashes.json").read_text())
        assert json.loads(json.dumps(POLICY)) == json.loads((output/"policy.json").read_text())
        saved = json.loads((output/"predictions.json").read_text())
        saved_folds = json.loads((output/"folds.json").read_text())
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
        save(output/"policy.json", POLICY)
        save(output/"source_hashes.json", hashes)
    rows, folds = [], []
    checks = {"scalar_probability_checks":0, "conditional_ratio_checks":0, "prior_identity_checks":0}
    for day in sorted({r["date"] for r in original}):
        for league in sorted({r["league"] for r in original if r["date"] == day}):
            past = [r for r in rows if r["date"] < day and r["league"] == league]
            targets = [r for r in original if r["date"] == day and r["league"] == league]
            options = []
            if len(past) >= 20:
                b, bd = stats(past, "round94_best"), draw_stats(past, "round94_best")
                for i, name in enumerate(SPECS):
                    c, cd = stats(past, name), draw_stats(past, name)
                    if (c["hits"] > b["hits"] and c["draw_false_alarms"] <= b["draw_false_alarms"]
                            and cd["binary_nll"] <= bd["binary_nll"]
                            and cd["binary_brier"] <= bd["binary_brier"]):
                        options.append((-c["hits"], cd["binary_nll"], i, name))
            chosen = min(options)[-1] if options else "round94_best"
            fold = {"date":day, "league":league, "selection_ids":[r["id"] for r in past],
                    "target_ids":[r["id"] for r in targets], "chosen":chosen}
            for r in past:
                assert r["date"] < day and r["league"] == league
                checks["prior_identity_checks"] += 1
            if verify:
                assert fold == saved_folds[len(folds)]
            folds.append(fold)
            for r in targets:
                b, market = r["arms"]["round94_best"], r["arms"]["market"]
                arms = {"round94_best":b, "market":market}
                for name, spec in SPECS.items():
                    p = prob(b, market, spec)
                    arms[name] = p
                    assert abs(p[0]/p[2]-b[0]/b[2]) < 1e-12
                    checks["conditional_ratio_checks"] += 1
                    if verify:
                        weight, multiplier = spec
                        d = (1-weight)*b[1]+weight*market[1]
                        q = [b[0]*(1-d)/(1-b[1]), multiplier*d,
                             b[2]*(1-d)/(1-b[1])]
                        q = [v/math.fsum(q) for v in q]
                        np.testing.assert_allclose(p, q, atol=1e-12, rtol=0)
                        checks["scalar_probability_checks"] += 1
                arms["prior_selected"] = arms[chosen]
                rows.append({**{k:r[k] for k in ("id","date","league","label","home","away")},
                             "arms":arms})
        print(day,len(rows),"verified" if verify else "diagnosed",flush=True)
    names = list(rows[0]["arms"])
    summary = {
        "overall":{n:{**stats(rows,n), **draw_stats(rows,n)} for n in names},
        "by_league":{l:{n:{**stats([r for r in rows if r["league"]==l],n),
                          **draw_stats([r for r in rows if r["league"]==l],n)}
                        for n in ("round94_best","market","prior_selected")}
                     for l in sorted({r["league"] for r in rows})},
        "changes":{n:changes(rows,n) for n in names}}
    bins = {}
    for arm in ("round94_best","market"):
        bins[arm] = []
        for low,high in ((0,.2),(.2,.25),(.25,.3),(.3,.35),(.35,1.)):
            bucket = [r for r in rows if low <= r["arms"][arm][1] < high]
            if bucket:
                bins[arm].append({
                    "interval":[low,high], "n":len(bucket),
                    "draws":sum(r["label"]==1 for r in bucket),
                    "mean_probability":math.fsum(r["arms"][arm][1] for r in bucket)/len(bucket),
                    "actual_draw_rate":sum(r["label"]==1 for r in bucket)/len(bucket)})
    summary["fixed_probability_bins"] = bins
    assert summary["overall"]["round94_best"]["hits"] == 153
    assert summary["overall"]["round94_best"]["draw_hits"] == 8
    if verify:
        assert rows == saved and summary == json.loads((output/"summary.json").read_text())
        # Independent pair-count AUC: no sklearn call.
        for name in names:
            yes = [r["arms"][name][1] for r in rows if r["label"]==1]
            no = [r["arms"][name][1] for r in rows if r["label"]!=1]
            auc = math.fsum(int(a>b)+.5*int(a==b) for a in yes for b in no)/(len(yes)*len(no))
            assert abs(auc-summary["overall"][name]["auc"])<1e-12
        save(output/"verification.json",{"status":"PASS", **checks,
                                       "scalar_auc_groups":len(names),"folds":len(folds)})
    else:
        save(output/"predictions.json",rows)
        save(output/"folds.json",folds)
        save(output/"summary.json",summary)
    print(json.dumps(summary["overall"],ensure_ascii=False),flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    execute(args.source.resolve(),args.output.resolve(),args.verify)
