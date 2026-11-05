"""独立复算优势门控选择，并记录历史市场到当前组合的替换得失迁移。"""
import argparse
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save


def execute(source, oof, incumbent, receipt):
    assert receipt.parent.is_dir() and not receipt.exists()
    rows = {r["id"]: r for r in load(source/"predictions.json")}
    raw = {r["id"]: r for r in load(oof/"predictions.json")}
    prior = {r["id"]: r for r in load(incumbent/"predictions.json")}
    folds = load(source/"folds.json")
    assert len(rows) == len(prior) == 258 and set(rows) == set(prior)
    names = ["spectral_df10", "spectral_df30"]
    specs = list(load(source/"policy.json")["specs"])
    choice_checks = pair_checks = 0
    diagnostic = {n: {"switched": 0, "gain": 0, "loss": 0, "both_wrong": 0,
                     "by_candidate": {k: 0 for k in names}} for n in specs}
    seen = set()
    for f in folds:
        targets = f["target_ids"]
        assert not set(targets) & seen
        seen.update(targets)
        expected_training = [r["id"] for r in raw.values() if r["league"] == f["league"]
                             and r["date"] < f["date"] and r["eligible"]]
        assert set(f["training_ids"]) == set(expected_training)
        all_pairs, decisive = [], []
        for key in f["training_ids"]:
            r = raw[key]
            base = prior[key]["arms"]["gate_ridge3.0"] if key in prior else r["arms"]["market"]
            b = int(np.argmax(base))
            for name in names:
                c = int(np.argmax(r["arms"][name]))
                if b != c:
                    all_pairs.append([key, name])
                    if (b == r["label"]) != (c == r["label"]):
                        decisive.append([key, name])
        for spec in specs:
            info = f["selection"][spec]
            assert all_pairs == info["all_disagreement_pairs"] and decisive == info["decisive_pairs"]
            pair_checks += len(all_pairs)
            for i, key in enumerate(targets):
                base = prior[key]["arms"]["gate_ridge3.0"]
                b = int(np.argmax(base))
                gains = info["conditional_gain_probability"][i]
                eligible = [(float(gains[j]), j) for j, name in enumerate(names)
                            if int(np.argmax(raw[key]["arms"][name])) != b and gains[j] > .55]
                chosen = min(eligible, key=lambda v: (-v[0], v[1]))[1] if eligible else None
                name = names[chosen] if chosen is not None else "round22_best"
                assert name == info["selected"][i]
                probability = base if chosen is None else raw[key]["arms"][name]
                assert rows[key]["arms"][spec] == probability
                choice_checks += 1
                if chosen is not None:
                    d = diagnostic[spec]
                    d["switched"] += 1
                    d["by_candidate"][name] += 1
                    c, y = int(np.argmax(probability)), rows[key]["label"]
                    d["gain"] += int(c == y and b != y)
                    d["loss"] += int(c != y and b == y)
                    d["both_wrong"] += int(c != y and b != y)
    assert seen == set(rows) and choice_checks == 258*len(specs)
    transfer = {}
    for league in sorted({r["league"] for r in raw.values()}):
        transfer[league] = {}
        for scope in ("old_market", "current_incumbent"):
            selected = [r for r in raw.values() if r["league"] == league and r["eligible"]
                        and ((r["id"] in prior) == (scope == "current_incumbent"))]
            # Outcome scoring only: no forecasts or fitting consume these aggregate diagnostics.
            arm_counts = {}
            for name in names:
                gain = loss = both_wrong = agree = 0
                for r in selected:
                    base = prior[r["id"]]["arms"]["gate_ridge3.0"] if r["id"] in prior else r["arms"]["market"]
                    b, c, y = int(np.argmax(base)), int(np.argmax(r["arms"][name])), r["label"]
                    agree += int(b == c)
                    gain += int(c == y and b != y)
                    loss += int(c != y and b == y)
                    both_wrong += int(b != c and c != y and b != y)
                arm_counts[name] = {"denominator": len(selected), "agree": agree, "gain": gain, "loss": loss,
                    "both_wrong_disagreements": both_wrong,
                    "conditional_gain_fraction": gain/(gain+loss) if gain+loss else None}
            transfer[league][scope] = arm_counts
    save(receipt, {"status": "PASS", "full_target_denominator": 258,
        "independent_selection_checks": choice_checks, "independent_prior_pair_checks": pair_checks,
        "outcome_based_diagnostic_only": diagnostic, "historical_baseline_transfer_diagnostic": transfer,
        "production_activation": False, "source_hashes": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in (
                source/"predictions.json", source/"folds.json", oof/"predictions.json", incumbent/"predictions.json",
                Path(__file__))}})
    print("PASS", choice_checks, "independent choices", diagnostic, flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "oof", "incumbent", "receipt"):
        p.add_argument("--"+name, required=True, type=Path)
    a = p.parse_args()
    execute(*[v.resolve() for v in (a.source, a.oof, a.incumbent, a.receipt)])
