"""Round 161: draw/upset-aware model families, strict per-league prior-only prequential evaluation.

Families:
  C  Dixon-Coles dynamic Poisson with low-score rho (draw inflation), market log-pool.
  D  Elo-style xG-margin rating + ordered-logit (draw band) fitted on prior rows.
  E  Similar-odds analog (kNN over market probs + trend features) empirical outcome frequency.
  F  Hierarchical pooled offset logit: pooled cross-league prior rows (date < target) + league-specific
     deviation shrunk to pool; predicts for the target league only (league-specific parameters).
Each family output also gets a prior-only Top1 decision layer (class multipliers chosen on prior days).
"""
import json
import math
import os
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson

WORK = "/Users/bytedance/trae_projects"
SRC = f"{WORK}/change_direction_round139_2026-11-01"
OUT = f"{WORK}/change_direction_round161_2026-11-01"
OLD_W = 0.25
MIN_TRAIN = 30
ROWS = None


def load():
    return json.load(open(f"{SRC}/features.json"))


def init():
    global ROWS
    ROWS = load()


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def pool(mk, p, w):
    z = (1 - w) * np.log(np.clip(mk, 1e-9, 1)) + w * np.log(np.clip(p, 1e-9, 1))
    z = np.exp(z - z.max(-1, keepdims=True))
    return z / z.sum(-1, keepdims=True)


# ---------- C: Dixon-Coles ----------
def dc_matrix(lh, la, rho):
    g = np.arange(11)
    M = np.outer(poisson.pmf(g, lh), poisson.pmf(g, la))
    M[0, 0] *= max(1e-6, 1 - lh * la * rho)
    M[0, 1] *= max(1e-6, 1 + lh * rho)
    M[1, 0] *= max(1e-6, 1 + la * rho)
    M[1, 1] *= max(1e-6, 1 - rho)
    p = np.array([np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()])
    return p / p.sum()


def fit_strength(train, target_date, xi, mix):
    teams = sorted({r["home_id"] for r in train} | {r["away_id"] for r in train})
    ix = {t: i for i, t in enumerate(teams)}
    T = len(teams)
    hi = np.array([ix[r["home_id"]] for r in train])
    ai = np.array([ix[r["away_id"]] for r in train])
    yh = np.array([(1 - mix) * r["goals"][0] + mix * r["xg"][0] for r in train])
    ya = np.array([(1 - mix) * r["goals"][1] + mix * r["xg"][1] for r in train])
    w = np.array([math.exp(-xi * days_between(r["date"], target_date)) for r in train])
    sw = w.sum()

    def fg(th):
        att, de = th[2:2 + T], th[2 + T:]
        lh = th[0] + th[1] + att[hi] - de[ai]
        la = th[0] + att[ai] - de[hi]
        eh, ea = np.exp(lh), np.exp(la)
        loss = (w * (eh - yh * lh + ea - ya * la)).sum() / sw + 0.5 * ((att ** 2).sum() + (de ** 2).sum()) / sw
        rh, ra = w * (eh - yh) / sw, w * (ea - ya) / sw
        g = np.zeros_like(th)
        g[0] = rh.sum() + ra.sum()
        g[1] = rh.sum()
        g[2:2 + T] = np.bincount(hi, rh, T) + np.bincount(ai, ra, T) + att / sw
        g[2 + T:] = -np.bincount(ai, rh, T) - np.bincount(hi, ra, T) + de / sw
        return loss, g

    th0 = np.zeros(2 + 2 * T)
    th0[0] = math.log(max(1e-3, (yh.mean() + ya.mean()) / 2))
    th = minimize(fg, th0, jac=True, method="L-BFGS-B", options={"maxiter": 1000}).x

    def lam(r):
        a_h = th[2 + ix[r["home_id"]]] if r["home_id"] in ix else 0.0
        d_h = th[2 + T + ix[r["home_id"]]] if r["home_id"] in ix else 0.0
        a_a = th[2 + ix[r["away_id"]]] if r["away_id"] in ix else 0.0
        d_a = th[2 + T + ix[r["away_id"]]] if r["away_id"] in ix else 0.0
        return math.exp(th[0] + th[1] + a_h - d_a), math.exp(th[0] + a_a - d_h)

    return lam, w


def fit_rho(train, lam, w):
    # rho by weighted 1x2 likelihood on prior rows (in-sample strengths; rho only 1 dof)
    L = [lam(r) for r in train]
    y = [r["label"] for r in train]
    best, bv = 0.0, None
    for rho in np.linspace(-0.3, 0.3, 13):
        v = -sum(wi * math.log(dc_matrix(lh, la, rho)[yi]) for (lh, la), yi, wi in zip(L, y, w))
        if bv is None or v < bv:
            best, bv = rho, v
    return best


def model_c(train, target, out):
    d = target[0]["date"]
    mk = np.array([r["arms"]["market"] for r in target])
    for xi in [0.003, 0.01]:
        for mix in [0.0, 1.0]:
            lam, w = fit_strength(train, d, xi, mix)
            rho = fit_rho(train, lam, w)
            P = np.array([dc_matrix(*lam(r), rho) for r in target])
            for pw in [0.3, 0.5, 1.0]:
                out[f"C:{xi}:{mix}:{pw}"] = pool(mk, P, pw).tolist()


# ---------- D: Elo + ordered logit ----------
def elo_ratings(rows, k, hfa, upto):
    R = defaultdict(float)
    feats = {}
    for r in sorted(rows, key=lambda r: (r["date"], r["kickoff"], r["id"])):
        if r["date"] >= upto:
            break
        diff = R[r["home_id"]] + hfa - R[r["away_id"]]
        feats[r["id"]] = diff
        e = 1 / (1 + 10 ** (-diff / 400))
        m = r["xg"][0] - r["xg"][1]
        s = 1 / (1 + math.exp(-1.2 * m))
        R[r["home_id"]] += k * (s - e)
        R[r["away_id"]] -= k * (s - e)
    return R, feats


def ordered_fit(x, y, w):
    def nll(th):
        b, c1, dc = th
        c2 = c1 + math.exp(dc)
        eta = b * x
        p_away = 1 / (1 + np.exp(-(c1 - eta)))
        p_ad = 1 / (1 + np.exp(-(c2 - eta)))
        P = np.stack([1 - p_ad, p_ad - p_away, p_away], 1)
        return -(w * np.log(np.clip(P[np.arange(len(y)), y], 1e-12, 1))).sum() + 0.01 * b * b

    return minimize(nll, [0.005, -0.5, math.log(0.8)], method="Nelder-Mead", options={"maxiter": 2000}).x


def ordered_pred(th, x):
    b, c1, dc = th
    c2 = c1 + math.exp(dc)
    eta = b * x
    p_away = 1 / (1 + np.exp(-(c1 - eta)))
    p_ad = 1 / (1 + np.exp(-(c2 - eta)))
    return np.stack([1 - p_ad, p_ad - p_away, p_away], 1)


def model_d(league_rows, train, target, out):
    d = target[0]["date"]
    ts = target[0]["season"]
    mk = np.array([r["arms"]["market"] for r in target])
    mtr = np.array([r["arms"]["market"] for r in train])
    y = np.array([r["label"] for r in train])
    w = np.array([1.0 if r["season"] == ts else OLD_W for r in train])
    for k in [10.0, 25.0]:
        R, feats = elo_ratings(league_rows, k, 60.0, d)
        xt = np.array([feats[r["id"]] for r in train])
        th = ordered_fit(xt, y, w)
        xs = np.array([R[r["home_id"]] + 60.0 - R[r["away_id"]] for r in target])
        P = ordered_pred(th, xs)
        # combined: ordered logit on market log-odds (home-away) + elo diff
        ml = np.log(mtr[:, 0] / mtr[:, 2])
        for pw in [0.3, 0.5, 1.0]:
            out[f"D:{k}:{pw}"] = pool(mk, P, pw).tolist()
        z = (xt - xt.mean()) / (xt.std() + 1e-9)
        zs = (xs - xt.mean()) / (xt.std() + 1e-9)
        th2 = ordered_fit(ml + 0.0 * z, y, w)  # market-only ordered baseline (draw band learned)
        out[f"D:mkord:{k}"] = ordered_pred(th2, np.log(mk[:, 0] / mk[:, 2])).tolist()
        for a in [0.1, 0.25]:
            x2 = ml + a * z
            th3 = ordered_fit(x2, y, w)
            out[f"D:mkelo:{k}:{a}"] = ordered_pred(th3, np.log(mk[:, 0] / mk[:, 2]) + a * zs).tolist()


# ---------- E: similar-odds analog ----------
def model_e(train_all, target, out):
    # analog pool: same league prior rows (train_all = same league, date < d)
    ts = target[0]["season"]
    M = np.array([r["arms"]["market"] for r in train_all])
    C = np.array([r["change_features"][:12] for r in train_all])
    cm, cs = C.mean(0), C.std(0) + 1e-9
    Cz = (C - cm) / cs
    y = np.array([r["label"] for r in train_all])
    w = np.array([1.0 if r["season"] == ts else OLD_W for r in train_all])
    mk = np.array([r["arms"]["market"] for r in target])
    for K in [15, 30, 60]:
        for beta in [0.0, 0.1]:
            preds = []
            for r, m in zip(target, mk):
                cz = (np.array(r["change_features"][:12]) - cm) / cs
                dist = np.abs(M - m).sum(1) + beta * np.abs(Cz - cz).mean(1)
                idx = np.argsort(dist)[:K]
                cnt = np.array([1.0, 1.0, 1.0]) * 0.5 + np.bincount(y[idx], w[idx], 3)
                preds.append(cnt / cnt.sum())
            for pw in [0.3, 0.5]:
                out[f"E:{K}:{beta}:{pw}"] = pool(mk, np.array(preds), pw).tolist()


# ---------- F: hierarchical pooled offset logit ----------
def model_f(all_prior, league, target, out):
    ts = target[0]["season"]
    keys = ["recent_poisson"]
    def x(r):
        v = list(np.log(np.clip(r["recent_poisson"], 1e-6, 1)))
        c = r["change_features"]
        return v + c[:24]
    X = np.array([x(r) for r in all_prior])
    mu, sd = X.mean(0), X.std(0) + 1e-9
    X = (X - mu) / sd
    Xs = (np.array([x(r) for r in target]) - mu) / sd
    off = np.log(np.clip([r["arms"]["market"] for r in all_prior], 1e-9, 1))
    offs = np.log(np.clip([r["arms"]["market"] for r in target], 1e-9, 1))
    y = np.array([r["label"] for r in all_prior])
    isl = np.array([r["league"] == league for r in all_prior], float)
    w = np.array([1.0 if r["season"] == ts else OLD_W for r in all_prior])
    n, p = X.shape
    Y = np.eye(3)[y]
    for lam_g in [30.0, 300.0]:
        for lam_l in [30.0, 300.0]:
            def fg(th):
                Bg, Wg = th[:2], th[2:2 + 2 * p].reshape(2, p)
                Bl, Wl = th[2 + 2 * p:4 + 2 * p], th[4 + 2 * p:].reshape(2, p)
                z = off.copy()
                z[:, 1:] += Bg + X @ Wg.T + isl[:, None] * (Bl + X @ Wl.T)
                z -= z.max(1, keepdims=True)
                lp = z - np.log(np.exp(z).sum(1, keepdims=True))
                P = np.exp(lp)
                sw = w.sum()
                loss = -(w * (Y * lp).sum(1)).sum() / sw + 0.5 / sw * (lam_g * (Wg ** 2).sum() + lam_l * ((Wl ** 2).sum() + (Bl ** 2).sum()))
                G = (w[:, None] * (P - Y))[:, 1:] / sw
                Gl = G * isl[:, None]
                g = np.concatenate([G.sum(0), (G.T @ X + lam_g / sw * Wg).ravel(),
                                    Gl.sum(0) + lam_l / sw * Bl, (Gl.T @ X + lam_l / sw * Wl).ravel()])
                return loss, g
            th = minimize(fg, np.zeros(4 + 4 * p), jac=True, method="L-BFGS-B", options={"maxiter": 500}).x
            Bg, Wg = th[:2], th[2:2 + 2 * p].reshape(2, p)
            Bl, Wl = th[2 + 2 * p:4 + 2 * p], th[4 + 2 * p:].reshape(2, p)
            z = offs.copy()
            z[:, 1:] += Bg + Xs @ Wg.T + Bl + Xs @ Wl.T
            z = np.exp(z - z.max(1, keepdims=True))
            out[f"F:{lam_g}:{lam_l}"] = (z / z.sum(1, keepdims=True)).tolist()


def run_day(key, poison_target=False):
    league, d = key
    league_rows = [r for r in ROWS if r["league"] == league]
    train = [r for r in league_rows if r["date"] < d]
    all_prior = [r for r in ROWS if r["date"] < d]
    target = [dict(r) for r in league_rows if r["date"] == d]
    if poison_target:
        for r in target:
            r["label"], r["goals"], r["xg"] = -999, [-999, -999], [-999.0, -999.0]
        poisoned = {r["id"] for r in target}
        league_rows = [r for r in league_rows if r["id"] not in poisoned] + target
    out = {}
    if len(train) >= MIN_TRAIN:
        model_c(train, target, out)
        model_d(league_rows, train, target, out)
        model_e(train, target, out)
        model_f(all_prior, league, target, out)
    return {"league": league, "date": d, "ids": [r["id"] for r in target],
            "market": [r["arms"]["market"] for r in target], "n_train": len(train), "preds": out}


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = load()
    keys = sorted({(r["league"], r["date"]) for r in rows}, key=lambda k: (k[1], k[0]))
    with ProcessPoolExecutor(max_workers=6, initializer=init) as ex:
        days = list(ex.map(run_day, keys, chunksize=4))
    json.dump(days, open(f"{OUT}/prequential_days.json", "w"))
    print("days", len(days), "configs", len({k for d in days for k in d["preds"]}), flush=True)


if __name__ == "__main__":
    main()
