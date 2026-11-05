"""第120轮完整固定二次基；保留119本场投影及全部父链。"""
import copy

import numpy as np
from scripts.research_change_paired_fixture_projection_history import PairedFixtureProjectionHistory


PAIRS = tuple((i, j) for i in range(4) for j in range(i, 4))


class QuadraticFixtureHistory(PairedFixtureProjectionHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, native, verify)
        self.checks.update(independent_quadratic_products=0,
                           independent_quadratic_original_coordinates=0,
                           independent_quadratic_side_swap=0)

    def build(self, rows):
        frozen = super().build(rows)
        self.fixture_features = copy.deepcopy(frozen)
        out = []
        signs = np.array([-1., -1., 1., 1.])
        for r in frozen:
            v = np.asarray(r["cp_features"])
            assert v.shape == (4,)
            quadratic = np.array([v[i]*v[j] for i, j in PAIRS])
            expanded = np.r_[v, quadratic]
            if self.verify:
                scalar = [float(v[i])*float(v[j]) for i, j in PAIRS]
                np.testing.assert_array_equal(expanded[:4], r["cp_features"])
                np.testing.assert_array_equal(expanded[4:], scalar)
                swapped = v*signs
                swap_products = [float(swapped[i])*float(swapped[j]) for i, j in PAIRS]
                expected = [float(quadratic[k])*signs[i]*signs[j]
                            for k, (i, j) in enumerate(PAIRS)]
                np.testing.assert_array_equal(swap_products, expected)
                self.checks["independent_quadratic_products"] += 10
                self.checks["independent_quadratic_original_coordinates"] += 4
                self.checks["independent_quadratic_side_swap"] += 14
            assert np.isfinite(expanded).all()
            out.append({**r, "cp_features": expanded.tolist()})
        return out
