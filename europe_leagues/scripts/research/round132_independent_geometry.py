"""独立按历史摘要组装71维，不调用候选输入或投影。"""
import math
import numpy as np
from scripts.diagnose_change_shared_latent_comparison import scale
from scripts.diagnose_change_latent_context_comparison import raw_context


def independent_inputs(rows, markets, secondary):
    result = []
    for q in rows:
        cp = q["cp_features"]
        assert len(cp) == 64
        trend = cp[:18]+cp[32:50]
        assert trend == q["conversion_trend_features"]
        extra = cp[18:32]+cp[50:64]
        result.append(trend+raw_context(markets[q["id"]]["market_probability"])+secondary[q["id"]]+extra)
    x = np.asarray(result)
    assert x.shape == (len(rows), 71) and np.isfinite(x).all()
    return x


def geometry(training, targets, raw, markets, secondary, record):
    ids = [q["id"] for q in training]
    wn = np.array([1. if q["season"] == "2026" else .25 for q in training])
    wn /= wn.sum()
    x, xt = independent_inputs(training, markets, secondary), independent_inputs(targets, markets, secondary)
    for a, b in ((x, "training"), (xt, "target")):
        for lo, hi, key in ((36, 39, "market_context"), (39, 43, "secondary_market_context"),
                            (43, 71, "conditional_context")):
            np.testing.assert_allclose(a[:, lo:hi], record[b+"_"+key], atol=1e-14, rtol=0)
    z, xm, xs = scale(x.tolist(), wn)
    supervision = []
    for q in training:
        r, m = raw[q["id"]], markets[q["id"]]
        assert all(r[k] == q[k] for k in ("id", "date", "league", "home_id", "away_id", "label"))
        assert all(m[k] == q[k] for k in ("id", "date", "league", "label"))
        supervision.append([float(k == r["label"])-(float(m["market_probability"][k])
            if record["supervision_kind"] == "onehot_minus_market" else 0.) for k in range(3)])
    np.testing.assert_allclose(supervision, record["supervision_values"], atol=1e-15, rtol=0)
    y, ym, ys = scale(supervision, wn)
    for a, key in ((xm, "input_mean"), (xs, "input_scale"), (ym, "outcome_mean"), (ys, "outcome_scale")):
        np.testing.assert_allclose(a, record[key], atol=1e-12, rtol=0)
    if record["rank"] == 4:
        assert ids == record["auxiliary_training_ids"]
        aux = []
        for q in training:
            v = raw[q["id"]]["process_statistics"][0]
            aux.append([math.log1p(v[0]), -math.log1p(v[1]), -float(v[2]),
                        float(v[3]), math.log1p(v[4]), -math.log1p(v[5])])
        a, am, ast = scale(aux, wn)
        np.testing.assert_allclose(am, record["auxiliary_mean"], atol=1e-12, rtol=0)
        np.testing.assert_allclose(ast, record["auxiliary_scale"], atol=1e-12, rtol=0)
        y = np.c_[y, .5*a]
    else:
        assert record["auxiliary_training_ids"] == [] and record["auxiliary_mean"] is None
    gram = sum(float(w)*np.outer(v, v) for w, v in zip(wn, z))+.3*np.eye(71)
    cross = sum(float(w)*np.outer(a, b) for w, a, b in zip(wn, z, y))
    lower = np.linalg.cholesky(gram)
    white = np.linalg.solve(lower, cross)
    eigen, vectors = np.linalg.eigh(white@white.T)
    p = np.linalg.solve(lower.T, vectors[:, np.argsort(eigen)[::-1][:record["rank"]]])
    saved = np.array(record["projection"])
    for k in range(record["rank"]):
        if p[:, k]@gram@saved[:, k] < 0:
            p[:, k] *= -1
    error = float(np.max(abs(p-saved)))
    assert error < 2e-8
    target_latent = ((xt-xm)/xs)@p
    t, lm, ls = scale(z@p, wn)
    np.testing.assert_allclose(lm, record["latent_mean"], atol=1e-10, rtol=0)
    np.testing.assert_allclose(ls, record["latent_scale"], atol=1e-10, rtol=0)
    return t, (target_latent-lm)/ls, wn, error
