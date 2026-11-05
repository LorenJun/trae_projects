"""Check final CLI evidence and finish the repair report after completed validation."""
import csv
import gzip
import hashlib
import json
from pathlib import Path
import sys

BASE=Path(__file__).resolve().parent
ROOT=BASE.parent/"europe_leagues"
sys.path.insert(0,str(ROOT))
from domain.prospective_validation import fingerprint
from domain.draw_validation_state import restore
from domain.prediction_evidence import metrics

KEYS=("home_win","draw","away_win")


def load_matches(folder):
    rows={}
    for file in sorted(folder.glob("latest_*.json.gz")):
        data=json.load(gzip.open(file,"rt"))
        assert not data["failures"],data["failures"]
        assert all(data["checks"].values()),data["checks"]
        for item in data["matches"]:
            rows[item["record"]["match_id"]]=item
    return rows


def vec(p):
    return [p[k] for k in KEYS]


def top(p):
    return max(range(3),key=p.__getitem__)


original=load_matches(BASE.parent/"joint_draw_models_2026-10-28/full_chain_joint")
latest=load_matches(BASE/"full_cli_final")
assert len(latest)==393 and set(latest)==set(original)
changes=[]
rows=[]
bound_count=0
for identifier,item in latest.items():
    fact,arm=item["record"],item["arms"]["after"]
    assert arm["formal"]["persisted"]["enabled"] is False
    assert fact["after_gate"]["passed"]==original[identifier]["record"]["after_gate"]["passed"]
    if not fact["after_gate"]["passed"]:
        continue
    ctx=arm["context_audit"]
    diag=ctx["draw_market_model"]
    state=diag["validation_state"]
    execution=ctx["execution_provenance"]
    assert execution["payload_hash"]==fingerprint({k:v for k,v in execution.items() if k!="payload_hash"})
    assert execution["stages"]["_draw_validation_state"]["sha256"]==state["sha256"]
    row={"id":identifier,"external_id":fact["external_match_id"],"date":fact["date"],
         "league":fact["league"],"baseline":state["baseline"],"validation_state":state}
    ledger,_=restore(row,evidence_mode="research")
    assert state["source"]=="dated_reconstruction"
    assert diag.get("joint_applied") is not True
    bound_count+=1
    hg,ag=map(int,fact["actual"].split("-"))
    y=0 if hg>ag else 1 if hg==ag else 2
    before=vec(original[identifier]["arms"]["after"]["core"]["final_probabilities"])
    after=vec(arm["core"]["final_probabilities"])
    rows.append({"id":identifier,"league":fact["league"],"y":y,"before":before,"after":after})
    if max(abs(a-b) for a,b in zip(before,after))>1e-8:
        changes.append({"id":identifier,"league":fact["league"],"date":fact["date"],
                        "actual":fact["actual"],"before":before,"after":after,
                        "before_hit":top(before)==y,"after_hit":top(after)==y,
                        "decision_changed":top(before)!=top(after)})


def summary(cohort,arm):
    scored=metrics([(r[arm],r["y"]) for r in cohort])
    draws=sum(r["y"]==1 for r in cohort)
    hits=sum(r["y"]==1 and top(r[arm])==1 for r in cohort)
    picks=sum(top(r[arm])==1 for r in cohort)
    return {**scored,"actual_draws":draws,"draw_hits":hits,"draw_picks":picks,
            "draw_recall":hits/draws if draws else None}


summary_data={
    "evidence":"dated_formal_cli_reconstruction_not_prospective_accuracy",
    "processed":len(latest),"qualified":len(rows),"blocked":len(latest)-len(rows),
    "execution_bound_states_verified":bound_count,
    "before":summary(rows,"before"),"after":summary(rows,"after"),
    "probability_changes":len(changes),"direction_changes":sum(r["decision_changed"] for r in changes),
    "by_league":{league:{a:summary([r for r in rows if r["league"]==league],a) for a in ("before","after")}
                 for league in sorted({r["league"] for r in rows})},
    "changes":changes,
}
(BASE/"final_validation.json").write_text(json.dumps(summary_data,ensure_ascii=False,indent=2))
with (BASE/"formal_changes.csv").open("w") as out:
    writer=csv.DictWriter(out,fieldnames=["id","league","date","actual","before","after",
                                        "before_hit","after_hit","decision_changed"])
    writer.writeheader()
    writer.writerows({**r,"before":json.dumps(r["before"]),"after":json.dumps(r["after"])} for r in changes)
paths=[
    "domain/adjustment_ledger.py","domain/draw_validation_state.py",
    "domain/draw_classifier.py","domain/draw_joint_model.py","domain/draw_market_model.py",
    "domain/fusion_learning.py","domain/inference.py","ml_prediction_models.py",
    "test_draw_state_fusion_repair.py","test_draw_joint_model.py",
    "docs/DRAW_MARKET_MODEL.md","docs/PREDICTION_EVIDENCE_GATES.md",
]
(BASE/"implementation_manifest.json").write_text(json.dumps(
    {"code_sha256":{p:hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in paths},
     "research_sha256":{p:hashlib.sha256((BASE/p).read_bytes()).hexdigest()
                        for p in ("validate.py","metrics.json","cases.csv","reconstructed_states.json",
                                  "family_diagnostics.json")},
     "deployment":"existing_baseline_plus_existing_laliga_protection_new_candidates_gated"},
    indent=2))
print(json.dumps(summary_data,ensure_ascii=False,indent=2))
