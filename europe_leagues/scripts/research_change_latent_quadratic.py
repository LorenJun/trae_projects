"""第124轮冻结共享投影后的完整二次基；全部缩放仅用既往训练。"""
import math
import numpy as np
from scripts.research_change_group_information import weights
from scripts.research_change_shared_latent import project, standardize, POLICY as PARENT
from scripts.research_change_team_changepoint import fit, verify_fit

PARENTS = {
    "latent_quadratic_outcome_native": "latent_outcome_native",
    "latent_quadratic_joint_native": "latent_joint_native",
    "latent_quadratic_joint_offset": "latent_joint_offset",
}
SPECS = {n: ["cp", n.endswith("offset"), .3 if n.endswith("offset") else .03]
         for n in PARENTS}
POLICY = {**PARENT, "ranks": {n: PARENT["ranks"][p] for n, p in PARENTS.items()},
          "projection_parents": PARENTS, "quadratic_order": "linear_then_i_le_j",
          "quadratic_off_diagonal_weight": math.sqrt(2),
          "quadratic_dimensions": {n: 5 if "outcome" in n else 14 for n in PARENTS},
          "latent_training_standardization": True}


def basis(t, verify=False):
    r = t.shape[1]
    pairs = [(i, j) for i in range(r) for j in range(i, r)]
    b = np.c_[t, np.column_stack([t[:, i]*t[:, j]*(1 if i == j else math.sqrt(2))
                                  for i, j in pairs])]
    assert b.shape[1] == r*(r+3)//2 and np.isfinite(b).all()
    if verify:
        scalar = [[float(row[i]) for i in range(r)]+
                  [float(row[i])*float(row[j])*(1 if i == j else math.sqrt(2))
                   for i, j in pairs] for row in t]
        np.testing.assert_allclose(b, scalar, atol=1e-12, rtol=0)
    return b, pairs


def quadratic_fit(training, targets, name, verify=False, gradients=False):
    past, future, record = project(training, targets, PARENTS[name], verify)
    wn = weights(training)
    wn /= wn.sum()
    latent = np.array([q["cp_features"] for q in past])
    latent_target = np.array([q["cp_features"] for q in future])
    t, mean, scale = standardize(latent, wn, verify)
    tt = (latent_target-mean)/scale
    b, pairs = basis(t, verify)
    bt, tpairs = basis(tt, verify)
    assert pairs == tpairs and b.shape[1] == POLICY["quadratic_dimensions"][name]
    tr = [{**q, "cp_features": v.tolist()} for q, v in zip(past, b)]
    te = [{**q, "cp_features": v.tolist()} for q, v in zip(future, bt)]
    ps, info = fit(tr, te, SPECS[name])
    count = verify_fit(tr, te, ps, SPECS[name], info, gradients) if verify else 0
    record.update(latent_mean=mean.tolist(), latent_scale=scale.tolist(),
                  quadratic_dimension=b.shape[1], quadratic_pairs=[list(p) for p in pairs],
                  polynomial_mean=info[0].mean_.tolist(),
                  polynomial_scale=info[0].scale_.tolist())
    return ps, record, count
