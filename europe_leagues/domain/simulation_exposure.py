"""当前模拟关闭；零仓位仍入账，使日/同场暴露可以对账。"""
from collections import defaultdict


def record_disabled_exposure(repository, connection, source, publication_id):
    fixture_id = source.get("fixture_id")
    run_id = source.get("run_id")
    as_of = source.get("run_as_of")
    if not fixture_id or not run_id or not as_of:
        raise ValueError("exposure_identity_missing")
    return repository.append_in_transaction(connection, "simulation_exposure", run_id, {
        "fixture_id": fixture_id, "run_id": run_id, "publication_record_id": publication_id,
        "day": str(as_of)[:10], "correlation_group": fixture_id,
        "enabled": False, "stake_fraction": 0.0, "capital_basis": "unassigned",
        "reason": "simulation_policy_and_daily_exposure_not_qualified",
    }, idempotency_key=publication_id)


def exposure_report(repository):
    days, fixtures = defaultdict(float), defaultdict(float)
    rows = repository.list_records("simulation_exposure")
    for record in rows:
        item = record["payload"]
        if item.get("enabled") is not False or item.get("stake_fraction") != 0:
            raise ValueError("unqualified_simulation_exposure")
        days[item["day"]] += item["stake_fraction"]
        fixtures[item["correlation_group"]] += item["stake_fraction"]
    return {"enabled": False, "records": len(rows), "day_exposure": dict(days),
            "same_fixture_exposure": dict(fixtures), "total_fraction": 0.0,
            "parlay_value_available": False, "reason": "correlation_not_qualified"}
