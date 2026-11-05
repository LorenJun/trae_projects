"""Generic prior-only selection evaluator across prequential rounds (160+).

For each target league-day, choose (config, draw/away decision multiplier) using only the previous
SEL_DAYS league-days' prequential predictions of the same league. Reports full-258 metrics.
Usage: evaluate_prequential_selection.py OUT_NAME ROUND_DIR[,ROUND_DIR...] FAMILY_PREFIX[,..]
"""
import hashlib
import json
import math
import random
import sys
from collections import defaultdict

import numpy as np

WORK = "/Users/bytedance/trae_projects"
SRC = f"{WORK}/change_direction_round139_2026-11-01"
OLD_W = 0.25
MULTS = [(1.0, 1.0)] + [(dm, am) for dm in (1.0, 1.1, 1.2, 1.3) for am in (0.9, 1.0, 1.1) if (dm, am) != (1.0, 1.0)]


def nll(p, y):
    return -math.log(max(p[y], 1e-12))


def adj(p, m):
    q = [p[0], p[1] * m[0], p[2] * m[1]]
    return int(np.argmax(q))


def ece(P, Y, bins=10):
    conf = np.array([max(p) for p in P])
    hit = np.array([int(int(np.argmax(p)) == y) for p, y in zip(P, Y)])
    b = np.minimum((conf * bins).astype(int), bins - 1)
    return float(sum((b == k).mean() * abs(hit[b == k].mean() - conf[b == k].mean()) for k in range(bins) if (b == k).any()))


def main():
    out_name, dirs, prefixes = sys.argv[1], sys.argv[2].split(","), sys.argv[3].split(",")
    sel_days = int(sys.argv[4]) if len(sys.argv) > 4 else 20
    feats = {r["id"]: r for r in json.load(open(f"{SRC}/features.json"))}
    folds = json.load(open(f"{SRC}/folds.json"))
    base = {p["id"]: p for p in json.load(open(f"{SRC}/predictions.json"))}
    merged = {}
    for dd in dirs:
        for d in json.load(open(f"{WORK}/{dd}/prequential_days.json")):
            k = (d["league"], d["date"])
            if k not in merged:
                merged[k] = {"league": d["league"], "date": d["date"], "ids": d["ids"], "market": d["market"], "preds": {}}
            assert merged[k]["ids"] == d["ids"]
            merged[k]["preds"].update(d["preds"])
    by_league = defaultdict(list)
    for d in merged.values():
        by_league[d["league"]].append(d)
    for v in by_league.values():
        v.sort(key=lambda d: d["date"])
    configs = sorted({k for d in merged.values() for k in d["preds"] if any(k.startswith(p) for p in prefixes)})
    targets = [(fo["league"], fo["date"], rid) for fo in folds for rid in fo["target_ids"]]
    assert len(targets) == 258
    Y = {r: feats[r]["label"] for r in feats}

    def pred(d, c, i):
        return d["preds"][c][i] if c in d["preds"] else d["market"][i]

    schemes, decisions, chosen = {}, {}, defaultdict(list)
    for mode in ["nll", "hit", "hit_mult"]:
        P, D = {}, {}
        for lg, dt in sorted({(t[0], t[1]) for t in targets}):
            d = merged[(lg, dt)]
            prior = [x for x in by_league[lg] if x["date"] < dt and x["preds"]][-sel_days:]
            ts = feats[d["ids"][0]]["season"]
            best, bv = (None, (1.0, 1.0)), None
            if d["preds"] and prior:
                for c in configs:
                    mults = MULTS if mode == "hit_mult" else [(1.0, 1.0)]
                    for m in mults:
                        s = 0.0
                        for x in prior:
                            for i, rid in enumerate(x["ids"]):
                                w = 1.0 if feats[rid]["season"] == ts else OLD_W
                                p = pred(x, c, i)
                                if mode == "nll":
                                    s += w * nll(p, Y[rid])
                                else:
                                    s += -w * int(adj(p, m) == Y[rid]) + 1e-4 * w * nll(p, Y[rid])
                        if bv is None or s < bv - 1e-12:
                            best, bv = (c, m), s
            chosen[mode].append({"league": lg, "date": dt, "config": best[0], "mult": best[1], "prior_days": len(prior)})
            for i, rid in enumerate(d["ids"]):
                p = pred(d, best[0], i) if best[0] else d["market"][i]
                P[rid] = p
                D[rid] = adj(p, best[1])
        schemes[f"{out_name}_{mode}"] = P
        decisions[f"{out_name}_{mode}"] = D
    ref = {t[2]: int(np.argmax(base[t[2]]["arms"]["round94_best"])) for t in targets}
    rng = random.Random(161)
    dates = sorted({t[1] for t in targets})
    metrics = {}
    for name, P in schemes.items():
        ids = [t[2] for t in targets]
        dec = decisions[name]
        hits = {i: int(dec[i] == Y[i]) for i in ids}
        byday = defaultdict(list)
        for lg, dt, i in targets:
            byday[dt].append(hits[i])
        bs = sorted(sum(h for dd in s for h in byday[dd]) / sum(len(byday[dd]) for dd in s)
                    for s in ([rng.choice(dates) for _ in dates] for _ in range(2000)))
        metrics[name] = {
            "n": 258, "hits": sum(hits.values()), "acc": sum(hits.values()) / 258,
            "nll": float(np.mean([nll(P[i], Y[i]) for i in ids])),
            "brier": float(np.mean([sum((P[i][k] - (k == Y[i])) ** 2 for k in range(3)) for i in ids])),
            "ece": ece([P[i] for i in ids], [Y[i] for i in ids]),
            "pred_dist": [sum(dec[i] == k for i in ids) for k in range(3)],
            "vs153_gain": sum(1 for i in ids if hits[i] and ref[i] != Y[i]),
            "vs153_loss": sum(1 for i in ids if not hits[i] and ref[i] == Y[i]),
            "by_league": {lg: [sum(hits[i] for l2, _, i in targets if l2 == lg), sum(1 for l2, _, _ in targets if l2 == lg)] for lg in sorted({t[0] for t in targets})},
            "day_bootstrap_95": [bs[50], bs[1949]],
        }
    diag = []
    for c in configs:
        h = sum(int(int(np.argmax(pred(merged[(lg, dt)], c, merged[(lg, dt)]["ids"].index(i)))) == Y[i]) for lg, dt, i in targets)
        diag.append((h, c))
    diag.sort(reverse=True)
    srcs = [f"{SRC}/features.json", f"{SRC}/folds.json"] + [f"{WORK}/{dd}/prequential_days.json" for dd in dirs]
    json.dump({"metrics": metrics, "chosen": chosen, "posthoc_fixed_config_LOOKAHEAD_DIAGNOSTIC_ONLY": diag[:15],
               "sources": {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in srcs}},
              open(f"{WORK}/{dirs[-1]}/metrics_{out_name}.json", "w"), indent=1)
    for n, m in metrics.items():
        print(f"{n:28s} {m['hits']}/258 {m['acc']:.4f} nll={m['nll']:.4f} brier={m['brier']:.4f} ece={m['ece']:.4f} dist={m['pred_dist']} +{m['vs153_gain']}/-{m['vs153_loss']} ci={m['day_bootstrap_95'][0]:.3f}-{m['day_bootstrap_95'][1]:.3f}")
    print("posthoc(lookahead diag)", diag[:6])


if __name__ == "__main__":
    main()
