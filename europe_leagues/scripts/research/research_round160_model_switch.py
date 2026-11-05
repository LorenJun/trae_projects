"""Round 160: switch model family (market-offset multinomial L2 logit + time-decayed dynamic Poisson).

Strict per-league Beijing-day prequential evaluation: every league-day prediction is fitted only on
same-league rows with date < target date. Hyper-parameters for a target day are chosen from prior
league-days' prequential predictions only.
"""
import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from datetime import date

import numpy as np
from scipy.optimize import minimize
from scipy.stats import poisson

WORK = "/Users/bytedance/trae_projects"
SRC = f"{WORK}/change_direction_round139_2026-11-01"
OUT = f"{WORK}/change_direction_round160_2026-11-01"
OLD_W = 0.25
FEATSETS = {
    "poisson": ["recent_poisson"],
    "change": ["change_features"],
    "style": ["style_features"],
    "exposure": ["exposure_features"],
    "game_state": ["game_state_features"],
    "full": ["recent_poisson", "change_features", "style_features", "exposure_features", "game_state_features"],
}
LAMBDAS = [3.0, 10.0, 30.0, 100.0, 300.0, 1000.0]
XIS = [0.003, 0.01, 0.03]
MIXES = [0.0, 0.5, 1.0]
POOLW = [0.0, 0.15, 0.3, 0.5]
MIN_TRAIN = 30
SEL_DAYS = 20

ROWS = None


def load():
    rows = json.load(open(f"{SRC}/features.json"))
    for r in rows:
        r["_rp"] = list(np.log(np.clip(r["recent_poisson"], 1e-6, 1)))
    return rows


def init():
    global ROWS
    ROWS = load()


def vec(r, keys):
    out = []
    for k in keys:
        out.extend(r["_rp"] if k == "recent_poisson" else r[k])
    return out


def weight(r, target_season):
    return 1.0 if r["season"] == target_season else OLD_W


def fit_offset_logit(X, off, y, w, lam):
    n, p = X.shape
    Y = np.eye(3)[y]
    sw = w.sum()

    def fg(theta):
        B = theta[:2]
        W = theta[2:].reshape(2, p)
        z = off.copy()
        z[:, 1:] += B + X @ W.T
        z -= z.max(1, keepdims=True)
        lp = z - np.log(np.exp(z).sum(1, keepdims=True))
        P = np.exp(lp)
        loss = -(w * (Y * lp).sum(1)).sum() / sw + lam / sw * (W ** 2).sum() * 0.5
        G = (w[:, None] * (P - Y))[:, 1:] / sw
        gB = G.sum(0)
        gW = G.T @ X + lam / sw * W
        return loss, np.concatenate([gB, gW.ravel()])

    res = minimize(fg, np.zeros(2 + 2 * p), jac=True, method="L-BFGS-B", options={"maxiter": 500})
    return res.x


def predict_offset_logit(theta, X, off):
    p = X.shape[1]
    z = off.copy()
    z[:, 1:] += theta[:2] + X @ theta[2:].reshape(2, p).T
    z -= z.max(1, keepdims=True)
    P = np.exp(z)
    return P / P.sum(1, keepdims=True)


def logit_offset(m):
    m = np.clip(np.asarray(m, float), 1e-9, 1)
    l = np.log(m)
    return l - l[:, :1]


def model_a(train, target):
    out = {}
    ts = target[0]["season"]
    y = np.array([r["label"] for r in train])
    w = np.array([weight(r, ts) for r in train])
    offt = logit_offset([r["arms"]["market"] for r in train])
    offs = logit_offset([r["arms"]["market"] for r in target])
    for fs, keys in FEATSETS.items():
        Xt = np.array([vec(r, keys) for r in train], float)
        Xs = np.array([vec(r, keys) for r in target], float)
        mu = np.average(Xt, axis=0, weights=w)
        sd = np.sqrt(np.average((Xt - mu) ** 2, axis=0, weights=w))
        sd[sd < 1e-9] = 1.0
        Xt = (Xt - mu) / sd
        Xs = (Xs - mu) / sd
        for lam in LAMBDAS:
            th = fit_offset_logit(Xt, offt, y, w, lam * math.sqrt(Xt.shape[1]))
            out[f"A:{fs}:{lam}"] = predict_offset_logit(th, Xs, offs).tolist()
    return out


def days_between(a, b):
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def fit_poisson(train, target_date, xi, mix):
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
        c, h = th[0], th[1]
        att = th[2:2 + T]
        de = th[2 + T:]
        lh = c + h + att[hi] - de[ai]
        la = c + att[ai] - de[hi]
        eh, ea = np.exp(lh), np.exp(la)
        loss = (w * (eh - yh * lh + ea - ya * la)).sum() / sw + 0.5 * ((att ** 2).sum() + (de ** 2).sum()) / sw
        rh = w * (eh - yh) / sw
        ra = w * (ea - ya) / sw
        g = np.zeros_like(th)
        g[0] = rh.sum() + ra.sum()
        g[1] = rh.sum()
        ga = np.bincount(hi, rh, T) + np.bincount(ai, ra, T) + att / sw
        gd = -np.bincount(ai, rh, T) - np.bincount(hi, ra, T) + de / sw
        g[2:2 + T] = ga
        g[2 + T:] = gd
        return loss, g

    th0 = np.zeros(2 + 2 * T)
    th0[0] = math.log(max(1e-3, (yh.mean() + ya.mean()) / 2))
    res = minimize(fg, th0, jac=True, method="L-BFGS-B", options={"maxiter": 1000})
    return res.x, ix


def poisson_1x2(lh, la):
    g = np.arange(11)
    ph, pa = poisson.pmf(g, lh), poisson.pmf(g, la)
    M = np.outer(ph, pa)
    p = np.array([np.tril(M, -1).sum(), np.trace(M), np.triu(M, 1).sum()])
    return p / p.sum()


def model_b(train, target):
    out = {}
    d = target[0]["date"]
    for xi in XIS:
        for mix in MIXES:
            th, ix = fit_poisson(train, d, xi, mix)
            T = len(ix)
            preds = []
            for r in target:
                a_h = th[2 + ix[r["home_id"]]] if r["home_id"] in ix else 0.0
                d_h = th[2 + T + ix[r["home_id"]]] if r["home_id"] in ix else 0.0
                a_a = th[2 + ix[r["away_id"]]] if r["away_id"] in ix else 0.0
                d_a = th[2 + T + ix[r["away_id"]]] if r["away_id"] in ix else 0.0
                lh = math.exp(th[0] + th[1] + a_h - d_a)
                la = math.exp(th[0] + a_a - d_h)
                preds.append(poisson_1x2(lh, la))
            mk = np.array([r["arms"]["market"] for r in target])
            for pw in POOLW:
                z = (1 - pw) * np.log(np.clip(mk, 1e-9, 1)) + pw * np.log(np.clip(np.array(preds), 1e-9, 1))
                P = np.exp(z)
                out[f"B:{xi}:{mix}:{pw}"] = (P / P.sum(1, keepdims=True)).tolist()
    return out


def run_day(key, poison_target=False):
    league, d = key
    train = [r for r in ROWS if r["league"] == league and r["date"] < d]
    target = [dict(r) for r in ROWS if r["league"] == league and r["date"] == d]
    if poison_target:
        for r in target:
            r["label"] = -999
            r["goals"] = [-999, -999]
            r["xg"] = [-999.0, -999.0]
    market = [r["arms"]["market"] for r in target]
    preds = {}
    if len(train) >= MIN_TRAIN:
        preds.update(model_a(train, target))
        preds.update(model_b(train, target))
    return {"league": league, "date": d, "ids": [r["id"] for r in target], "market": market,
            "n_train": len(train), "max_train_date": max((r["date"] for r in train), default=None), "preds": preds}


def nll(p, y):
    return -math.log(max(p[y], 1e-12))


def main():
    os.makedirs(OUT, exist_ok=True)
    rows = load()
    keys = sorted({(r["league"], r["date"]) for r in rows}, key=lambda k: (k[1], k[0]))
    with ProcessPoolExecutor(max_workers=6, initializer=init) as ex:
        days = list(ex.map(run_day, keys, chunksize=4))
    json.dump(days, open(f"{OUT}/prequential_days.json", "w"))
    print("days", len(days), flush=True)


if __name__ == "__main__":
    main()
