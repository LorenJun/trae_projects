"""多方案训练集合的独立时序风险审计；保持原模型制品不变。"""
import argparse
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts import diagnose_change_expanded_results as original


def audit_records(folds, identities, native):
    seen, keys = [], set()
    prior_checks, scheme_checks = 0, 0
    for fold in folds:
        day, league = fold["date"], fold["league"]
        assert (day, league) not in keys
        keys.add((day, league))
        targets = fold["target_ids"]
        assert targets and len(targets) == len(set(targets))
        schemes = fold.get("schemes")
        sets = {n: q["training_ids"] for n, q in schemes.items()} if schemes else {
            "single": fold["training_ids"]}
        assert sets
        for name, train in sets.items():
            assert len(train) == len(set(train)) and not set(train) & set(targets), name
            for key in train:
                assert key in native and native[key]["league"] == league and native[key]["date"] < day
                prior_checks += 1
            scheme_checks += 1
        # Optional single list must agree with every explicit scheme if supplied.
        if schemes and "training_ids" in fold:
            assert all(train == fold["training_ids"] for train in sets.values())
        for key in targets:
            assert key in native and native[key]["date"] == day and native[key]["league"] == league
            if key in identities:
                assert identities[key]["date"] == day and identities[key]["league"] == league
                seen.append(key)
    assert len(seen) == len(set(seen)) == len(identities) and set(seen) == set(identities)
    expected = {(q["date"], q["league"]) for q in identities.values()}
    assert expected <= keys
    return {"folds": len(folds), "target_folds": len(expected),
        "all_target_ids_exactly_once": len(seen), "prior_date_league_identity_checks": prior_checks,
        "independent_scheme_training_sets": scheme_checks,
        "full_model_refits": "separately_proved_by_original_full_verification_receipt"}


def audit_folds(source, identities, native):
    assert len(identities) == 258
    return audit_records(load(source/"folds.json"), identities, native)


def execute(workspace, rounds, output):
    # Replace only the fold-reader interface in this process; original source remains frozen.
    original.audit_folds = audit_folds
    original.execute(workspace, rounds, output)
    receipt = load(output)
    assert receipt["status"] == "PASS_POSTMATCH_DIAGNOSTIC_ONLY"
    receipt["source_hashes"][str(Path(__file__).resolve())] = digest(Path(__file__).resolve())
    receipt["fold_audit"] = "every_scheme_training_set_verified_independently"
    save(output, receipt)
    assert load(output) == receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, nargs="+", required=True)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    execute(args.workspace.resolve(), args.rounds, args.output.resolve())
