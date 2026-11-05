"""独立重算第131轮四项盘口位置；只核验来源字段，不训练模型。"""
import argparse
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_three_seasons import load, save
from scripts.research_change_causal_pressure_conversion import digest
from scripts.research_change_market_residual import snapshot_index
from scripts.verify_change_priced_distribution import scalar_prices
from scripts.research_change_latent_secondary import secondary_context
from domain.direction_market_cohort import reparse_asian
from domain.market_quality import parse_handicap_value


def rebuild(workspace):
    directory = workspace/"change_direction_round39_2026-10-31"
    hashes = dict(load(directory/"source_hashes.json"))
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    archives = [Path(p) for p in hashes if p.endswith(".gz")]
    assert len(archives) == 1
    indexed = snapshot_index(archives[0])
    rows = load(directory/"features.json")
    receipts = {q["id"]: q for q in load(directory/"pricing_receipts.json")}
    assert len(rows) == len(receipts) == 1433
    contexts, evidence, maximum = {}, [], 0.
    for row in rows:
        receipt = receipts[row["id"]]
        original = row["market_evidence"]
        if "path" in original:
            path = original["path"]
            assert path in hashes and digest(path) == hashes[path], path
            snapshot = load(Path(path))
        else:
            path = str(archives[0])
            snapshot = indexed[original["canonical_snapshot_sha256"]]
        s = reparse_asian(snapshot)[0]
        asian, totals = s["亚值"]["final"], s["大小球"]["final"]
        ah = parse_handicap_value(next(asian[k] for k in
            ("handicap_value", "handicap", "handicap_text") if asian.get(k) is not None))
        ou = float(totals["line"])
        aprice = scalar_prices(asian, ("home_water", "away_water"),
            s["亚值"].get("format") or s["亚值"].get("water_format"))
        oprice = scalar_prices(totals, ("over", "under"),
            s["大小球"].get("format") or s["大小球"].get("water_format"))
        assert ah is not None and math.isfinite(ah) and math.isfinite(ou)
        assert min(*aprice, *oprice) > 1. and ou >= 0
        assert ah == receipt["handicap"] and ou == receipt["totals_line"]
        assert aprice == receipt["asian_prices"] and oprice == receipt["totals_prices"]
        # 独立标量表达式与候选比值表达式不同；不把权重当作净胜概率。
        values = [float(ah), ou, math.log(aprice[1])-math.log(aprice[0]),
                  math.log(oprice[1])-math.log(oprice[0])]
        candidate = secondary_context(receipt)
        error = max(abs(a-b) for a, b in zip(values, candidate))
        assert error < 1e-14
        maximum = max(maximum, error)
        ratios = [aprice[1]/math.fsum(aprice), oprice[1]/math.fsum(oprice)]
        np.testing.assert_allclose(ratios, row["priced_features"][10:12], atol=1e-12, rtol=0)
        assert row["id"] not in contexts
        contexts[row["id"]] = candidate
        evidence.append({"id": row["id"], "date": row["date"], "league": row["league"],
            "market_match_id": original.get("match_id"), "source": path,
            "source_sha256": hashes[path], "source_context": values,
            "asian_decimal_prices": aprice, "totals_decimal_prices": oprice})
    for p in (directory/"features.json", directory/"pricing_receipts.json",
              Path(__file__).resolve(), ROOT/"scripts/research_change_latent_secondary.py",
              ROOT/"scripts/verify_change_priced_distribution.py"):
        hashes[str(p)] = digest(p)
    for p, sha in hashes.items():
        assert digest(p) == sha, p
    return contexts, {"status": "PASS_SOURCE_FIELDS_ONLY", "source_rows": len(contexts),
        "independent_field_coordinates": 4*len(contexts), "max_context_error": maximum,
        "interpretation": "nonpush_stake_weight_log_ratios_not_win_probabilities",
        "no_model_fit": True, "production_activation": False, "evidence": evidence,
        "source_hashes": hashes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, default=ROOT.parent)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    assert args.output.parent.is_dir() and not args.output.exists()
    _, receipt = rebuild(args.workspace.resolve())
    save(args.output, receipt)
    assert load(args.output) == receipt
    print("SOURCE_FIELDS_ONLY_PASS", receipt["source_rows"],
        receipt["independent_field_coordinates"], receipt["max_context_error"], flush=True)
