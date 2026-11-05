"""Round 162: market-offset models with lineup/rotation/injury and market-movement features.

Same strict per-league prior-only prequential protocol as rounds 160-161. Two estimators per feature set:
  G  league-only offset multinomial logit (L2)
  H  hierarchical pooled offset logit (all leagues date<d shared + league deviation), league-specific output
"""
import json
import math
import os
from concurrent.futures import ProcessPoolExecutor

import numpy as np
from scipy.optimize import minimize

WORK = "/Users/bytedance/trae_projects"
SRC = f"{WORK}/change_direction_round139_2026-11-01"
OUT = f"{WORK}/change_direction_round162_2026-11-01"
OLD_W = 0.25
MIN_TRAIN = 30
ROWS = None


def lg(x):
    return math.log(max(x, 1.0) )


def xvec(r, m, kind):
    mv, L = m["movement"], m["lineup"]
    h, a = L["home"], L["away"]
    move = mv["eu_dp"] + [mv["ah_dline"], mv["ah_dwater"], mv["ah_water_gap"], mv["ou_line"] - 2.5,
                          mv["ou_dline"], mv["ou_dover"]] + mv["kelly_d"] + [k - 0.9 for k in mv["kelly_f"]]
    ok = float(L["ok"])
    line = [ok,
            ok * (lg(h["xi_value"]) - lg(a["xi_value"])),
            ok * (lg(h["xi_value"]) - lg(h["squad_value"]) - (lg(a["xi_value"]) - lg(a["squad_value"]))),
            ok * (h["xi_overlap"] - a["xi_overlap"]), ok * (h["gk_change"] - a["gk_change"]),
            ok * (2 - h["xi_overlap"] - a["xi_overlap"])]
    inj = [ok * (h["inj_n"] - a["inj_n"]), ok * (lg(h["inj_value"] + 1) - lg(a["inj_value"] + 1))]
    rp = list(np.log(np.clip(r["recent_poisson"], 1e-6, 1)))
    return {"move": move, "lineup": line, "lineup_inj": line + inj, "move_lineup": move + line,
            "move_lineup_inj": move + line + inj, "move_lineup_rp": move + line + rp}[kind]


KINDS = ["move", "lineup", "lineup_inj", "move_lineup", "move_lineup_inj", "move_lineup_rp"]


def load():
    rows = json.load(open(f"{SRC}/features.json"))
    m = {x["id"]: x for x in json.load(open(f"{OUT}/lineup_movement_features.json"))}
    for r in rows:
        r["_m"] = m[r["id"]]
    return rows


def init():
    global ROWS
    ROWS = load()


def fit(X, off, y, w, isl, lam_g, lam_l, hier):
    n, p = X.shape
    Y = np.eye(3)[y]
    sw = w.sum()

    def fg(th):
        Bg, Wg = th[:2], th[2:2 + 2 * p].reshape(2, p)
        Bl, Wl = th[2 + 2 * p:4 + 2 * p], th[4 + 2 * p:].reshape(2, p)
        z = off.copy()
        z[:, 1:] += Bg + X @ Wg.T + (isl[:, None] * (Bl + X @ Wl.T) if hier else 0)
        z -= z.max(1, keepdims=True)
        lp = z - np.log(np.exp(z).sum(1, keepdims=True))
        P = np.exp(lp)
        loss = -(w * (Y * lp).sum(1)).sum() / sw + 0.5 / sw * (lam_g * (Wg ** 2).sum() + lam_l * ((Wl ** 2).sum() + (Bl ** 2).sum()))
        G = (w[:, None] * (P - Y))[:, 1:] / sw
        Gl = G * isl[:, None] if hier else np.zeros_like(G)
        return loss, np.concatenate([G.sum(0), (G.T @ X + lam_g / sw * Wg).ravel(),
                                     Gl.sum(0) + lam_l / sw * Bl, (Gl.T @ X + lam_l / sw * Wl).ravel()])

    return minimize(fg, np.zeros(4 + 4 * p), jac=True, method="L-BFGS-B", options={"maxiter": 500}).x


def predict(th, X, off, p):
    Bg, Wg = th[:2], th[2:2 + 2 * p].reshape(2, p)
    Bl, Wl = th[2 + 2 * p:4 + 2 * p], th[4 + 2 * p:].reshape(2, p)
    z = off.copy()
    z[:, 1:] += Bg + X @ Wg.T + Bl + X @ Wl.T
    z = np.exp(z - z.max(1, keepdims=True))
    return z / z.sum(1, keepdims=True)


def run_day(key, poison_target=False):
    league, d = key
    target = [dict(r) for r in ROWS if r["league"] == league and r["date"] == d]
    if poison_target:
        for r in target:
            r["label"], r["goals"], r["xg"] = -999, [-999, -999], [-999.0, -999.0]
    train_l = [r for r in ROWS if r["league"] == league and r["date"] < d]
    allp = [r for r in ROWS if r["date"] < d]
    out = {}
    if len(train_l) >= MIN_TRAIN:
        ts = target[0]["season"]
        offs = np.log(np.clip([r["arms"]["market"] for r in target], 1e-9, 1))
        for kind in KINDS:
            for hier, rows in ((False, train_l), (True, allp)):
                X = np.array([xvec(r, r["_m"], kind) for r in rows], float)
                mu, sd = X.mean(0), X.std(0)
                sd[sd < 1e-9] = 1.0
                X = (X - mu) / sd
                Xs = (np.array([xvec(r, r["_m"], kind) for r in target], float) - mu) / sd
                off = np.log(np.clip([r["arms"]["market"] for r in rows], 1e-9, 1))
                y = np.array([r["label"] for r in rows])
                w = np.array([1.0 if r["season"] == ts else OLD_W for r in rows])
                isl = np.array([r["league"] == league for r in rows], float)
                grid = [(lg_, ll) for lg_ in (10.0, 100.0, 1000.0) for ll in ((30.0, 300.0) if hier else (1e9,))]
                for lam_g, lam_l in grid:
                    th = fit(X, off, y, w, isl, lam_g, lam_l, hier)
                    out[f"{'H' if hier else 'G'}:{kind}:{lam_g}:{lam_l if hier else 0}"] = predict(th, Xs, offs, X.shape[1]).tolist()
    return {"league": league, "date": d, "ids": [r["id"] for r in target],
            "market": [r["arms"]["market"] for r in target], "n_train": len(train_l), "preds": out}


def main():
    rows = load()
    keys = sorted({(r["league"], r["date"]) for r in rows}, key=lambda k: (k[1], k[0]))
    with ProcessPoolExecutor(max_workers=6, initializer=init) as ex:
        days = list(ex.map(run_day, keys, chunksize=4))
    json.dump(days, open(f"{OUT}/prequential_days.json", "w"))
    print("days", len(days), "configs", len({k for d in days for k in d["preds"]}), flush=True)


if __name__ == "__main__":
    main()
