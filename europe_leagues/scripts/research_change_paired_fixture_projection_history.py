"""第119轮固定本场攻防配对投影；继承118完整参考与冻结父链。"""
import copy
import math

import numpy as np
from scripts.research_change_reference_mean_history import ReferenceMeanHistory


class PairedFixtureProjectionHistory(ReferenceMeanHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, native, verify)
        self.checks.update(independent_paired_fixture_projection=0,
                           independent_paired_fixture_side_decode=0)

    def build(self, rows):
        frozen = super().build(rows)
        self.reference_features = copy.deepcopy(frozen)
        out = []
        for r in frozen:
            v = np.asarray(r["cp_features"])
            assert v.shape == (16,)
            sides = [v[4:8]+sign*v[:4]/2+v[12:16]+sign*v[8:12]/2
                     for sign in (1, -1)]
            home = (sides[0][[0, 2]]+sides[1][[1, 3]])/2-math.log(2.)
            away = (sides[1][[0, 2]]+sides[0][[1, 3]])/2-math.log(2.)
            projection = np.r_[home-away, (home+away)/2]
            if self.verify:
                decoded = []
                for side in (0, 1):
                    cells = []
                    for c in range(4):
                        residual = float(v[4+c]) + (float(v[c])/2 if side == 0 else -float(v[c])/2)
                        reference = float(v[12+c]) + (float(v[8+c])/2 if side == 0 else -float(v[8+c])/2)
                        cells.append(residual+reference)
                    decoded.append(cells)
                np.testing.assert_allclose(sides, decoded, atol=1e-12, rtol=0)
                scalar_home, scalar_away = [], []
                for k in range(2):
                    scalar_home.append((decoded[0][2*k]+decoded[1][2*k+1])/2-math.log(2.))
                    scalar_away.append((decoded[1][2*k]+decoded[0][2*k+1])/2-math.log(2.))
                scalar = [scalar_home[k]-scalar_away[k] for k in range(2)]
                scalar += [(scalar_home[k]+scalar_away[k])/2 for k in range(2)]
                np.testing.assert_allclose(projection, scalar, atol=1e-12, rtol=0)
                self.checks["independent_paired_fixture_side_decode"] += 8
                self.checks["independent_paired_fixture_projection"] += 4
            assert np.isfinite(projection).all()
            out.append({**r, "cp_features": projection.tolist()})
        return out
