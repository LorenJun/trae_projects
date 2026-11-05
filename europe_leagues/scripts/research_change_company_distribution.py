"""公司欧赔分布和变盘分歧的变化残差；不猜测被缩写公司身份。"""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import numpy as np
from scripts.research_change_joint_markets import fit_predict
from scripts.research_change_direction import summarize
from scripts.research_change_market_residual import snapshot_index

SPECS = {f"companies_{scope}_r{ridge}": ("offset", scope, ridge, .25)
         for scope in ("market", "joint") for ridge in (.3, 3.)}
POLICY = {"scope": "postmatch_refetch_research", "production_activation": False,
          "league_independent": True, "same_beijing_day_exclusive": True,
          "previously_inspected_cohort": True, "untouched_holdout": False,
          "company_identity": "raw_label_only_no_guessed_mapping",
          "duplicate_conflicting_label": "exclude_all",
          "explicit_aggregate_rows": "exclude", "quantiles": [.1, .5, .9],
          "maximum_logit_correction": .75}


def company_distribution(snapshot):
    groups = defaultdict(list)
    for c in snapshot["欧赔"].get("companies") or []:
        name = str(c.get("company") or "")
        if not name or any(k in name for k in ("均", "平均", "最大", "最小")):
            continue
        final, initial = c.get("final") or {}, c.get("initial") or {}
        odds = [final.get(k) for k in ("home", "draw", "away")]
        if not all(isinstance(v, (int, float)) and np.isfinite(v) and v > 1 for v in odds):
            continue
        old = [initial.get(k) for k in ("home", "draw", "away")]
        if not all(isinstance(v, (int, float)) and np.isfinite(v) and v > 1 for v in old):
            old = None
        groups[name].append((odds, old))
    final, changes, margins, conflicts, receipts = [], [], [], [], []
    for name in sorted(groups):
        values = groups[name]
        if any(v != values[0] for v in values[1:]):
            conflicts.append(name)
            continue
        odds, old = values[0]
        raw = 1/np.array(odds)
        p = raw/raw.sum()
        final.append(p)
        margins.append(raw.sum()-1)
        delta = None
        if old is not None:
            prev = 1/np.array(old)
            delta = p-prev/prev.sum()
            changes.append(delta)
        receipts.append({"label": name, "final_odds": odds, "initial_odds": old,
                         "probabilities": p.tolist(),
                         "change": None if delta is None else delta.tolist()})
    vector = []
    for values in (final, changes):
        vector.extend(np.quantile(values, [.1, .5, .9], axis=0).ravel().tolist()
                      if values else [float("nan")]*9)
    if final:
        a = np.array(final)
        vector.extend(np.mean(np.eye(3)[a.argmax(axis=1)], axis=0).tolist())
        vector.extend(np.mean(a[:, 1, None] > a[:, [0, 2]], axis=0).tolist())
        vector.extend(np.quantile(margins, [.1, .5, .9]).tolist())
    else:
        vector.extend([float("nan")]*8)
    if changes:
        d = np.array(changes)
        vector.extend(np.mean(d > .005, axis=0).tolist())
        vector.extend(np.mean(d < -.005, axis=0).tolist())
    else:
        vector.extend([float("nan")]*6)
    vector.extend([min(len(final), 50)/50, len(changes)/max(len(final), 1)])
    assert len(vector) == 34
    return vector, {"accepted": receipts, "conflicting_labels": conflicts}


def run(source, output):
    source, output = Path(source).resolve(), Path(output).resolve()
    assert output.parent.is_dir() and not output.exists()
    features, before = [json.loads((source/(n+".json")).read_text())
                        for n in ("features", "predictions")]
    assert len(features) == 1433 and len(before) == 258
    paths = [source/"features.json", source/"predictions.json", Path(__file__),
             ROOT/"scripts/research_change_joint_markets.py",
             ROOT/"scripts/research_change_compact.py",
             ROOT/"scripts/research_change_market_residual.py"]
    provenance = source.parent/"change_direction_round2_2026-10-31/source_hashes.json"
    archive_hashes = json.loads(provenance.read_text())
    archives = [Path(p) for p in archive_hashes if p.endswith(".gz")]
    assert len(archives) == 1
    archive = archives[0]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == archive_hashes[str(archive)]
    indexed = snapshot_index(archive)
    paths.extend([provenance, archive])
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
        vector, receipt = company_distribution(snapshot)
        enriched.append({**r, "company_features": vector,
                         "market_features": r["market_features"]+vector})
        receipts.append({"id": r["id"], **receipt})
    fi = {r["id"]: r for r in enriched}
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
                arms = {"market": r["arms"]["market"], "round13_best": best}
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
        print(day, len(rows), "company distribution complete", flush=True)
    summary = {**summarize(rows, list(rows[0]["arms"])), "policy": POLICY,
               "feature_rows": len(enriched),
               "company_count_range": [min(len(r["accepted"]) for r in receipts),
                                       max(len(r["accepted"]) for r in receipts)],
               "conflict_rows": sum(bool(r["conflicting_labels"]) for r in receipts)}
    for n, data in (("features", enriched), ("company_receipts", receipts),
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
