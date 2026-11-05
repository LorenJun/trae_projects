"""Round 160 evaluation: prior-only hyper-parameter selection over prequential league-day predictions."""
import hashlib
import json
import math
import random
from collections import defaultdict

import numpy as np

WORK = "/Users/bytedance/trae_projects"
SRC = f"{WORK}/change_direction_round139_2026-11-01"
OUT = f"{WORK}/change_direction_round160_2026-11-01"
SEL_DAYS = 20
OLD_W = 0.25


def nll(p, y):
    return -math.log(max(p[y], 1e-12))


def brier(p, y):
    return sum((p[k] - (k == y)) ** 2 for k in range(3))


def outcome_counts(P, Y, ids):
    confusion = [[sum(Y[i] == actual and int(np.argmax(P[i])) == predicted
                      for i in ids) for predicted in range(3)] for actual in range(3)]
    return {"confusion_actual_rows": confusion, "draw_hits": confusion[1][1],
            "draw_false_positives": confusion[0][1]+confusion[2][1],
            "draw_missed": sum(confusion[1])-confusion[1][1]}


def ece(P, Y, bins=10):
    conf = [max(p) for p in P]
    hit = [int(int(np.argmax(p)) == y) for p, y in zip(P, Y)]
    tot = 0.0
    for b in range(bins):
        idx = [i for i, c in enumerate(conf) if b / bins <= c < (b + 1) / bins or (b == bins - 1 and c == 1)]
        if idx:
            tot += len(idx) / len(P) * abs(np.mean([hit[i] for i in idx]) - np.mean([conf[i] for i in idx]))
    return tot


def main():
    feats = {r["id"]: r for r in json.load(open(f"{SRC}/features.json"))}
    folds = json.load(open(f"{SRC}/folds.json"))
    base = {p["id"]: p for p in json.load(open(f"{SRC}/predictions.json"))}
    days = json.load(open(f"{OUT}/prequential_days.json"))
    by_league = defaultdict(list)
    for d in days:
        by_league[d["league"]].append(d)
    for v in by_league.values():
        v.sort(key=lambda d: d["date"])
    configs = sorted({k for d in days for k in d["preds"]})
    fams = {"A_offset_logit": [c for c in configs if c.startswith("A:")],
            "B_dynamic_poisson": [c for c in configs if c.startswith("B:")]}
    fams["AB_any"] = fams["A_offset_logit"] + fams["B_dynamic_poisson"]

    def pred(d, c, i):
        return d["preds"][c][i] if c in d["preds"] else d["market"][i]

    def choose(league, date_, cands, crit):
        prior = [d for d in by_league[league] if d["date"] < date_ and d["preds"]][-SEL_DAYS:]
        if not prior:
            return None, 0
        ts = feats[[d for d in by_league[league] if d["date"] == date_][0]["ids"][0]]["season"]
        best, bv = None, None
        for c in cands:
            s = 0.0
            for d in prior:
                for i, rid in enumerate(d["ids"]):
                    r = feats[rid]
                    w = 1.0 if r["season"] == ts else OLD_W
                    p = pred(d, c, i)
                    s += w * (nll(p, r["label"]) if crit == "nll" else -int(int(np.argmax(p)) == r["label"]))
            if bv is None or s < bv - 1e-12:
                best, bv = c, s
        return best, len(prior)

    targets = []
    for fo in folds:
        for rid in fo["target_ids"]:
            targets.append((fo["league"], fo["date"], rid))
    assert len(targets) == 258
    daymap = {(d["league"], d["date"]): d for d in days}
    schemes = {}
    chosen_log = defaultdict(list)
    for fam, cands in fams.items():
        for crit in ["nll", "hit"]:
            name = f"{fam}_{crit}"
            P = {}
            for (lg, dt) in sorted({(t[0], t[1]) for t in targets}):
                d = daymap[(lg, dt)]
                c, nprior = choose(lg, dt, cands, crit) if d["preds"] else (None, 0)
                chosen_log[name].append({"league": lg, "date": dt, "config": c, "prior_days": nprior})
                for i, rid in enumerate(d["ids"]):
                    P[rid] = pred(d, c, i) if c else d["market"][i]
            schemes[name] = P
    # AB pool: equal log-linear pool of A_nll and B_nll selections
    pool = {}
    for rid in schemes["A_offset_logit_nll"]:
        z = 0.5 * np.log(np.clip(schemes["A_offset_logit_nll"][rid], 1e-9, 1)) + 0.5 * np.log(np.clip(schemes["B_dynamic_poisson_nll"][rid], 1e-9, 1))
        z = np.exp(z)
        pool[rid] = list(z / z.sum())
    schemes["AB_pool_nll"] = pool
    schemes["market"] = {t[2]: base[t[2]]["arms"]["market"] for t in targets}
    schemes["round94_best"] = {t[2]: base[t[2]]["arms"]["round94_best"] for t in targets}

    Y = {t[2]: feats[t[2]]["label"] for t in targets}
    ref = schemes["round94_best"]
    day_of = {t[2]: (t[0], t[1]) for t in targets}
    metrics = {}
    rng = random.Random(160)
    dates = sorted({t[1] for t in targets})
    for name, P in schemes.items():
        ids = [t[2] for t in targets]
        hits = [int(int(np.argmax(P[i])) == Y[i]) for i in ids]
        m = {"n": len(ids), "hits": sum(hits), "acc": sum(hits) / len(ids),
             "nll": float(np.mean([nll(P[i], Y[i]) for i in ids])),
             "brier": float(np.mean([brier(P[i], Y[i]) for i in ids])),
             "ece": ece([P[i] for i in ids], [Y[i] for i in ids]),
             "pred_dist": [sum(int(np.argmax(P[i])) == k for i in ids) for k in range(3)]}
        m.update(outcome_counts(P, Y, ids))
        rh = {i: int(int(np.argmax(ref[i])) == Y[i]) for i in ids}
        m["vs153_gain"] = sum(1 for i, h in zip(ids, hits) if h and not rh[i])
        m["vs153_loss"] = sum(1 for i, h in zip(ids, hits) if not h and rh[i])
        m["by_league"] = {}
        for lg in sorted({t[0] for t in targets}):
            li = [i for i, h in zip(ids, hits) if day_of[i][0] == lg]
            m["by_league"][lg] = [sum(int(int(np.argmax(P[i])) == Y[i]) for i in li), len(li)]
        m["by_month"] = {}
        for mo in sorted({t[1][:7] for t in targets}):
            mi = [i for i in ids if day_of[i][1][:7] == mo]
            m["by_month"][mo] = [sum(int(int(np.argmax(P[i])) == Y[i]) for i in mi), len(mi)]
        byday = defaultdict(list)
        for i, h in zip(ids, hits):
            byday[day_of[i][1]].append(h)
        bs = []
        for _ in range(2000):
            s = [h for dd in (rng.choice(dates) for _ in dates) for h in byday[dd]]
            bs.append(sum(s) / len(s))
        bs.sort()
        m["day_bootstrap_95"] = [bs[50], bs[1949]]
        metrics[name] = m
    # Diagnostic only (look-ahead, not a valid scheme): best fixed config on the 258 targets.
    diag = []
    for c in configs:
        h = 0
        for (lg, dt, rid) in targets:
            d = daymap[(lg, dt)]
            i = d["ids"].index(rid)
            h += int(int(np.argmax(pred(d, c, i))) == Y[rid])
        diag.append((h, c))
    diag.sort(reverse=True)
    json.dump({"metrics": metrics, "posthoc_fixed_config_top10_LOOKAHEAD_DIAGNOSTIC_ONLY": diag[:10],
               "chosen": chosen_log,
               "sources": {p: hashlib.sha256(open(p, "rb").read()).hexdigest() for p in
                           [f"{SRC}/features.json", f"{SRC}/folds.json", f"{SRC}/predictions.json", f"{OUT}/prequential_days.json"]}},
              open(f"{OUT}/metrics.json", "w"), indent=1)
    json.dump({n: {k: P[k] for k in P} for n, P in schemes.items()}, open(f"{OUT}/predictions.json", "w"))
    for n, m in metrics.items():
        print(f"{n:24s} {m['hits']}/258 {m['acc']:.4f} nll={m['nll']:.4f} brier={m['brier']:.4f} ece={m['ece']:.4f} dist={m['pred_dist']} +{m['vs153_gain']}/-{m['vs153_loss']} ci={m['day_bootstrap_95'][0]:.3f}-{m['day_bootstrap_95'][1]:.3f}")
    print("posthoc diag", diag[:5])


if __name__ == "__main__":
    main()
