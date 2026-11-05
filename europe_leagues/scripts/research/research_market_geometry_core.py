"""第153轮几何双头的逐日样本外选择；保持第152轮日期协议。"""
import copy
import math
from scipy.optimize import brentq
from scripts.research.research_market_current_core import identity
from scripts.research.research_market_prequential_core import fingerprint, numeric, split
from scripts.research.research_market_geometry_tree import (
    SPECS, CHECKPOINTS, full_fit, full_checks)
from scripts.research.research_market_decision_core import OFFSETS, choose_offset, shift, shrink_rows
from scripts.research.research_market_shrink_core import optimal_weight


class CheckpointCache:
    """Frozen raw inputs; one geometry fit for each league/season/day/spec."""

    def __init__(self, pool, verify=False):
        assert len({r["id"] for r in pool}) == len(pool)
        self.pool = copy.deepcopy(pool)
        self.snapshot = fingerprint(self.pool)
        self.verify = verify
        self.entries, self.checks = {}, {}
        self.fit_calls = self.reuses = 0

    def assert_frozen(self):
        assert fingerprint(self.pool) == self.snapshot, "oof_cache_pool_mutated"
        for entry in self.entries.values():
            assert fingerprint(entry["record"]) == entry["hash"], "oof_cache_record_mutated"

    def get(self, league, season, day, spec):
        key = (league, season, day, spec["design"], spec["depth"])
        if key in self.entries:
            entry = self.entries[key]
            assert fingerprint(entry["record"]) == entry["hash"], "oof_cache_record_mutated"
            self.reuses += 1
            return copy.deepcopy(entry["record"])
        past = [r for r in self.pool if r["league"] == league and r["date"] < day]
        targets = sorted((r for r in self.pool if r["league"] == league
                          and r["season"] == season and r["date"] == day), key=lambda r: r["id"])
        assert targets and identity(past, targets) == season
        ps, meta, extra = full_fit(past, targets, spec)
        record = {
            "league": league, "season": season, "date": day, "spec": copy.deepcopy(spec),
            "training_ids": [r["id"] for r in past], "target_ids": [r["id"] for r in targets],
            "input_hash": fingerprint([numeric(r) for r in past+targets]),
            "fit": meta, "checkpoints": copy.deepcopy(extra["checkpoints"])}
        if self.verify:
            checks = full_checks(past, targets, spec, ps, meta, extra, poison=True)
            for key_name, value in checks.items():
                self.checks[key_name] = (
                    max(self.checks.get(key_name, 0), value) if "max_" in key_name
                    else self.checks.get(key_name, 0)+value)
        self.entries[key] = {"record": record, "hash": fingerprint(record)}
        self.fit_calls += 1
        return copy.deepcopy(record)

    def readback(self):
        self.assert_frozen()
        return [{"record": entry["record"], "hash": entry["hash"]}
                for _, entry in sorted(self.entries.items())]


def fit_predict(past, targets, spec, cache=None):
    season = identity(past, targets)
    assert len({r["id"] for r in past+targets}) == len(past+targets)
    selection, calibration, days, boundary = split(past, season)
    if days:
        assert all(r["season"] == season for r in past if r["date"] >= days[0]), \
            "history_season_time_conflict"
    reasons = (["current_history_fewer_than3_days"] if len(days) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
    meta = {
        "training_ids": [r["id"] for r in past], "target_season": season,
        "current_history_days": days, "boundary": boundary,
        "selection_ids": [r["id"] for r in selection],
        "calibration_ids": [r["id"] for r in calibration],
        "learned": False, "cold_start_reasons": reasons,
        "selected_steps": 0, "selected_lambda": 0., "selected_offset": 0.,
        "selection_checkpoints": [], "offset_candidates": [], "oof_days": []}
    if reasons:
        return [list(r["arms"]["market"]) for r in targets], meta, {}
    cache = cache if cache is not None else CheckpointCache(past)
    expected = [r for r in cache.pool if r["league"] == targets[0]["league"]
                and r["date"] < targets[0]["date"]]
    assert [numeric(r) for r in expected] == [numeric(r) for r in past], "oof_cache_history_conflict"
    records = [cache.get(targets[0]["league"], season, day, spec) for day in days]
    meta["oof_days"] = [
        {"date": r["date"], "training_ids": r["training_ids"], "target_ids": r["target_ids"],
         "learned": r["fit"]["learned"], "cold_start_reasons": r["fit"]["cold_start_reasons"],
         "record_hash": fingerprint(r)} for r in records]
    invalid = [r["date"] for r in records if not r["fit"]["learned"]]
    if invalid:
        meta["cold_start_reasons"] = ["oof_history_fit_ineligible:"+d for d in invalid]
        return [list(r["arms"]["market"]) for r in targets], meta, {"oof_records": records}
    by_id = {key: {point["steps"]: point["probabilities"][j] for point in r["checkpoints"]}
             for r in records for j, key in enumerate(r["target_ids"])}
    checkpoints = []
    for steps in CHECKPOINTS:
        ps = [by_id[r["id"]][steps] for r in selection]
        checkpoints.append({
            "steps": steps, "probabilities": ps, "shrink": optimal_weight(selection, ps)})
    chosen = min(checkpoints, key=lambda r: (
        r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
    steps, weight = chosen["steps"], chosen["shrink"]["lambda"]
    cp = shrink_rows(calibration, [by_id[r["id"]][steps] for r in calibration], weight)
    offset, candidates = choose_offset(calibration, cp)
    qp, fm, fe = full_fit(past, targets, spec, steps=steps)
    assert fm["learned"]
    ps = [shift(p, offset) for p in shrink_rows(targets, qp, weight)]
    assert all(all(math.isfinite(v) and v > 0 for v in p)
               and abs(math.fsum(p)-1) < 1e-10 for p in ps)
    meta.update(
        learned=True, selected_steps=steps, selected_lambda=weight, selected_offset=offset,
        selection_checkpoints=checkpoints, offset_candidates=candidates, full_fit=fm)
    return ps, meta, {"oof_records": records, "full_extra": fe,
                      "unshrunk_targets": qp, "calibration_probabilities": cp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    season = identity(past, targets)
    ordered = sorted((r for r in past if r["season"] == season), key=lambda r: (r["date"], r["id"]))
    dates = sorted({r["date"] for r in ordered})
    boundary = dates[3*len(dates)//4] if len(dates) >= 3 else None
    selection = [r for r in ordered if boundary and r["date"] < boundary]
    calibration = [r for r in ordered if boundary and r["date"] >= boundary]
    assert meta["training_ids"] == [r["id"] for r in past]
    assert meta["target_season"] == season and meta["current_history_days"] == dates
    assert meta["boundary"] == boundary
    assert meta["selection_ids"] == [r["id"] for r in selection]
    assert meta["calibration_ids"] == [r["id"] for r in calibration]
    assert not {r["date"] for r in selection} & {r["date"] for r in calibration}
    result = {
        "partition_checks": 1, "oof_day_identity_checks": 0,
        "shrink_optimality_checks": 0, "offset_candidate_checks": 0,
        "target_pollution_checks": 0, "calibration_to_selection_isolation_checks": 0,
        "max_scalar_error": 0.}
    reasons = (["current_history_fewer_than3_days"] if len(dates) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])
    if not reasons:
        assert len(extra["oof_records"]) == len(meta["oof_days"]) == len(dates)
        invalid = []
        for day, record, receipt in zip(dates, extra["oof_records"], meta["oof_days"]):
            train = [r for r in past if r["date"] < day]
            daily = [r for r in ordered if r["date"] == day]
            assert record["date"] == day < targets[0]["date"]
            assert record["league"] == targets[0]["league"] and record["season"] == season
            assert record["spec"] == spec
            assert record["training_ids"] == record["fit"]["training_ids"] == [r["id"] for r in train]
            assert record["target_ids"] == [r["id"] for r in daily]
            assert record["input_hash"] == fingerprint([numeric(r) for r in train+daily])
            assert receipt == {
                "date": day, "training_ids": record["training_ids"], "target_ids": record["target_ids"],
                "learned": record["fit"]["learned"], "cold_start_reasons": record["fit"]["cold_start_reasons"],
                "record_hash": fingerprint(record)}
            rr = (["fewer_than30_rows"] if len(train) < 30 else [])+(
                ["missing_class"] if {r["label"] for r in train} != {0, 1, 2} else [])
            assert record["fit"]["cold_start_reasons"] == rr and record["fit"]["learned"] == (not rr)
            if rr:
                invalid.append(day)
            else:
                assert [p["steps"] for p in record["checkpoints"]] == list(CHECKPOINTS)
                assert all(len(p["probabilities"]) == len(daily) for p in record["checkpoints"])
            result["oof_day_identity_checks"] += 1
        reasons = ["oof_history_fit_ineligible:"+day for day in invalid]
    assert meta["cold_start_reasons"] == reasons and meta["learned"] == (not reasons)
    if reasons:
        assert ps == [r["arms"]["market"] for r in targets]
        assert meta["selected_steps"] == meta["selected_lambda"] == meta["selected_offset"] == 0
        assert not meta["selection_checkpoints"] and not meta["offset_candidates"]
    else:
        by_id = {key: {p["steps"]: p["probabilities"][j] for p in r["checkpoints"]}
                 for r in extra["oof_records"] for j, key in enumerate(r["target_ids"])}
        assert set(by_id) == {r["id"] for r in selection+calibration}
        assert len(meta["selection_checkpoints"]) == 6
        for steps, record in zip(CHECKPOINTS, meta["selection_checkpoints"]):
            pp = [by_id[r["id"]][steps] for r in selection]
            assert record["steps"] == steps and record["probabilities"] == pp
            market = [r["arms"]["market"][r["label"]] for r in selection]
            delta = [p[r["label"]]-a for r, p, a in zip(selection, pp, market)]

            def derivative(t):
                return math.fsum(-d/(a+t*d) for a, d in zip(market, delta))/len(selection)

            weight = 0. if derivative(0) >= 0 else (
                1. if derivative(1) <= 0 else brentq(derivative, 0, 1, xtol=1e-14))
            assert abs(weight-record["shrink"]["lambda"]) < 1e-10
            loss = math.fsum(
                -math.log(a+record["shrink"]["lambda"]*d) for a, d in zip(market, delta))/len(selection)
            assert abs(loss-record["shrink"]["weighted_nll"]) < 1e-10
            for t, key in ((0., "derivative_zero"), (1., "derivative_one")):
                assert abs(derivative(t)-record["shrink"][key]) < 1e-10
            result["shrink_optimality_checks"] += 1
        chosen = min(meta["selection_checkpoints"], key=lambda r: (
            r["shrink"]["weighted_nll"], r["steps"], r["shrink"]["lambda"]))
        assert (meta["selected_steps"], meta["selected_lambda"]) == (
            chosen["steps"], chosen["shrink"]["lambda"])
        cp = [[(1-meta["selected_lambda"])*a+meta["selected_lambda"]*b
               for a, b in zip(r["arms"]["market"], by_id[r["id"]][meta["selected_steps"]])]
              for r in calibration] if meta["selected_lambda"] else [
                  r["arms"]["market"] for r in calibration]
        assert cp == extra["calibration_probabilities"]

        def scalar_shift(p, offset):
            if offset == 0:
                return list(p)
            d = 1/(1+math.exp(-(math.log(p[1])-math.log1p(-p[1])+offset)))
            return [(1-d)*p[0]/(1-p[1]), d, (1-d)*p[2]/(1-p[1])]

        original = [max(range(3), key=lambda c: p[c]) for p in cp]
        scores = []
        assert len(meta["offset_candidates"]) == len(OFFSETS)
        for offset, record in zip(OFFSETS, meta["offset_candidates"]):
            pp = [scalar_shift(p, offset) for p in cp]
            choices = [max(range(3), key=lambda c: p[c]) for p in pp]
            loss = math.fsum(-math.log(p[r["label"]]) for r, p in zip(calibration, pp))/len(cp)
            accuracy = sum(c == r["label"] for c, r in zip(choices, calibration))/len(cp)
            changed = sum(c != a for c, a in zip(choices, original))/len(cp)
            assert record["offset"] == offset and abs(record["weighted_nll"]-loss) < 1e-10
            assert record["weighted_accuracy"] == accuracy and record["weighted_changed"] == changed
            assert record["objective"] == accuracy-.05*changed
            scores.append((offset, accuracy-.05*changed, loss))
            result["offset_candidate_checks"] += 1
        zero = next(s[2] for s in scores if s[0] == 0)
        assert min((s for s in scores if s[2] <= zero+.01),
                   key=lambda s: (-s[1], abs(s[0]), s[0]))[0] == meta["selected_offset"]
        base_loss = next(r["weighted_nll"] for r in meta["offset_candidates"] if r["offset"] == 0)
        assert all(r["eligible"] == (r["weighted_nll"] <= base_loss+.01)
                   for r in meta["offset_candidates"])
        checks = full_checks(
            past, targets, spec, extra["unshrunk_targets"], meta["full_fit"],
            extra["full_extra"], steps=meta["selected_steps"], poison=False)
        result.update({"full_"+key: value for key, value in checks.items()})
        for row, q, p in zip(targets, extra["unshrunk_targets"], ps):
            raw = list(row["arms"]["market"]) if meta["selected_lambda"] == 0 else [
                (1-meta["selected_lambda"])*a+meta["selected_lambda"]*b
                for a, b in zip(row["arms"]["market"], q)]
            error = max(abs(a-b) for a, b in zip(scalar_shift(raw, meta["selected_offset"]), p))
            assert error < 1e-10
            result["max_scalar_error"] = max(result["max_scalar_error"], error)
        if poison:
            altered = copy.deepcopy(past)
            ids = set(meta["calibration_ids"])
            for row in altered:
                if row["id"] in ids:
                    row["label"] = (row["label"]+1) % 3
            _, mm, ee = fit_predict(altered, targets, spec)
            for key in ("selection_checkpoints", "selected_steps", "selected_lambda"):
                assert mm[key] == meta[key]
            before = [r for r in extra["oof_records"] if r["date"] < boundary]
            after = [r for r in ee["oof_records"] if r["date"] < boundary]
            assert before == after
            result["calibration_to_selection_isolation_checks"] = 1
    if poison:
        changed = copy.deepcopy(targets)
        for row in changed:
            row.update(label=-999, goals=[999, 888], xg=[777, 666])
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
