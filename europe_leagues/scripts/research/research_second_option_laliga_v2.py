"""Adaptive D0 rerun using isolated policy copies, never production globals."""
import argparse
import ast
import collections
import copy
import csv
from datetime import datetime
import json
from pathlib import Path
import sys
import types
from zoneinfo import ZoneInfo

APP = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(APP))
from scripts.research import research_second_option_laliga as v1

ROOT = APP.parent
SOURCE = ROOT/"jingcai_official_research_20261106"
OLD = SOURCE/"second_option_laliga_experiment_20261106"


def isolated_policy(cap):
    """Remove only count-based label locks in a private copy of verified source."""
    path = APP/"domain/selection_policy.py"
    tree = ast.parse(path.read_text())
    removed = 0
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        if fn.name == "build_tail_audit":
            for node in fn.body:
                if (isinstance(node, ast.If) and node.body
                        and ast.unparse(node.body[0]) == "required.append(second)"
                        and "single_min_probability" in ast.unparse(node.test)):
                    # This direct branch is the generic top<.60 label lock.
                    assert "single_min_probability" in ast.unparse(node.test)
                    node.body = [ast.Pass()]
                    removed += 1
        if fn.name == "build_selection_policy":
            for node in fn.body:
                if (isinstance(node, ast.If) and isinstance(node.test, ast.BoolOp)
                        and "top_probability < 0.45" in ast.unparse(node.test)
                        and "draw_protection" in ast.unparse(node.test)):
                    node.test = ast.Name(id="draw_protection", ctx=ast.Load())
                    removed += 1
    assert removed == 2
    ast.fix_missing_locations(tree)
    module = types.ModuleType("research_private_selection_"+str(cap))
    exec(compile(tree, str(path), "exec"), module.__dict__)
    module.TAIL_LIMITS = {**module.TAIL_LIMITS, "max_omitted_outcome_probability":cap}
    return module


def policy(module, pre, snapshot, extra=None):
    result = {
        "league_code":pre["league"],"league_name":v1.LEAGUES[pre["league"]],
        "market_snapshot":copy.deepcopy(snapshot),
        "final_probabilities":dict(zip(("home_win","draw","away_win"),pre["p"])),
    }
    result.update(copy.deepcopy(extra or {}))
    computed = module.build_selection_policy(result)
    if not computed.get("available"):
        return result,computed,[],set()
    primary,secondary = computed["primary"],computed["secondary"]
    selected = list(computed["selections"])
    trial = module.build_tail_audit(result)["unconfirmed_lineup_single_forbidden"]
    if (computed["action"] != "avoid" and len(selected)==1
            and (max(pre["p"])<.60-1e-12 or trial)):
        selected.append(secondary)
        computed.update(action="double_required",single_allowed=False,forbid_single=True)
    computed.update(selections=selected,selection_codes=[module.LABEL_TO_CODE[x] for x in selected],
                    minimum_selection_count=len(selected))
    mandatory = set(module.required_protection(result,primary,secondary))
    if computed["scenario"] == "draw_protection":
        mandatory.add("平局")
    assert mandatory.issubset(selected)
    return result,computed,[v1.LABELS.index(x) for x in selected],{
        v1.LABELS.index(x) for x in mandatory}


def candidate(module, pre, result, base, mandatory, action, name, spec):
    if len(base)!=2 or action in ("avoid","blocked","insufficient_probabilities"):
        return {"selections":base,"shadow_selections":base,"reason":"not_replaceable_double",
                "trigger":False,"policy_eligible":False,"rejected_reason":"not_double_or_avoid"}
    proposed = v1.select(pre,base,name,spec)
    eligible = mandatory.issubset({pre["primary"]})
    out = proposed | {"shadow_selections":proposed["selections"],"policy_eligible":eligible,
                      "rejected_reason":None}
    if not eligible or not mandatory.issubset(proposed["selections"]):
        out.update(selections=base,rejected_reason="directional_cover_locked")
    elif not module.build_tail_audit(result,[v1.LABELS[i] for i in proposed["selections"]])[
            "mandatory_covers_passed"]:
        out.update(selections=base,rejected_reason="omission_probability_cap")
    assert len(out["selections"])==len(base)
    assert mandatory.issubset(out["selections"])
    return out


def paired_metrics(records, base_key, candidate_key, league="all", active_only=False):
    queue=[r for r in records if (league=="all" or r["league"]==league)
           and (not active_only or not r["avoid"])]
    wrapped=[{"date":r["date"],"label":r["label"],"metric":{
        "baseline":r["sets"][base_key],"selected":{"selections":r["sets"][candidate_key]}}}
        for r in queue]
    measured=v1.stats(wrapped,"selected","metric",20261107)
    measured["baseline_options"]=sum(len(r["sets"][base_key]) for r in queue)
    measured["candidate_options"]=sum(len(r["sets"][candidate_key]) for r in queue)
    measured["changed_budget_matches"]=sum(len(r["sets"][base_key])!=len(r["sets"][candidate_key])
                                          for r in queue)
    return measured


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",required=True)
    args=parser.parse_args()
    out=Path(args.output).resolve()
    assert not out.exists() and out.parent.is_dir()
    protocol_path=SOURCE/"second_option_laliga_v2_protocol.json"
    inputs=[protocol_path,OLD/"development_records.json",OLD/"results.json",
            ROOT/"fotmob_market_score_verified_2026-11-02/training_rows.json",
            SOURCE/"second_option_laliga_validation_manifest.json",
            APP/"domain/selection_policy.py",Path(__file__),Path(v1.__file__)]
    hashes={str(p):v1.sha(p) for p in inputs}
    original_sources=v1.read(OLD/"results.json")["source_sha256"]
    assert all(v1.sha(path)==sha for path,sha in original_sources.items())
    protocol=v1.read(protocol_path)
    old=v1.read(inputs[1])
    training={r["id"]:r for r in v1.read(inputs[3])}
    formula=v1.read(inputs[4])["formula"]
    spec50={**formula,"B1_conditional_draw_score_minimum":.50}
    registered=datetime.now(ZoneInfo("Asia/Shanghai")).isoformat()
    modules={name:isolated_policy(value["default_omission_cap"])
             for name,value in protocol["profiles"].items()}
    records=[]
    for row in old:
        pre=copy.deepcopy(row["prematch_inputs"])
        assert not any(k in pre for k in ("label","actual","result","goals"))
        before=v1.digest(pre)
        t=training[row["id"]]
        assert t["maximum_dependency_date"]<row["date"]
        base=row["reconstructed_current_policy"]["baseline"]
        sets={"original":base,"rank_original":row["mechanism"]["baseline"]}
        diagnostics={}
        for name,module in modules.items():
            result,computed,newbase,mandatory=policy(module,pre,t["market_snapshot"])
            sets[name]=newbase
            diagnostics[name]={"mandatory":sorted(mandatory),"policy":computed}
            for arm in ("A1","A2","B1","B2"):
                item=candidate(module,pre,result,newbase,mandatory,computed["action"],arm,spec50)
                diagnostics[name][arm]=item
                sets[name+"_"+arm]=item["selections"]
        raw50=v1.select(pre,row["mechanism"]["baseline"],"B1",spec50)
        sets["rank_B50"]=raw50["selections"]
        sets["rank_B51"]=row["mechanism"]["B1"]["selections"]
        assert v1.digest(pre)==before
        records.append({"id":row["id"],"league":row["league"],"date":row["date"],
                        "event":row["event"],"prematch_inputs":pre,
                        "selector_input_sha256":before,"sets":sets,
                        "diagnostics":diagnostics,"B50_raw":raw50,"label":row["label"],
                        "avoid":row["reconstructed_current_policy"]["policy"]["action"]=="avoid"})
    metrics={}
    pairs=[("original","soft25"),("original","soft30"),("rank_original","rank_B50"),
           ("rank_B51","rank_B50")]
    pairs += [(name,name+"_"+arm) for name in modules for arm in ("A1","A2","B1","B2")]
    for before,after in pairs:
        metrics[before+"__"+after]={
            league:paired_metrics(records,before,after,league) for league in ("all",*v1.LEAGUES)}
        metrics[before+"__"+after]["active_all"]=paired_metrics(
            records,before,after,active_only=True)
    # Analyze real-row guard cases without manufacturing matches or changing outcomes.
    trial_guard_checks=0
    for row in records:
        pre=row["prematch_inputs"]
        t=training[row["id"]]
        for module in modules.values():
            result,computed,sel,mandatory=policy(module,pre,t["market_snapshot"],{
                "selection_risk_profile":"post_review_market_trial_v1",
                "issue_mode":"market_trial","production_qualified":False})
            tail=module.build_tail_audit(result,[v1.LABELS[i] for i in sel])
            assert tail["limits"]["max_omitted_outcome_probability"]==.20
            assert tail["unconfirmed_lineup_single_forbidden"]
            assert tail["mandatory_covers_passed"]
            trial_guard_checks+=3
    profiles={}
    for name in modules:
        profiles[name]={
            "selection_sizes":dict(collections.Counter(len(r["sets"][name]) for r in records)),
            "replaceable_doubles":sum(r["diagnostics"][name]["A1"]["policy_eligible"] for r in records),
            "rejection_reasons":dict(collections.Counter(
                r["diagnostics"][name]["A1"]["rejected_reason"] or "passed" for r in records))}
    assert hashes=={str(p):v1.sha(p) for p in inputs}
    output={"schema":"second_option_laliga_v2_results","registered_at":registered,
            "evidence_class":protocol["evidence_class"],"queue_n":len(records),
            "source_sha256":hashes,"old_sources_unchanged":True,"metrics":metrics,
            "profiles":profiles,"trial_guard_checks":trial_guard_checks,
            "model_probabilities_changed":False,"primary_changed":False,
            "production_changed":False,"independent_forward_acceptance_n":0}
    out.mkdir()
    for name,data in (("results.json",output),("development_records.json",records),
                      ("protocol_lock.json",{"registered_at":registered,"protocol":protocol,
                                            "source_sha256":hashes,
                                            "new_untouched_confirmation":False})):
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n")
    with (out/"paired_outcomes.csv").open("w",newline="",encoding="utf-8-sig") as f:
        writer=csv.writer(f)
        writer.writerow(["id","league","date","event","actual","avoid","control","candidate",
                         "control_selections","candidate_selections","options_before","options_after",
                         "gain","loss","changed_budget"])
        for row in records:
            for before,after in pairs:
                a,b=row["sets"][before],row["sets"][after]
                ba,bb=row["label"] in a,row["label"] in b
                writer.writerow([row["id"],row["league"],row["date"],row["event"],
                                 v1.LABELS[row["label"]],row["avoid"],before,after,
                                 "/".join(v1.LABELS[i] for i in a),"/".join(v1.LABELS[i] for i in b),
                                 len(a),len(b),int(bb and not ba),int(ba and not bb),int(len(a)!=len(b))])
    print(json.dumps({"output":str(out),"profiles":profiles,"all_metrics":{
        k:v["all"] for k,v in metrics.items()}},ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
