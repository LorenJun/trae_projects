"""Read-only rolling cohorts: qualified delivery, internal candidates and trials stay separate."""
from collections import Counter, defaultdict
from datetime import date

from domain.prediction_evidence import BEIJING, metrics, probabilities, parse_time
from storage.revisions import RevisionRepository, digest


def daily_cohorts(samples, *, before_date):
    """Each fixture contributes once per cohort; prior counts exclude the whole same day."""
    date.fromisoformat(before_date)
    grouped = defaultdict(lambda: defaultdict(list))
    seen, excluded = {}, Counter()
    for sample in samples:
        day = sample["day"]
        if day >= before_date:
            excluded["on_or_after_cutoff"] += 1
            continue
        p = probabilities(sample["probabilities"])
        if p is None or type(sample["label"]) is not int or sample["label"] not in (0, 1, 2):
            excluded["invalid_probability_or_label"] += 1
            continue
        cohort = tuple(sample[key] for key in ("league", "mode", "version", "model", "arm"))
        key = (cohort, sample["fixture_id"])
        if key in seen:
            if digest(seen[key]) != digest(sample):
                raise ValueError("rolling_fixture_conflict")
            excluded["duplicate_fixture"] += 1
            continue
        seen[key] = sample
        grouped[cohort][day].append((p, sample["label"]))
    output = []
    for cohort, days in sorted(grouped.items()):
        prior = 0
        for day, rows in sorted(days.items()):
            output.append({**dict(zip(("league", "mode", "version", "model", "arm"), cohort)),
                           "day": day, "samples": len(rows), "prior_samples": prior,
                           "training_cutoff_exclusive": day, "metrics": metrics(rows)})
            prior += len(rows)
    return {"daily_cohorts": output, "exclusions": dict(excluded)}


def build_report(base_dir, *, before_date, as_of):
    date.fromisoformat(before_date)
    clock = parse_time(as_of)
    if not clock or before_date > clock.astimezone(BEIJING).date().isoformat():
        raise ValueError("rolling_cutoff_after_as_of")
    repository = RevisionRepository(base_dir)
    counts, rejected, samples = Counter(), Counter(), []
    kinds = ("evaluation_sample", "candidate_attempt", "fourteen_issue_trial_decision",
             "league_market_inference_receipt")
    records = {kind: repository.list_records(kind) for kind in kinds}
    results = defaultdict(list)
    for row in repository.list_records("result_evidence"):
        if parse_time(row["recorded_at"]) <= clock:
            results[row["entity"]].append(row)

    def label_for(fixture_id, kickoff, league):
        from domain.native_qualification import verify_native_leaf
        valid = []
        for row in results.get(fixture_id, []):
            try:
                if row["payload"].get("league") != league:
                    continue
                native = verify_native_leaf(repository, row, as_of=as_of)
                if parse_time(native["fact"]["kickoff"]) == kickoff:
                    valid.append(native["label"])
            except (ValueError, TypeError, KeyError, OSError):
                rejected["result_source_unqualified"] += 1
        if len(set(valid)) > 1:
            rejected["result_conflict"] += 1
            return None
        return valid[0] if valid else None

    for kind, rows in records.items():
        counts[kind] = len(rows)
        for row in rows:
            record = row["payload"]
            if parse_time(row["recorded_at"]) > clock:
                rejected["record_after_as_of"] += 1
                continue
            try:
                if kind == "evaluation_sample":
                    from domain.evaluation_governance import verify_sample
                    verified = verify_sample(record, repository, base_dir=base_dir)
                    if not verified["eligible"]:
                        rejected.update(verified["reasons"])
                        continue
                    if record.get("mode") != "LIVE_FROZEN":
                        rejected["nonlive_evaluation"] += 1
                        continue
                    manifest = record["model_manifest"]
                    from domain.model_acceptance import package_hash
                    league, fixture_id = record["league"], record["fixture_id"]
                    kickoff = parse_time(record["kickoff"])
                    mode, version = "LIVE_FROZEN", package_hash(manifest)
                    model, arm = str(manifest.get("input_schema")), str(record.get("checkpoint"))
                    p = record["final_probabilities"]
                elif kind == "candidate_attempt":
                    from domain.candidate_evaluation import verify_candidate_sample
                    verified = verify_candidate_sample(base_dir, record["plan"],
                        {"record_id": row["record_id"], "payload_hash": row["payload_hash"]},
                        as_of=as_of)
                    if not verified["eligible"]:
                        rejected.update(verified["reasons"])
                        continue
                    calculated = verified["calculated"]
                    fixture = calculated["fixture"]
                    league, fixture_id = fixture["league"], fixture["fixture_id"]
                    kickoff = parse_time(fixture["kickoff"])
                    plan = repository.get(record["plan"]["record_id"])
                    mode, version = "CANDIDATE_FROZEN", plan["execution_fingerprint"]
                    if not isinstance(version, str):
                        version = digest(version)
                    model, arm = str(plan.get("executor")), str(plan.get("plan_id"))
                    p = dict(zip(("home_win", "draw", "away_win"), calculated["candidate"]))
                else:
                    # These kinds lack independent live acceptance/confirmed delivery.
                    # Count the full queue without granting eligibility by resemblance.
                    rejected["market_trial_not_live_acceptance:" + kind] += 1
                    continue
                if not kickoff:
                    rejected["missing_kickoff"] += 1
                    continue
                day = kickoff.astimezone(BEIJING).date().isoformat()
                if day >= before_date:
                    rejected["on_or_after_cutoff"] += 1
                    continue
                label = label_for(fixture_id, kickoff, league)
                if label is None:
                    rejected["missing_qualified_result"] += 1
                    continue
                samples.append({"league": league, "fixture_id": fixture_id, "day": day,
                                "mode": mode, "version": version, "model": model, "arm": arm,
                                "probabilities": p, "label": label})
            except (ValueError, TypeError, KeyError, OSError) as exc:
                rejected["invalid_record:" + type(exc).__name__] += 1
    rolling = daily_cohorts(samples, before_date=before_date)
    return {"schema": "live_rolling_validation_v1", "as_of": as_of, "before_date": before_date,
            "record_counts": dict(counts), "rejections": dict(rejected), **rolling,
            "eligible_settled_samples": sum(row["samples"] for row in rolling["daily_cohorts"]),
            "status": "MONITORING" if samples else "INSUFFICIENT_LIVE_EVIDENCE",
            "deployment_authorized": False, "model_benefit_verified": False,
            "note": "描述性逐日监测；未拟合、未改权重。内部候选与LIVE_FROZEN分别计数；零样本不验收。"}
