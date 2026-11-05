"""独立价格、整数/四分之一盘结算与泊松联合算式复核。"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.verify_change_joint_markets import read, verify_round, check_hashes
from scripts.research_change_market_residual import snapshot_index
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import parse_handicap_value


def scalar_poisson(lam):
    result = [math.exp(-lam)]
    for k in range(1, 81):
        result.append(result[-1]*lam/k)
    return result


def share(probabilities, outcomes, line):
    wins, losses = 0., 0.
    halves = (math.floor(line*2)/2, math.ceil(line*2)/2)
    for p, result in zip(probabilities, outcomes):
        for half in halves:
            if result+half > 1e-10:
                wins += p/2
            elif result+half < -1e-10:
                losses += p/2
    return wins/(wins+losses)


def scalar_prices(block, keys, fallback):
    raw = [float(block[k]) for k in keys]
    declared = block.get("format") or block.get("water_format") or fallback
    aliases = {"hk": "hong_kong", "hongkong": "hong_kong", "港水": "hong_kong",
               "decimal": "decimal", "hong_kong": "hong_kong"}
    fmt = aliases[str(declared).lower()] if declared else (
        "hong_kong" if max(raw) <= 1.2 else "decimal")
    return [round(v+(fmt == "hong_kong"), 6) for v in raw]


def run(root, output):
    root, output = Path(root).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    path = root/"change_direction_round39_2026-10-31"
    check_hashes(path/"source_hashes.json")
    archives = [Path(p) for p in read(path/"source_hashes.json") if p.endswith(".gz")]
    assert len(archives) == 1
    indexed = snapshot_index(archives[0])
    rows = read(path/"features.json")
    ri = {r["id"]: r for r in read(path/"pricing_receipts.json")}
    base = {r["id"]: r for r in read(root/"change_direction_round32_2026-10-31/features.json")}
    for r in rows:
        receipt = ri[r["id"]]
        e = r["market_evidence"]
        snapshot = read(e["path"]) if "path" in e else indexed[e["canonical_snapshot_sha256"]]
        s = reparse_asian(snapshot)[0]
        asian, totals = s["亚值"]["final"], s["大小球"]["final"]
        ah = parse_handicap_value(next(asian[k] for k in
            ("handicap_value", "handicap", "handicap_text") if asian.get(k) is not None))
        assert ah == receipt["handicap"] and float(totals["line"]) == receipt["totals_line"]
        ap = scalar_prices(asian, ("home_water", "away_water"),
                           s["亚值"].get("format") or s["亚值"].get("water_format"))
        op = scalar_prices(totals, ("over", "under"),
                           s["大小球"].get("format") or s["大小球"].get("water_format"))
        assert ap == receipt["asian_prices"] and op == receipt["totals_prices"]
        h, a = receipt["home_lambda"], receipt["away_lambda"]
        hp, away = scalar_poisson(h), scalar_poisson(a)
        probs, diffs, categories = [], [], [0., 0., 0.]
        for i, pi in enumerate(hp):
            for j, pj in enumerate(away):
                q = pi*pj
                probs.append(q)
                diffs.append(i-j)
                categories[0 if i > j else (1 if i == j else 2)] += q
        p = [v/sum(categories) for v in categories]
        np.testing.assert_allclose(p, receipt["probabilities"], atol=1e-12)
        atarget, otarget = ap[1]/sum(ap), op[1]/sum(op)
        errors = [share(probs, diffs, ah)-atarget,
                  share(scalar_poisson(h+a), list(range(81)), -receipt["totals_line"])-otarget]
        np.testing.assert_allclose(errors, receipt["fit_errors"], atol=1e-11)
        if abs(errors[0]) > 1e-6:
            assert min(abs(h-.02), abs(a-.02)) < 1e-8
        if abs(errors[1]) > 1e-6:
            assert min(abs(h+a-.1), abs(h+a-12.)) < 1e-8
        inferred = [float(receipt[k]["format_source"] == "legacy_pair_inference")
                    for k in ("asian_format", "totals_format")]
        vector = [h, a, h+a, h-a, *p,
                  *[v-u for v, u in zip(p, base[r["id"]]["market_features"][:3])],
                  atarget, otarget, *errors, *inferred]
        np.testing.assert_allclose(vector, r["priced_features"], atol=1e-11)
        np.testing.assert_allclose(r["market_features"], base[r["id"]]["market_features"]+vector,
                                   equal_nan=True, atol=1e-11)
        for k, v in base[r["id"]].items():
            if k != "market_features":
                np.testing.assert_equal(r[k], v)
    result = {"status": "PASS", "scope": "postmatch_refetch_research",
              "independent_pricing_scalar_rows": len(rows), "round39": verify_round(path),
              "notes": "Poisson and settlement arithmetic independent; training refits reuse fit function.",
              "verification_source_hashes": {str(p): hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (Path(__file__), ROOT/"scripts/verify_change_joint_markets.py")}}
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n")
    print(json.dumps(result, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.root, a.output)
