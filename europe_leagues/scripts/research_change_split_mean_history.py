"""第116轮仅拆分攻防月初权重；完整重建111–115冻结父链。"""
import copy

import numpy as np
from scripts.research_change_adaptive_mean_projection_history import AdaptiveMeanProjectionHistory
from scripts.research_change_split_weight_math import fit_weights, verify_weights


class SplitMeanHistory(AdaptiveMeanProjectionHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, native, verify)
        self.split_weights = {}
        self.checks.update(independent_split_channel_optima=0,
                           independent_shared_constraint_equalities=0,
                           independent_split_mean_projection=0)

    def split_weight(self, key):
        if key not in self.split_weights:
            parent = self.weights[key]
            weights = fit_weights(parent["cells"])
            if self.verify:
                for field, count in verify_weights(parent["cells"], weights,
                                                    parent["weights"]).items():
                    self.checks[field] += count
            self.split_weights[key] = {**parent, "weights": weights,
                                       "shared_parent_weights": parent["weights"]}
        return self.split_weights[key]

    def build(self, rows):
        frozen = super().build(rows)
        self.mean_features = copy.deepcopy(frozen)
        out = []
        for r in frozen:
            key = tuple(r["mixture_freeze_key"])
            weights = self.split_weight(key)["weights"]
            cp = np.asarray(self.original_index[r["id"]]["cp_features"])
            assert cp.shape == (44,)
            sides = []
            for sign in (1, -1):
                v = cp[22:]+sign*cp[:22]/2
                a, d = v[:4], v[4:8]
                sides.append(a-d+np.asarray(weights)*d)
            vector = np.r_[sides[0]-sides[1], (sides[0]+sides[1])/2]
            if self.verify:
                # Independent coordinates; same arithmetic order as the
                # frozen parent decoding, avoiding unregistered rounding changes.
                values = [[float(cp[22+c])+sign*float(cp[c])/2 for c in range(8)]
                          for sign in (1, -1)]
                means = [[v[c]-v[4+c]+float(weights[c])*v[4+c] for c in range(4)]
                         for v in values]
                scalar = [a-b for a, b in zip(*means)]
                scalar += [(a+b)/2 for a, b in zip(*means)]
                np.testing.assert_array_equal(vector, scalar)
                self.checks["independent_split_mean_projection"] += 8
            out.append({**r, "cp_features": vector.tolist()})
        return out

    def audit(self):
        return {**super().audit(), "monthly_split_weights":
                [v for _, v in sorted(self.split_weights.items())]}
