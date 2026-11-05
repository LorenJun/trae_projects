"""第123轮联赛独立、训练目标专用的正则化共享低维投影。"""
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_pressure_conversion_history import PressureConversionHistory
from scripts.research_change_team_changepoint import fit, verify_fit

SPECS = {
    "latent_outcome_native": ["cp", False, .03],
    "latent_joint_native": ["cp", False, .03],
    "latent_joint_offset": ["cp", True, .3],
}
POLICY = {
    "projection_ridge": .3, "auxiliary_block_weight": .5,
    "ranks": {"latent_outcome_native": 2, "latent_joint_native": 4, "latent_joint_offset": 4},
    "constant_scale": 1., "variance_floor": 1e-12,
    "auxiliary_training_only": True, "production_activation": False,
}


def standardize(x, wn, independent=False):
    mean = wn@x
    var = wn@((x-mean)**2)
    scale = np.where(var <= 1e-12, 1., np.sqrt(var))
    if independent:
        other_mean = np.array([sum(float(w)*float(v[j]) for w, v in zip(wn, x))
                               for j in range(x.shape[1])])
        other_var = np.array([sum(float(w)*(float(v[j])-other_mean[j])**2
                                  for w, v in zip(wn, x)) for j in range(x.shape[1])])
        np.testing.assert_allclose(mean, other_mean, atol=1e-12, rtol=0)
        np.testing.assert_allclose(var, other_var, atol=1e-12, rtol=0)
    return (x-mean)/scale, mean, scale


def auxiliary(q):
    # 不接受名称推断；字段绑定到同一历史比赛ID的原生主队统计。
    return PressureConversionHistory.values(q, 0)*np.array([1., -1., -1., 1., 1., -1.])


def project(training, targets, name, verify=False):
    assert training and targets
    day, league = targets[0]["date"], targets[0]["league"]
    assert all(q["date"] == day and q["league"] == league for q in targets)
    assert all(q["date"] < day and q["league"] == league for q in training)
    assert len({q["id"] for q in training}) == len(training)
    wn = weights(training)
    wn = wn/wn.sum()
    x = np.array([q["conversion_trend_features"] for q in training])
    xt = np.array([q["conversion_trend_features"] for q in targets])
    assert x.shape[1] == xt.shape[1] == 36
    z, mean, scale = standardize(x, wn, verify)
    y0 = np.eye(3)[[q["label"] for q in training]]
    y, ymean, yscale = standardize(y0, wn, verify)
    auxmean, auxscale = None, None
    if name != "latent_outcome_native":
        a = np.array([q["training_auxiliary"] for q in training])
        assert a.shape == (len(training), 6) and np.isfinite(a).all()
        za, auxmean, auxscale = standardize(a, wn, verify)
        y = np.c_[y, .5*za]
    m = z.T@(wn[:, None]*z)+.3*np.eye(36)
    c = z.T@(wn[:, None]*y)
    eigen, vectors = np.linalg.eigh(m)
    assert eigen.min() > 0
    rootinv = (vectors/np.sqrt(eigen))@vectors.T
    b = rootinv@c
    u, singular, _ = np.linalg.svd(b, full_matrices=False)
    rank = POLICY["ranks"][name]
    p = rootinv@u[:, :rank]
    if verify:
        np.testing.assert_allclose(rootinv@m@rootinv, np.eye(36), atol=1e-11, rtol=0)
        np.testing.assert_allclose(p.T@m@p, np.eye(rank), atol=1e-11, rtol=0)
        # 独立Cholesky白化及对称特征分解；比较M度量的子空间，忽略任意符号。
        chol = np.linalg.cholesky(m)
        bc = np.linalg.solve(chol, c)
        val, vec = np.linalg.eigh(bc@bc.T)
        pc = np.linalg.solve(chol.T, vec[:, np.argsort(val)[::-1][:rank]])
        np.testing.assert_allclose(p@(p.T@m), pc@(pc.T@m), atol=2e-9, rtol=0)
        np.testing.assert_allclose(singular[:rank]**2, np.sort(val)[::-1][:rank],
                                   atol=1e-11, rtol=0)
        # 独立逐行累加交叉矩阵，避免只复读同一矩阵表达式。
        cm = sum(float(w)*np.outer(zi, yi) for w, zi, yi in zip(wn, z, y))
        np.testing.assert_allclose(c, cm, atol=1e-12, rtol=0)
    latent = z@p
    latent_target = ((xt-mean)/scale)@p
    past = [{**q, "cp_features": v.tolist()} for q, v in zip(training, latent)]
    future = [{**q, "cp_features": v.tolist()} for q, v in zip(targets, latent_target)]
    record = {
        "rank": rank, "training_ids": [q["id"] for q in training],
        "training_max_date": max(q["date"] for q in training),
        "auxiliary_training_ids": [] if auxmean is None else [q["id"] for q in training],
        "auxiliary_training_max_date": None if auxmean is None else max(q["date"] for q in training),
        "input_mean": mean.tolist(), "input_scale": scale.tolist(),
        "outcome_mean": ymean.tolist(), "outcome_scale": yscale.tolist(),
        "auxiliary_mean": None if auxmean is None else auxmean.tolist(),
        "auxiliary_scale": None if auxscale is None else auxscale.tolist(),
        "projection": p.tolist(), "singular_values": singular.tolist(),
    }
    return past, future, record


def latent_fit(training, targets, name, verify=False, gradients=False):
    past, future, record = project(training, targets, name, verify)
    ps, info = fit(past, future, SPECS[name])
    count = verify_fit(past, future, ps, SPECS[name], info, gradients) if verify else 0
    return ps, record, count
