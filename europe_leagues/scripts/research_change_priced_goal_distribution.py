"""从真实亚盘/大小球价格拟合研究泊松分布，保留制式推断来源。"""
import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scipy.optimize import brentq
from scipy.special import gammaln
from domain.direction_market_cohort import reparse_asian
from domain.market_water import normalize_water_pair
from domain.market_quality import parse_handicap_value
from scripts.research_change_market_residual import snapshot_index
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_direction import summarize

SPECS = {f"priced_{scope}_r{ridge}": ("offset", scope, ridge, .25)
         for scope in ("market", "joint") for ridge in (.3, 3.)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "distribution_assumption": "independent_poisson_pricing_research",
          "water_policy": "existing_normalizer_inference_provenance_preserved",
          "independent_format_contract_claim": False,
          "initial_quote_used": False, "target_xg_consumed": False}
N = np.arange(81)
LOG_FACTORIAL = gammaln(N+1)
DIFFERENCE = N[:, None]-N[None, :]


def poisson(lam):
    return np.exp(N*np.log(lam)-lam-LOG_FACTORIAL)


def stakes(values, line):
    # quarter lines divide the stake between the adjacent half-goal lines.
    halves = [np.floor(line*2)/2, np.ceil(line*2)/2]
    win = sum((values+v > 1e-10).astype(float) for v in halves)/2
    loss = sum((values+v < -1e-10).astype(float) for v in halves)/2
    return win, loss


def ratio(mass, win, loss):
    w, l = np.sum(mass*win), np.sum(mass*loss)
    assert w+l > 0
    return float(w/(w+l))


def bounded_root(function, low, high):
    a, b = function(low), function(high)
    if a*b > 0:
        return low if abs(a) < abs(b) else high
    return brentq(function, low, high, xtol=1e-10)


def priced_distribution(snapshot, market):
    s, _ = reparse_asian(snapshot)
    asian, totals = s["亚值"]["final"], s["大小球"]["final"]
    ah = parse_handicap_value(next(asian[k] for k in
        ("handicap_value", "handicap", "handicap_text") if asian.get(k) is not None))
    assert ah is not None
    ou = float(totals["line"])
    if np.isfinite(market[6]):
        np.testing.assert_allclose(ah, market[6], atol=1e-12)
    np.testing.assert_allclose(ou, market[8], atol=1e-12)
    ap = normalize_water_pair(asian, ("home_water", "away_water"),
                              s["亚值"].get("format") or s["亚值"].get("water_format"))
    op = normalize_water_pair(totals, fallback_format=s["大小球"].get("format") or
                              s["大小球"].get("water_format"))
    assert ap["available"] and op["available"]
    # Inverse prices determine the model's nonpush stake ratio, not an asserted
    # probability of an outright win; quarter/whole-line pushes are explicit.
    aprice = [ap[k+"_decimal"] for k in ("home_water", "away_water")]
    oprice = [op[k+"_decimal"] for k in ("over", "under")]
    atarget = aprice[1]/sum(aprice)
    otarget = oprice[1]/sum(oprice)
    ow, ol = stakes(N, -ou)
    total = bounded_root(lambda lam: ratio(poisson(lam), ow, ol)-otarget, .1, 12.)
    aw, al = stakes(DIFFERENCE, ah)

    def matrix(home):
        return poisson(home)[:, None]*poisson(total-home)[None, :]

    home = bounded_root(lambda lam: ratio(matrix(lam), aw, al)-atarget, .02, total-.02)
    q = matrix(home)
    q /= q.sum()
    p = [float(q[DIFFERENCE > 0].sum()), float(np.trace(q)),
         float(q[DIFFERENCE < 0].sum())]
    errors = [ratio(q, aw, al)-atarget, ratio(poisson(total), ow, ol)-otarget]
    inferred = [float(v["format_source"] == "legacy_pair_inference") for v in (ap, op)]
    vector = [home, total-home, total, 2*home-total, *p,
              *[v-u for v, u in zip(p, market[:3])], atarget, otarget, *errors, *inferred]
    receipt = {"home_lambda": home, "away_lambda": total-home, "probabilities": p,
               "handicap": ah, "totals_line": ou, "asian_prices": aprice, "totals_prices": oprice,
               "asian_nonpush_stake_ratio": atarget, "totals_nonpush_stake_ratio": otarget,
               "fit_errors": errors, "asian_format": ap, "totals_format": op}
    receipt["text_handicap_recovered"] = not np.isfinite(market[6])
    return vector, receipt


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    features, before = [json.loads((source/(n+".json")).read_text())
                        for n in ("features", "predictions")]
    assert len(features) == 1433 and len(before) == 258
    provenance = source.parent/"change_direction_round2_2026-10-31/source_hashes.json"
    hashes = json.loads(provenance.read_text())
    archives = [Path(p) for p in hashes if p.endswith(".gz")]
    assert len(archives) == 1
    archive = archives[0]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == hashes[str(archive)]
    indexed = snapshot_index(archive)
    paths = [source/"features.json", source/"predictions.json", provenance, archive, Path(__file__),
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py", ROOT/"domain/market_water.py",
             ROOT/"domain/market_quality.py",
             ROOT/"domain/direction_market_cohort.py", ROOT/"scripts/research_change_market_residual.py"]
    enriched, receipts = [], []
    for r in features:
        evidence = r["market_evidence"]
        if "path" in evidence:
            path = Path(evidence["path"])
            assert hashlib.sha256(path.read_bytes()).hexdigest() == evidence["sha256"]
            snapshot = json.loads(path.read_text())
            paths.append(path)
        else:
            snapshot = indexed[evidence["canonical_snapshot_sha256"]]
        vector, receipt = priced_distribution(snapshot, r["market_features"])
        enriched.append({**r, "priced_features": vector,
                         "market_features": r["market_features"]+vector})
        receipts.append({"id": r["id"], **receipt})
    fi = {r["id"]: r for r in enriched}
    ri = {r["id"]: r for r in receipts}
    output.mkdir()
    rows, folds = [], []
    for day in sorted({r["date"] for r in before}):
        for league in sorted({r["league"] for r in before if r["date"] == day}):
            past = [r for r in enriched if r["league"] == league and r["date"] < day]
            targets = [r for r in before if r["league"] == league and r["date"] == day]
            ps = {n: fit_predict(past, [fi[r["id"]] for r in targets], spec)
                  for n, spec in SPECS.items()}
            folds.append({"date": day, "league": league, "training_ids": [r["id"] for r in past]})
            for j, r in enumerate(targets):
                best = r["arms"]["round13_best"]
                arms = {"market": r["arms"]["market"], "round13_best": best,
                        "pricing_poisson": ri[r["id"]]["probabilities"]}
                for n, p in ps.items():
                    arms[n] = p[j]
                    arms[n+"_blend50"] = (.5*np.array(p[j])+.5*np.array(arms["market"])).tolist()
                    pd = p[j][1]
                    cond = np.array(best)[[0, 2]]/sum(np.array(best)[[0, 2]])
                    arms[n+"_old_direction"] = [(1-pd)*cond[0], pd, (1-pd)*cond[1]]
                    cond = np.array(p[j])[[0, 2]]/sum(np.array(p[j])[[0, 2]])
                    arms[n+"_old_draw"] = [(1-best[1])*cond[0], best[1], (1-best[1])*cond[1]]
                rows.append({**{k: r[k] for k in (
                    "id", "league", "date", "label", "home", "away", "goals")}, "arms": arms})
        print(day, len(rows), "priced goal distribution complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(enriched),
               "inferred_format_counts": [sum(r[k]["format_source"] == "legacy_pair_inference"
                                              for r in receipts)
                                          for k in ("asian_format", "totals_format")],
               "bounded_fit_rows": sum(max(abs(v) for v in r["fit_errors"]) > 1e-6 for r in receipts)}
    summary["text_handicap_recovered_rows"] = sum(r["text_handicap_recovered"] for r in receipts)
    for n, data in (("features", enriched), ("pricing_receipts", receipts),
                    ("predictions", rows), ("folds", folds), ("summary", summary),
                    ("policy", {"policy": POLICY, "specs": SPECS})):
        (output/(n+".json")).write_text(json.dumps(data, ensure_ascii=False, indent=2)+"\n")
    (output/"source_hashes.json").write_text(json.dumps({
        str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}, indent=2)+"\n")
    print(json.dumps(sorted(summary["overall"].items(),
                           key=lambda item: item[1]["hits"], reverse=True)[:5], indent=2), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", required=True)
    p.add_argument("--output", required=True)
    a = p.parse_args()
    run(a.source, a.output)
