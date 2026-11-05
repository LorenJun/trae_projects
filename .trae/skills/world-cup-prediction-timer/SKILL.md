---
name: world-cup-prediction-timer
description: Reports the current World Cup scheduling capability and routes manual refreshes through the formal prediction chain. Use when asked to refresh or schedule World Cup predictions. Do not claim timer automation is available.
---

# World Cup Prediction Scheduling

## Current status

`europe_leagues/scripts/world_cup_prediction_timer.py` is not present. The former
`daemon`, `run-once`, `refresh`, `refresh-date`, `install-launchd`, and
`uninstall-launchd` commands are unavailable. Do not execute or advertise them.

The repository still contains:

- schedule collection: `europe_leagues/okooo_fetch_daily_schedule.py`
- safe schedule writeback: `europe_leagues/domain/world_cup_schedule_writeback.py`
- formal prediction: `europe_leagues/prediction_system.py predict-match`
- daily page rendering: `europe_leagues/scripts/build_world_cup_daily_html.py`
- result closure: `pending-results`, `auto-sync-results`, `save-result`

## Manual workflow

1. Read `world_cup/teams_2026.md` as the World Cup SoT.
2. Collect the target date and verify the real MatchID:

```bash
cd /Users/bytedance/trae_projects/europe_leagues
python3 okooo_fetch_daily_schedule.py --league 世界杯 --date YYYY-MM-DD --driver local-chrome
```

3. Run every match through the formal CLI with the real numeric MatchID:

```bash
python3 prediction_system.py predict-match \
  --league world_cup \
  --home-team 主队 \
  --away-team 客队 \
  --date YYYY-MM-DD \
  --time HH:MM \
  --match-id 1234567 \
  --json
```

4. Require the full real-market gate: closing 1X2, Asian handicap, and totals.
   A blocked result is audit-only and must not be persisted or published.
5. Render the date page only from formal prediction results.
6. Close results through `auto-sync-results` or `save-result`.

## Constraints

- World Cup prediction uses 90-minute outcomes.
- Knockout context must be injected by the formal `predict-match` chain.
- Never restore placeholder `W##` / `L##` bracket propagation.
- Never claim recurring monitoring, launchd installation, health alerts, or
  automatic schedule self-healing until an implementation and tests exist again.
- If recurring automation is requested, report that the timer is currently
  unavailable and treat reimplementation as a coding task.
