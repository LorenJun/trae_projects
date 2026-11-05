"""第115轮仅保留冻结过程均值；完整保留父核验。"""
import copy

import numpy as np
from scripts.research_change_adaptive_mixture_history import AdaptiveMixtureHistory
from scripts.research_change_causal_opponent_changepoint import age_days


class AdaptiveMeanProjectionHistory(AdaptiveMixtureHistory):
    def build(self, rows):
        full_native = self.native
        requested = {r["id"] for r in rows}
        # A pollution probe needs every 180-day weight-training parent, not
        # unrelated earlier classifier training rows. Full native builds remain
        # unchanged; all raw state/noise dependencies remain accessible.
        if requested != set(full_native):
            cutoffs = {(r["league"], r["date"][:7]+"-01") for r in rows}
            required = requested | {identity for identity, r in full_native.items()
                                    if any(r["league"] == league and
                                           1 <= age_days(month, r["date"]) <= 180
                                           for league, month in cutoffs)}
            self.native = {identity: r for identity, r in full_native.items()
                           if identity in required}
            for league, month in cutoffs:
                expected = {identity for identity, r in full_native.items()
                            if r["league"] == league and
                            1 <= age_days(month, r["date"]) <= 180}
                assert expected <= set(self.native)
        try:
            parents = super().build(rows)
        finally:
            self.native = full_native
        self.parent_features = copy.deepcopy(parents)
        self.checks.setdefault("independent_scalar_mean_projection", 0)
        self.checks.setdefault("independent_mean_side_reconstruction", 0)
        for r in parents:
            cp = np.asarray(r["cp_features"])
            assert cp.shape == (28,)
            sides = [(cp[14:]+sign*cp[:14]/2)[:4] for sign in (1, -1)]
            result = np.r_[sides[0]-sides[1], (sides[0]+sides[1])/2]
            if self.verify:
                scalar_sides = [[float(cp[14+c])+sign*float(cp[c])/2
                                 for c in range(4)] for sign in (1, -1)]
                independent = [a-b for a, b in zip(*scalar_sides)]
                independent += [(a+b)/2 for a, b in zip(*scalar_sides)]
                np.testing.assert_array_equal(result, independent)
                self.checks["independent_scalar_mean_projection"] += 8
                for s, sign in enumerate((1, -1)):
                    for c in range(4):
                        restored = float(result[4+c])+sign*float(result[c])/2
                        assert abs(restored-scalar_sides[s][c]) < 1e-12
                        self.checks["independent_mean_side_reconstruction"] += 1
            r["cp_features"] = result.tolist()
        return parents
