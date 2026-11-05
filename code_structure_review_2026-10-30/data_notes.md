# Data Group Read-Only Structure Review

Date: 2026-10-30

## Scope And Method

- Reviewed `inventory.json` `groups.data` and the corresponding Group 1 list in `review_groups.md`: 26 files, complete current source, not diff-only.
- Added the requested bridge files `europe_leagues/domain/live.py` and `europe_leagues/runtime/browser.py`. These 28 files total 12,642 lines.
- Read relevant direct callers and shared contracts: `enhanced_prediction_workflow.py`, `domain/fourteen_issue_prediction.py`, `runtime/result_sync.py`, `domain/features.py`, `runtime/paths.py`, `storage/revisions.py`, `domain/evidence_records.py`, `domain/source_capture.py`. Caller reads were limited to relevant complete functions, not recursive repository-wide tracing.
- The group document names `domain/types` and `domain/evidence_contracts`, but neither corresponding module exists in this checkout. Actual capture contracts are expressed by dictionaries, `MatchData`, `MatchRecord`, `domain/evidence_records.py`, and `storage/revisions.py`. This inventory mismatch is documentation debt, not an import defect.
- Applied general-workflow Step 3: complete current source, direct caller/return/error context, seven general dimensions, defect classification and severity/confidence checks. Python has no language-specific rule here.
- No business edits, project imports, test execution, network requests, browser startup, credential-file reads, or external delivery. Only the two requested review artifacts were written.
- Did not independently run skill telemetry/start/finish/report-generation scripts: this is a delegated group review with explicit no-network/no-external-delivery constraints and an existing parent review session. Group artifacts are intended for parent aggregation.
- No P0 retained. Two P1 findings are in `group_data.jsonl`. Confidence 10 means the code path is determinable statically, not that a real browsing incident was reproduced.
- Existing three-market quality-gate fixes and failed-refresh-not-returning-old-success behavior were not reported again.

## Current Structure

1. Formal market capture: `domain/live.py` -> `collectors/okooo.py` -> `okooo_live_snapshot.refresh_snapshot` -> subprocess `okooo_save_snapshot.py`.
2. Browser resolution lives in `runtime/browser.py`; raw CDP target handling, browser startup/cleanup, schedule matching, market navigation, parsing, retries, and output writing still live together in the 5,028-line `okooo_save_snapshot.py`.
3. Daily schedule capture reuses those private CDP/matching utilities. `collectors/okooo_schedule.fetch_day` adapts the script with `runpy` and process-global argv/stdout replacement; `bulk_fetch_and_update.py` consumes it. World Cup schedule collection instead uses subprocesses and a typed report.
4. SFC fixture collection has its own page parser and cache. `domain/fourteen_issue_prediction.load_issue_matches` consumes it directly. This fixture identity is separate from per-match strict capture verification.
5. Snapshot reading is split between `collectors/odds_snapshots.py` (batch JSON/CSV/history) and `okooo_live_snapshot.py` (single-match runtime snapshots, identity matching, normalization).
6. `data_collector.py` mixes daily-schedule collection, cache management, browser-use agents, mock opt-in, cross-source merge, and odds attachment. `collectors/sporttery.py` only reexports this module; it is not an independently owned provider adapter.
7. Sofascore context: `collectors/sofascore.py` -> `sofascore_team_context.py` -> `domain/source_capture.py`. Context source evidence is explicitly not feature-qualified. `domain/features.py` prevents live enrichment when historical `as_of_date` is set; no historical-context leak was retained.
8. Understat team xG uses raw response capture, current SoT fixture crosschecks, lineage and evidence registration. The separate player synchronization and Sofascore roster supplement are mutable maintenance scripts with different provenance/write conventions.
9. Legacy Okooo Playwright helpers, standalone match search and browser-use backfill coexist with the formal CDP path; they are not equivalent implementations of one uniform capture contract.

## Retained Defects

1. P1, identity verification bypass: `okooo_save_snapshot.py:3885-3894`. Unmapped leagues can return an online candidate without checking strict mode, actual date/time or ordered teams, then `main` labels it `independent_schedule` and verified. Direct callers and exact trigger are recorded in JSONL. Do not describe this as proven publication-gate bypass.
2. P1, shared CDP process lifetime: `okooo_save_snapshot.py:1754-1763`. A normal exit kills a browser that another capture process may currently be borrowing. Target isolation does not isolate process ownership. Direct callers and interleaving are recorded in JSONL.

## Structural Debt, Not Additional Bug Findings

- **Make dedicated Chrome a policy, not a preference.** `runtime/browser.py:65-81` prefers Chrome for Testing/Chromium but explicitly falls back to daily system Chrome; an environment override is unrestricted. Existing-CDP reuse checks response shape, not executable/profile ownership. Decide whether formal capture requires a dedicated build and identifiable service instance, and make legacy/debug exceptions explicit. No installed-browser state or running process was inspected.
- **Move browser ownership into a shared runtime boundary.** Isolate resolution, startup metadata, resolved port, instance ownership, target leases, and shutdown from market parsing. This is the structural follow-through to the retained lifecycle defect, not a third finding.
- **Centralize identity qualification.** Current code has token/alias matching, request-field comparison, cache validation, raw online lookup, and fixture evidence in different modules. Define a result containing requested identity, observed identity, candidate ID, actual source, timezone, status, verification proof, and rejection reason. Adjacent dates may generate candidates but should require explicit time/fixture migration proof before qualification. Existing strict-cache tests at `test_okooo_save_snapshot.py:1140-1208` deliberately allow neighboring dates; they do not establish that every neighboring candidate is the same fixture. No separate neighboring-date bug is counted here.
- **Unify capture failure records.** Existing pieces are real: per-market `_attempts`, TTL verification breaker, returned failed snapshots, `realtime.okooo.errors`, World Cup warnings, `schedule_capture_failure`, and captured JSON HTTP/parse failures. They do not yet form one batch-wide failure schema spanning initialization, identity lookup, navigation, parsing and recheck. Treat this as audit-contract completion, not an assertion that failures are never recorded.
- **Preserve every attempt and investigation outcome.** Standardize league/ordered teams, original and candidate IDs, original/latest kickoff with timezone, match status, missing markets, source page/API, original error, raw evidence reference, four checks (identity/status/time/layout), confirmed versus pending cause, action, retry count and recheck result. Separate access/verification blocks from no-match/no-data. Never include cookie/header secrets in the record.
- **Separate retry classes.** Navigation/render waits, network retries and verification handling currently span helper methods, `_run_with_retries`, reentry wrappers and legacy scripts. Give formal capture one explicit stop/hold result for access verification and one finite policy for recoverable rendering/network issues; keep debug recovery visibly separate. This note does not claim a verified site behavior or count another defect.
- **Consolidate provider adapters and maintenance boundaries.** Keep legacy backfill/roster scripts clearly scoped as maintenance tools; move reusable fetch/parse logic under `collectors` only with an explicit identity/provenance contract. Avoid promoting their output to qualified live evidence merely because it has numeric data.
- **Unify alias and path contracts.** Team normalization and league-name maps exist in several modules. Reuse the current parser/path helpers at adapter boundaries. Replace implicit dict-shape assumptions with a small validated capture result, not a broad new framework.
- **Keep provenance distinctions.** Understat xG already binds raw source and SoT/lineage with qualification limits; Sofascore context marks incomplete qualification. Preserve those limits while aligning roster/player maintenance output with the same source/observation vocabulary.

## Seven-Dimension Disposition

| Dimension | Disposition |
| --- | --- |
| Logic | Checked date/time matching, snapshot selection, returned paths and error branches; avoid duplicating repaired quality gates. |
| Business Semantics | Retained strict identity bypass; separated observed evidence from qualified fixture/feature status. |
| Security | Read authentication handling source only, not credential values; no additional evidence-backed security finding retained. |
| Concurrency | Retained shared CDP cleanup race; target/session identifiers do not protect Chrome process lifetime. |
| Robustness | Examined startup, timeout, parser, failed-snapshot and caller fallback behavior; audit schema gaps are structural notes. |
| Performance | No measurable/current high-confidence performance defect retained; browser consolidation is an ownership proposal, not a benchmark claim. |
| Quality | Long scripts, duplicate adapters, mixed entrypoints and dict contracts listed only as structural debt. |

## Coverage Inventory

- `europe_leagues/sofascore_team_context.py`
- `europe_leagues/okooo_reliability_test.py`
- `europe_leagues/supplement_rosters_and_numbers_from_sofascore.py`
- `europe_leagues/backfill_odds_snapshots_okooo.py`
- `europe_leagues/bulk_fetch_and_update.py`
- `europe_leagues/fetch_understat_team_xg.py`
- `europe_leagues/okooo_match_search.py`
- `europe_leagues/data_collector.py`
- `europe_leagues/okooo_fetch_sfc_issue.py`
- `europe_leagues/okooo_mobile_access.py`
- `europe_leagues/okooo_playwright_helper.py`
- `europe_leagues/collectors/okooo.py`
- `europe_leagues/collectors/aliasing.py`
- `europe_leagues/collectors/__init__.py`
- `europe_leagues/collectors/okooo_schedule.py`
- `europe_leagues/collectors/odds_snapshots.py`
- `europe_leagues/collectors/sporttery.py`
- `europe_leagues/collectors/sofascore.py`
- `europe_leagues/okooo_match_finder.py`
- `europe_leagues/sync_other_leagues_players_from_understat.py`
- `europe_leagues/domain/world_cup_schedule_fetch.py`
- `europe_leagues/runtime/okooo_access.py`
- `europe_leagues/okooo_live_snapshot.py`
- `europe_leagues/okooo_helper_v2.py`
- `europe_leagues/okooo_save_snapshot.py`
- `europe_leagues/okooo_fetch_daily_schedule.py`
- Bridge: `europe_leagues/domain/live.py`
- Bridge: `europe_leagues/runtime/browser.py`

## Verification Limits

Static source review only. Existing relevant test sources were inspected, not executed. No claim of complete repository review outside Group 1 and requested bridges, no assertion about live site layout or data, and no claim that every possible issue is listed under the two-finding cap. Suggested lifecycle/identity regression cases remain to be implemented and run in a separately authorized change.
