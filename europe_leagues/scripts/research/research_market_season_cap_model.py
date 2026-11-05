"""158独立缓存和完整模型；选轮、校准保持156/157口径。"""
import copy

from scripts.research.research_market_current_core import identity
from scripts.research.research_market_prequential_core import fingerprint, numeric
from scripts.research.research_market_geometry_core import CheckpointCache as ParentCache
from scripts.research.research_market_recent_core import partition
from scripts.research.research_market_separate_core import supervision, assemble
from scripts.research.research_market_decision_core import choose_offset
from scripts.research.research_market_support_core import optimum, choose
from scripts.research.research_market_season_cap_tree import (
    SPECS, ALGORITHM, CHECKPOINTS, full_fit, full_checks)
from scripts.research.research_market_season_cap_weights import (
    WEIGHT_POLICY, independent_weights)


class CheckpointCache(ParentCache):
    def get(self, league, season, day, spec):
        key = (ALGORITHM, league, season, day, spec["design"], spec["depth"])
        if key in self.entries:
            entry = self.entries[key]
            assert fingerprint(entry["record"]) == entry["hash"], "oof_cache_record_mutated"
            assert entry["record"]["fit"]["algorithm"] == ALGORITHM
            assert entry["record"]["fit"]["training_weight_policy"]["policy"] == WEIGHT_POLICY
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
            for name, value in checks.items():
                self.checks[name] = (max(self.checks.get(name, 0), value) if "max_" in name
                                     else self.checks.get(name, 0)+value)
        self.entries[key] = {"record": record, "hash": fingerprint(record)}
        self.fit_calls += 1
        return copy.deepcopy(record)


def fit_predict(past, targets, spec, cache=None):
    season = identity(past, targets)
    assert len({r["id"] for r in past+targets}) == len(past+targets)
    if cache is not None:
        assert isinstance(cache, CheckpointCache), "wrong_tree_algorithm_cache"
    selection, calibration, days, boundary = partition(past)
    reasons = (["recent_history_fewer_than3_days"] if len(days) < 3 else [])+(
        ["selection_fewer_than5_rows"] if len(selection) < 5 else [])+(
        ["calibration_fewer_than5_rows"] if len(calibration) < 5 else [])+(
        ["selection_no_non_draw_supervision"] if not supervision(selection, 1) else [])
    meta = {
        "training_ids": [r["id"] for r in past], "target_season": season,
        "recent_history_days": days, "boundary": boundary,
        "selection_ids": [r["id"] for r in selection],
        "calibration_ids": [r["id"] for r in calibration],
        "selection_supervision_ids": [[r["id"] for r in supervision(selection, h)] for h in (0, 1)],
        "learned": False, "cold_start_reasons": reasons,
        "selected_steps": [0, 0], "selected_lambda": [0., 0.], "selected_offset": 0.,
        "selection_checkpoints": [[], []], "offset_candidates": [], "oof_days": [],
        "algorithm": ALGORITHM, "training_weight_policy": WEIGHT_POLICY}
    if reasons:
        return [list(r["arms"]["market"]) for r in targets], meta, {}
    cache = cache if cache is not None else CheckpointCache(past)
    expected = [r for r in cache.pool if r["league"] == targets[0]["league"]
                and r["date"] < targets[0]["date"]]
    assert [numeric(r) for r in expected] == [numeric(r) for r in past], "oof_cache_history_conflict"
    records = []
    for day in days:
        seasons = {r["season"] for r in past if r["date"] == day}
        assert len(seasons) == 1, "oof_day_season_conflict"
        records.append(cache.get(targets[0]["league"], next(iter(seasons)), day, spec))
    meta["oof_days"] = [
        {"date": r["date"], "season": r["season"], "training_ids": r["training_ids"],
         "target_ids": r["target_ids"], "learned": r["fit"]["learned"],
         "cold_start_reasons": r["fit"]["cold_start_reasons"], "record_hash": fingerprint(r)}
        for r in records]
    invalid = [r["date"] for r in records if not r["fit"]["learned"]]
    if invalid:
        meta["cold_start_reasons"] = ["oof_history_fit_ineligible:"+d for d in invalid]
        return [list(r["arms"]["market"]) for r in targets], meta, {"oof_records": records}
    by_id = {key: {p["steps"]: p["probabilities"][j] for p in r["checkpoints"]}
             for r in records for j, key in enumerate(r["target_ids"])}
    points, chosen = [], []
    for head in (0, 1):
        local = []
        for steps in CHECKPOINTS:
            pp = [by_id[r["id"]][steps] for r in selection]
            local.append({"steps": steps, "probabilities": pp,
                          "shrink": optimum(selection, pp, head)})
        chosen.append(choose(local))
        points.append(local)
    steps = [q["steps"] for q in chosen]
    cp = assemble(calibration, [by_id[r["id"]][steps[0]] for r in calibration],
                  [by_id[r["id"]][steps[1]] for r in calibration], chosen)
    offset, candidates = choose_offset(calibration, cp)
    qp, fm, fe = full_fit(past, targets, spec, steps=max(steps))
    assert fm["learned"]
    full_points = {p["steps"]: p["probabilities"] for p in fe["checkpoints"]}
    ps = assemble(targets, full_points[steps[0]], full_points[steps[1]], chosen, offset)
    meta.update(learned=True, selected_steps=steps,
                selected_lambda=[q["shrink"]["lambda"] for q in chosen], selected_offset=offset,
                selection_checkpoints=points, offset_candidates=candidates, full_fit=fm)
    return ps, meta, {"oof_records": records, "full_extra": fe,
                      "unshrunk_targets": qp, "calibration_probabilities": cp}


def independent_checks(past, targets, spec, ps, meta, extra, poison=True):
    from scripts.research.research_market_season_cap_selection import selection_checks
    result = selection_checks(past, targets, spec, ps, meta, extra)
    assert meta["algorithm"] == ALGORITHM and meta["training_weight_policy"] == WEIGHT_POLICY
    for record in extra.get("oof_records", []):
        assert record["fit"]["algorithm"] == ALGORITHM
        train = [r for r in past if r["date"] < record["date"]]
        _, wm = independent_weights(train)
        saved = record["fit"]["training_weight_policy"]
        assert set(saved) == set(wm)
        for key, value in wm.items():
            assert (abs(saved[key]-value) < 1e-10 if isinstance(value, float)
                    else saved[key] == value)
        result["oof_weight_policy_checks"] = result.get("oof_weight_policy_checks", 0)+1
    if meta["learned"]:
        checks = full_checks(past, targets, spec, extra["unshrunk_targets"], meta["full_fit"],
                             extra["full_extra"], steps=max(meta["selected_steps"]), poison=False)
        result.update({"full_"+key: value for key, value in checks.items()})
        if poison:
            altered = copy.deepcopy(past)
            ids = set(meta["calibration_ids"])
            for row in altered:
                if row["id"] in ids:
                    row["label"] = (row["label"]+1) % 3
            _, mm, ee = fit_predict(altered, targets, spec)
            for key in ("selection_checkpoints", "selected_steps", "selected_lambda"):
                assert mm[key] == meta[key]
            boundary = meta["boundary"]
            assert [r for r in extra["oof_records"] if r["date"] < boundary] == [
                r for r in ee["oof_records"] if r["date"] < boundary]
            result["calibration_to_selection_isolation_checks"] = 1
    if poison:
        changed = copy.deepcopy(targets)
        for row in changed:
            row.update(label=-999, goals=[999, 888], xg=[777, 666])
        pp, mm, _ = fit_predict(past, changed, spec)
        assert pp == ps and mm == meta
        result["target_pollution_checks"] = 1
    return result
