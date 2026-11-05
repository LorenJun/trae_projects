"""R0 pure-market prior: per league, pick the de-vig method by strictly earlier-day NLL."""
import argparse
import math
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from domain.market_devig import METHODS, devig
from scripts.research_change_market_residual import snapshot_index
from scripts.research.research_joint_top1_utility import read, save, digest

DEFAULT = "proportional"  # current production convention; fixed before evaluation
MIN_PRIOR = 30            # earlier same-league rows required before switching method


def nll(p, y):
    return -math.log(max(p[y], 1e-15))


def brier(p, y):
    return sum((v-(k == y))**2 for k, v in enumerate(p))


def summary(rows, key):
    n = len(rows)
    return {"n": n, "hits": sum(max(range(3), key=r[key].__getitem__) == r["label"] for r in rows),
            "nll": sum(nll(r[key], r["label"]) for r in rows)/n,
            "brier": sum(brier(r[key], r["label"]) for r in rows)/n}


def run(work):
    oof_path = work/"complete_chain_oof_2026-11-01/oof.json"
    audit_path = work/"joint_market_field_audit_2026-11-02/audit.json"
    chain_path = work/"joint_ordered_residual_2026-11-02/predictions.json"
    archive = work/"early_season_training_2026-10-28/full_cli/inputs/audited_inputs.json.gz"
    paths = (oof_path, audit_path, chain_path, archive, ROOT/"domain/market_devig.py")
    hashes = {str(p): digest(p) for p in paths}
    targets = {r["id"]: r for r in read(oof_path) if r["reference_target"]}
    chain = {r["id"]: r["arms"]["complete_chain"] for r in read(chain_path)}
    snapshots = snapshot_index(archive)
    rows = []
    for a in read(audit_path)["rows"]:
        ev = a["source_evidence"]
        snap = (snapshots[ev["archive_canonical_sha256"]] if "archive_canonical_sha256" in ev
                else read(Path(ev["path"])))
        final = snap["欧赔"]["final"]
        odds = [final[k] for k in ("home", "draw", "away")]
        t = targets[a["id"]]
        probs = {m: devig(odds, m) for m in METHODS}
        assert max(abs(x-y) for x, y in zip(probs["proportional"], t["market_probability"])) < 1e-12
        rows.append({"id": a["id"], "league": t["league"], "date": t["date"], "label": t["label"],
                     "odds": odds, "probs": probs, "complete_chain": chain[a["id"]]})
    assert len(rows) == 258
    for r in rows:
        prior = [q for q in rows if q["league"] == r["league"] and q["date"] < r["date"]]
        if len(prior) < MIN_PRIOR:
            method, scores = DEFAULT, None
        else:
            scores = {m: sum(nll(q["probs"][m], q["label"]) for q in prior)/len(prior) for m in METHODS}
            method = min(sorted(scores), key=scores.get)
        r.update(method=method, prior_n=len(prior), prior_nll=scores, r0=r["probs"][method])
    for m in METHODS:
        for r in rows:
            r[m] = r["probs"][m]
    result = {"all": {k: summary(rows, k) for k in ("r0", "complete_chain", *METHODS)}}
    for lg in sorted({r["league"] for r in rows}):
        sub = [r for r in rows if r["league"] == lg]
        result[lg] = {k: summary(sub, k) for k in ("r0", "complete_chain")}
        result[lg]["methods_used"] = {m: sum(r["method"] == m for r in sub) for m in METHODS}
    assert hashes == {str(p): digest(p) for p in paths}
    out = work/"r0_market_prior_2026-11-02"
    out.mkdir(exist_ok=True)
    save(out/"predictions.json", [{k: r[k] for k in ("id", "league", "date", "label", "odds",
          "method", "prior_n", "prior_nll", "r0", "complete_chain")} for r in rows])
    save(out/"summary.json", {"status": "ASOF_REPLAY_HISTORICAL_RESEARCH", "default": DEFAULT,
          "min_prior": MIN_PRIOR, "result": result, "source_hashes": hashes,
          "production_changed": False})
    a = result["all"]
    lines = ["# R0 纯市场先验（逐日前序选择去水方法）", "",
             f"每场只用同联赛、北京比赛日更早的2026季目标场选择去水方法；"
             f"前序不足{MIN_PRIOR}场用{DEFAULT}。258场已观察，属于历史研究，不是赛前冻结验收。", "",
             "|口径|命中/258|NLL|Brier|", "|---|---:|---:|---:|"]
    for k in ("r0", "complete_chain", *METHODS):
        lines.append(f"|{k}|{a[k]['hits']}|{a[k]['nll']:.6f}|{a[k]['brier']:.6f}|")
    lines += ["", "|联赛|R0命中|R0 NLL|完整链命中|完整链NLL|方法使用|", "|---|---:|---:|---:|---:|---|"]
    for lg, v in result.items():
        if lg != "all":
            lines.append(f"|{lg}|{v['r0']['hits']}/{v['r0']['n']}|{v['r0']['nll']:.6f}|"
                         f"{v['complete_chain']['hits']}|{v['complete_chain']['nll']:.6f}|{v['methods_used']}|")
    (out/"report.md").write_text("\n".join(lines)+"\n")
    print("R0", a["r0"], "CHAIN", a["complete_chain"], flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work", type=Path, default=ROOT.parent)
    run(p.parse_args().work.resolve())
