#!/usr/bin/env python3
"""Verify the actual compiled vault without modifying source data."""
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO
import json
from types import SimpleNamespace

import wiki


def require(condition, evidence):
    if not condition:
        raise RuntimeError("verification_failed:" + str(evidence))


def capture(call):
    stream = StringIO()
    with redirect_stdout(stream):
        result = call()
    return result, json.loads(stream.getvalue())


def run_query(**options):
    args = SimpleNamespace(mode="predict", before=None, league=None, text="", include_gaps=False, limit=1000)
    for key, value in options.items():
        setattr(args, key, value)
    return capture(lambda: wiki.query(args))[1]


@wiki.maintained
def main():
    checks = []
    before = wiki.source()[2]
    status, output = capture(wiki.lint)
    require(status == 0, output)
    checks.append("actual_vault_hashes_links_counts_and_freshness")
    m = wiki.load_json(wiki.ROOT / "manifest.json")
    day = wiki.parse_time(m["generated_at"]).astimezone(wiki.BJ).date()
    def eligible_before(boundary):
        return [c for c in m["cases"] if c["prematch_eligible"] and c["date"] < str(boundary)
                and wiki.parse_time(c["knowledge_available_at"]).astimezone(wiki.BJ).date() < boundary]
    old = run_query(before=str(day))
    require(old["selected"] == len(eligible_before(day)), old)
    clocks = [wiki.parse_time(c["knowledge_available_at"]).astimezone(wiki.BJ).date()
              for c in m["cases"] if c["prematch_eligible"]]
    earliest = min(clocks) if clocks else day
    past = run_query(before=str(earliest))
    require(past["selected"] == 0 and not past["patterns"], past)
    checks.append("per_case_preserved_knowledge_clock_and_same_day_exclusion")
    new = run_query(before=str(day + timedelta(days=1)))
    expected = eligible_before(day + timedelta(days=1))
    require(new["selected"] == len(expected), new)
    require(sum(p["n"] for p in new["patterns"]) == len(expected), new)
    checks.append("future_date_only_strict_prematch_subset_and_recomputed_denominator")
    lg = next(c["league"] for c in expected) if expected else "la_liga"
    if not expected:
        lg = next(iter(c["league"] for c in m["cases"]), None)
    single = run_query(before=str(day + timedelta(days=1)), league=lg)
    require(all(p["league"] == lg for p in single["patterns"]), single)
    require(all(c["league"] == lg for c in single["cases"]), single)
    checks.append("league_isolation")
    retrospective = run_query(mode="research")
    require(retrospective["selected"] == m["summary"]["research_cases"], retrospective)
    require(sum(p["n"] for p in retrospective["patterns"]) == retrospective["selected"], retrospective)
    identities = [(c["league"], c["date"], c["source_fields"].get("external_match_id"))
                  for c in m["cases"] if c["research_eligible"]]
    require(len(identities) == len(set(identities)), identities)
    checks.append("duplicate_versions_excluded_from_all_denominators")
    original_source = wiki.source
    try:
        wiki.source = lambda: ({}, {}, "simulated_new_source_version")
        try:
            run_query(mode="research")
        except RuntimeError as exc:
            require("stale_wiki" in str(exc), exc)
        else:
            raise RuntimeError("changed source was accepted")
    finally:
        wiki.source = original_source
    checks.append("stale_source_rejected_without_modifying_actual_source")
    manifest_hash = wiki.file_hash(wiki.ROOT / "manifest.json")
    _, rebuilt = capture(wiki.build)
    require(rebuilt["status"] == "unchanged", rebuilt)
    require(wiki.file_hash(wiki.ROOT / "manifest.json") == manifest_hash, rebuilt)
    checks.append("idempotent_build_preserves_manifest_and_knowledge_clock")
    require(wiki.source()[2] == before, "source_changed_during_verification")
    checks.append("source_logical_records_documents_and_storage_state_unchanged")
    report = {"status": "ok", "verified_at": wiki.datetime.now(wiki.BJ).isoformat(),
              "source_fingerprint": before, "manifest_sha256": manifest_hash,
              "verifier_sha256": wiki.file_hash(wiki.Path(__file__)),
              "summary": m["summary"], "checks": checks}
    wiki.write(wiki.ROOT / "verification.json", wiki.encoded(report) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
