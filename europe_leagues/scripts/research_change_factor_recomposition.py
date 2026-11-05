"""固定全队列拆分平局与非平局主客比例，定位计数模型的方向损失。"""
import argparse
import copy
import hashlib
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_direction import summarize

WEIGHTS = (.25, .5, 1.)
ARMS = {"round80": "even_draw_ridge03", "round81": "priced_count_ridge03"}


def compose(base, candidate, axis, weight):
    b, c = np.array(base), np.array(candidate)
    draw = (1-weight)*b[1]+weight*c[1] if axis == "draw" else b[1]
    side = b[[0, 2]]/b[[0, 2]].sum()
    if axis == "side":
        side = (1-weight)*side+weight*c[[0, 2]]/c[[0, 2]].sum()
    return [float((1-draw)*side[0]), float(draw), float((1-draw)*side[1])]


def execute(incumbent, round80, round81, output, verify, receipt):
    if verify:
        assert receipt.parent.is_dir() and not receipt.exists()
        for path, digest in load(output/"source_hashes.json").items():
            assert hashlib.sha256(Path(path).read_bytes()).hexdigest() == digest
    else:
        assert output.parent.is_dir() and not output.exists()
        output.mkdir()
    paths = {"round80": round80, "round81": round81}
    before = load(incumbent/"predictions.json")
    assert len(before) == len({r["id"] for r in before}) == 258
    candidate_rows = {name: {r["id"]: r for r in load(path/"predictions.json")}
                      for name, path in paths.items()}
    ids = {r["id"] for r in before}
    receipts = {}
    for name, path in paths.items():
        assert set(candidate_rows[name]) == ids
        source_receipt = path.parent/(path.name.replace("_2026-10-31", "")
                                      +"_verification_2026-10-31.json")
        assert load(source_receipt)["status"] == "PASS"
        receipts[name] = str(source_receipt)
    assert load(round80/"folds.json") == [
        {**f, "even_positive_training_ids": g["even_positive_training_ids"]}
        for f, g in zip(load(round81/"folds.json"), load(round80/"folds.json"))]
    rows, checks, probes = [], 0, 0
    for original in before:
        base = original["arms"]["gate_ridge3.0"]
        arms = {"market": original["arms"]["market"], "round22_best": base}
        for name, arm in ARMS.items():
            candidate = candidate_rows[name][original["id"]]
            assert all(original[k] == candidate[k] for k in (
                "id", "date", "league", "label", "goals", "home", "away"))
            c = candidate["arms"][arm]
            for axis in ("draw", "side"):
                for weight in WEIGHTS:
                    key = name+"_"+axis+str(int(100*weight))
                    arms[key] = compose(base, c, axis, weight)
                    if verify:
                        # Scalar reference independently reconstructs the Bernoulli
                        # draw marginal and the conditional home/away probability.
                        d = ((1-weight)*base[1]+weight*c[1]) if axis == "draw" else base[1]
                        h = base[0]/(base[0]+base[2])
                        if axis == "side":
                            h = (1-weight)*h+weight*c[0]/(c[0]+c[2])
                        expected = [(1-d)*h, d, (1-d)*(1-h)]
                        np.testing.assert_allclose(arms[key], expected, atol=1e-12, rtol=0)
                        changed = copy.deepcopy(candidate)
                        changed.pop("label")
                        changed.pop("goals")
                        assert compose(base, changed["arms"][arm], axis, weight) == arms[key]
                        np.testing.assert_allclose(sum(arms[key]), 1., atol=1e-12, rtol=0)
                        checks += 1
                        probes += 1
        rows.append({**{k: original[k] for k in (
            "id", "date", "league", "label", "goals", "home", "away")}, "arms": arms})
    values = summarize(rows, list(rows[0]["arms"]))
    if verify:
        assert rows == load(output/"predictions.json")
        for key, value in values.items():
            assert value == load(output/"summary.json")[key]
        save(receipt, {"status": "PASS", "full_market_denominator": 258,
            "new_model_refits": 0, "source_model_receipts": receipts,
            "independent_scalar_factor_checks": checks, "target_result_removal_probes": probes,
            "untouched_holdout": False, "production_activation": False})
    else:
        policy = {"full_market_denominator": 258, "new_model_refits": 0,
            "weights": WEIGHTS, "axes": ["draw_probability", "nondraw_home_away_probability"],
            "sources": {name: str(path) for name, path in paths.items()},
            "source_model_receipts": receipts, "league_specific_selection": False,
            "target_result_used_in_inference": False, "scope": "inspected_research_factor_diagnostic",
            "untouched_holdout": False, "production_activation": False}
        for name, value in (("predictions", rows), ("summary", {**values, "policy": policy}),
                            ("specs", {"arms": ARMS, "weights": WEIGHTS})):
            save(output/(name+".json"), value)
        hashes = {str(Path(__file__)): hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                  str(incumbent/"predictions.json"): hashlib.sha256(
                      (incumbent/"predictions.json").read_bytes()).hexdigest()}
        for path in paths.values():
            hashes.update(load(path/"source_hashes.json"))
            for name in ("predictions.json", "folds.json", "source_hashes.json"):
                p = path/name
                hashes[str(p)] = hashlib.sha256(p.read_bytes()).hexdigest()
        save(output/"source_hashes.json", hashes)
    print("PASS" if verify else sorted((name, m["hits"]) for name, m in values["overall"].items()),
          flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    for name in ("incumbent", "round80", "round81", "output", "receipt"):
        parser.add_argument("--"+name)
    args = parser.parse_args()
    execute(*[Path(v).resolve() for v in (
        args.incumbent, args.round80, args.round81, args.output)],
        args.verify, Path(args.receipt).resolve() if args.receipt else None)
