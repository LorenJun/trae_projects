"""第117轮配对风险权重；继承并完整重建111–116冻结父链。"""
import copy

import numpy as np
from scripts.research_change_split_mean_history import SplitMeanHistory
from scripts.research_change_paired_weight_math import fit_weights, verify_weights


class PairedMeanHistory(SplitMeanHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, native, verify)
        self.paired_weights = {}
        self.checks.update(independent_paired_optima=0, independent_paired_gradients=0,
                           independent_home_away_weight_invariance=0,
                           independent_paired_mean_projection=0)

    def paired_weight(self, key):
        if key not in self.paired_weights:
            parent = self.split_weights[key]
            weights = fit_weights(parent["cells"])
            if self.verify:
                for field, count in verify_weights(parent["cells"], weights).items():
                    self.checks[field] += count
            self.paired_weights[key] = {**parent, "weights": weights,
                                       "split_parent_weights": parent["weights"]}
        return self.paired_weights[key]

    def build(self, rows):
        parents = super().build(rows)
        self.split_features = copy.deepcopy(parents)
        result = []
        for row in parents:
            key = tuple(row["mixture_freeze_key"])
            weights = self.paired_weight(key)["weights"]
            cp = np.asarray(self.original_index[row["id"]]["cp_features"])
            assert cp.shape == (44,)
            sides = []
            for sign in (1, -1):
                decoded = cp[22:]+sign*cp[:22]/2
                trend, delta = decoded[:4], decoded[4:8]
                sides.append(trend-delta+np.asarray(weights)*delta)
            vector = np.r_[sides[0]-sides[1], (sides[0]+sides[1])/2]
            if self.verify:
                scalar_sides = []
                for sign in (1, -1):
                    scalar = []
                    for channel in range(4):
                        trend = float(cp[22+channel])+sign*float(cp[channel])/2
                        delta = float(cp[26+channel])+sign*float(cp[4+channel])/2
                        scalar.append(trend-delta+float(weights[channel])*delta)
                    scalar_sides.append(scalar)
                independent = [a-b for a, b in zip(*scalar_sides)]
                independent += [(a+b)/2 for a, b in zip(*scalar_sides)]
                np.testing.assert_array_equal(vector, independent)
                self.checks["independent_paired_mean_projection"] += 8
            result.append({**row, "cp_features": vector.tolist()})
        return result

    def audit(self):
        return {**super().audit(), "monthly_paired_weights":
                [v for _, v in sorted(self.paired_weights.items())]}
