"""第118轮追加本场赛前参考坐标，保留116固定拆分均值。"""
import copy
import math

import numpy as np
from scripts.research_change_split_mean_history import SplitMeanHistory
from scripts.research_change_causal_opponent_changepoint import age_days


class ReferenceMeanHistory(SplitMeanHistory):
    def __init__(self, raw, native, verify=False):
        super().__init__(raw, native, verify)
        self.references = {}
        self.checks.update(independent_fixture_reference_coordinates=0,
                           independent_reference_side_reconstruction=0,
                           independent_fixture_reference_dependencies=0)

    def build(self, rows):
        frozen = super().build(rows)
        self.split_features = copy.deepcopy(frozen)
        out = []
        for r in frozen:
            (base, attacks, defenses), dependencies = self.state(r)
            sides = []
            for side in (0, 1):
                opponent = r[("away_id", "home_id")[side]]
                expected = [base[k, side]*defenses[k].get(opponent, 1.)
                            if direction == 0 else
                            base[k, 1-side]*attacks[k].get(opponent, 1.)
                            for k in (0, 1) for direction in (0, 1)]
                sides.append(np.log1p(expected))
            appendix = np.r_[sides[0]-sides[1], (sides[0]+sides[1])/2]
            if self.verify:
                scalar_sides = []
                for side in (0, 1):
                    opponent = r[("away_id", "home_id")[side]]
                    values = []
                    for c in range(4):
                        process, direction = divmod(c, 2)
                        venue = side if direction == 0 else 1-side
                        factors = defenses if direction == 0 else attacks
                        values.append(math.log1p(
                            float(base[process][venue])*float(factors[process].get(opponent, 1.))))
                    scalar_sides.append(values)
                scalar = [a-b for a, b in zip(*scalar_sides)]
                scalar += [(a+b)/2 for a, b in zip(*scalar_sides)]
                np.testing.assert_allclose(appendix, scalar, atol=1e-12, rtol=0)
                self.checks["independent_fixture_reference_coordinates"] += 8
                for side, sign in enumerate((1, -1)):
                    for c in range(4):
                        assert abs(float(appendix[4+c])+sign*float(appendix[c])/2
                                   -scalar_sides[side][c]) < 1e-12
                        self.checks["independent_reference_side_reconstruction"] += 1
                gap = 1 if r["season"] == "2026" else 2
                independent = sorted(
                    [q for q in self.raw if q["league"] == r["league"]
                     and gap <= age_days(r["date"], q["date"]) <= 365],
                    key=lambda q: (q["date"], q["id"]))
                assert dependencies == [q["id"] for q in independent]
                self.checks["independent_fixture_reference_dependencies"] += len(independent)
            record = {"id": r["id"], "league": r["league"], "date": r["date"],
                      "season": r["season"], "reference": appendix.tolist(),
                      "dependency_ids": list(dependencies)}
            self.references[r["id"]] = record
            assert len(r["cp_features"]) == 8
            out.append({**r, "cp_features": r["cp_features"]+appendix.tolist(),
                        "reference_dependency_ids": list(dependencies)})
        return out

    def audit(self):
        return {**super().audit(), "fixture_references":
                [v for _, v in sorted(self.references.items())]}
