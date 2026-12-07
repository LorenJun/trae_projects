"""模块说明：负责预测前的实时快照刷新、输入准备与临场上下文补齐。"""

from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from collectors.okooo import build_okooo_driver_chain
from collectors.okooo import describe_unavailable_okooo_drivers
from collectors.okooo import extract_current_odds as extract_okooo_current_odds
from collectors.okooo import find_snapshot_for_match
from collectors.okooo import refresh_snapshot as refresh_okooo_snapshot
from collectors.okooo import snapshot_matches_request
from runtime.debug_events import emit_local_debug_event
from domain.features import auto_enrich_team_context_if_enabled
from domain.market_quality import assess_full_real_market, market_access_requires_verification
from domain.odds import auto_fetch_okooo_totals_if_needed
from runtime.okooo_access import OkoooAccessBlocked, assert_okooo_access_allowed
from storage.market_repair_budget import MarketRepairLimit
from storage.sot_persistence import SotPersistenceFacade


class LiveRefreshService:
    def verified_sfc_teams(self, payload, *, home_team, away_team, match_id,
                           match_date, match_time, league_code, league_name):
        """独立赛程原文绑定简称；不以 SFC 标签或 passed 布尔值授予身份。"""
        from collectors.aliasing import load_team_alias_map, normalize_team_name
        from domain.prediction_evidence import parse_time
        if not isinstance(payload, dict):
            return None
        proof = payload.get("identity_proof")
        if (payload.get("identity_verified") is not True
                or payload.get("identity_source") != "independent_schedule"
                or not isinstance(proof, dict)
                or not match_id
                or str(payload.get("match_id") or "") != str(match_id)
                or str(proof.get("match_id") or "") != str(match_id)
                or payload.get("match_date") != match_date
                or proof.get("league") != league_name
                or proof.get("status") != "scheduled"
                or not str(proof.get("source_url") or "").startswith("https://m.okooo.com/")
                or not proof.get("raw_text")
                or not match_time):
            return None
        kickoff = parse_time(proof.get("kickoff_at"))
        requested = parse_time(f"{match_date}T{match_time}:00+08:00")
        if kickoff is None or requested is None or kickoff != requested:
            return None
        aliases = load_team_alias_map(self.base_dir)
        names = []
        for side, requested_name in (("home_team", home_team), ("away_team", away_team)):
            source_name = str(proof.get(side) or "").strip()
            if (not source_name or normalize_team_name(league_code, source_name, aliases)
                    != normalize_team_name(league_code, requested_name, aliases)):
                return None
            names.append(source_name)
        if names[0] == names[1]:
            return None
        return tuple(names)

    def __init__(self, base_dir: str, league_config: Dict[str, Dict[str, Any]], team_ewma_learning: Any):
        self.base_dir = base_dir
        self.league_config = league_config
        self.team_ewma_learning = team_ewma_learning
        self.report_refresh_receipt = None

    @staticmethod
    def to_float(value: Any) -> Optional[float]:
        try:
            if value is None:
                return None
            s = str(value).strip()
            if not s:
                return None
            return float(s)
        except Exception:
            return None

    @staticmethod
    def build_realtime(match_id: str, okooo_driver: str, okooo_headed: bool) -> Dict[str, Any]:
        return {
            'okooo': {
                'attempted': False,
                'refreshed': False,
                'refresh_status': 'not_attempted',
                'snapshot_path': '',
                'match_id': str(match_id or ''),
                'driver': okooo_driver,
                'headed': bool(okooo_headed),
                'errors': [],
                'warnings': [],
            },
            'context_applied': {},
        }

    @staticmethod
    def _has_real_totals_line(current_odds: Optional[Dict[str, Any]]) -> bool:
        if not isinstance(current_odds, dict):
            return False
        totals = current_odds.get('大小球')
        if not isinstance(totals, dict):
            return False
        final = totals.get('final') if isinstance(totals.get('final'), dict) else {}
        initial = totals.get('initial') if isinstance(totals.get('initial'), dict) else {}
        return bool(final.get('line') not in (None, '') or initial.get('line') not in (None, ''))

    def hydrate_existing_snapshot_odds(
        self,
        *,
        league_code: str,
        current_odds: Optional[Dict[str, Any]],
        realtime: Dict[str, Any],
        match_id: str,
        home_team: str,
        away_team: str,
        match_date: str,
    ) -> Optional[Dict[str, Any]]:
        if self._has_real_totals_line(current_odds):
            return current_odds
        mid = str(match_id or realtime.get('okooo', {}).get('match_id') or '').strip()
        try:
            found = find_snapshot_for_match(
                self.base_dir,
                league_code,
                match_id=mid,
                home_team=home_team,
                away_team=away_team,
                match_date=match_date,
            )
            if not found:
                # #region debug-point A:snapshot-hydrate-miss
                emit_local_debug_event({"sessionId":"snapshot-routing-chain","runId":"pre-fix","hypothesisId":"A","location":"domain/live.py:82","msg":"[DEBUG] hydrate existing snapshot missed","data":{"league_code":league_code,"match_id":mid,"current_odds_has_totals":self._has_real_totals_line(current_odds),"realtime_match_id":str((realtime or {}).get("okooo", {}).get("match_id") or "")}})
                # #endregion
                realtime['context_applied']['existing_snapshot_odds'] = {
                    'attempted': bool(mid or home_team or away_team),
                    'ok': False,
                    'reason': 'snapshot_not_found' if (mid or home_team or away_team) else 'missing_match_context',
                    'match_id': mid,
                }
                return current_odds
            path, payload = found
            merged = dict(current_odds or {})
            merged.update(extract_okooo_current_odds(payload))
            merged['snapshot_path'] = str(path or '')
            # #region debug-point B:snapshot-hydrate-hit
            emit_local_debug_event({"sessionId":"snapshot-routing-chain","runId":"pre-fix","hypothesisId":"B","location":"domain/live.py:91","msg":"[DEBUG] hydrate existing snapshot hit","data":{"league_code":league_code,"match_id":mid,"snapshot_path":path,"payload_match_id":str(payload.get("match_id") or ""),"payload_home_team":str(payload.get("home_team") or payload.get("team1") or ""),"payload_away_team":str(payload.get("away_team") or payload.get("team2") or ""),"totals_found":bool(isinstance(payload.get("大小球"), dict) and payload.get("大小球", {}).get("found")),"totals_final_line":((payload.get("大小球") or {}).get("final") or {}).get("line"),"merged_totals_final_line":((merged.get("大小球") or {}).get("final") or {}).get("line"),"merged_keys":sorted(list(merged.keys()))[:12]}})
            # #endregion
            realtime['context_applied']['existing_snapshot_odds'] = {
                'attempted': True,
                'ok': True,
                'snapshot_path': path,
                'match_id': str(payload.get('match_id') or mid),
            }
            if isinstance(realtime.get('okooo'), dict):
                realtime['okooo']['snapshot_path'] = str(path or '')
                realtime['okooo']['match_id'] = str(payload.get('match_id') or mid)
            return merged
        except Exception as exc:
            realtime['context_applied']['existing_snapshot_odds'] = {
                'attempted': True,
                'ok': False,
                'reason': 'snapshot_load_error',
                'error': str(exc),
            }
            return current_odds

    def fill_ewma_form(
        self,
        *,
        league_code: str,
        home_team: str,
        away_team: str,
        match_date: str,
        analysis_context: Dict[str, Any],
        realtime: Dict[str, Any],
    ) -> None:
        try:
            if 'ewma_form' not in analysis_context:
                home_ewma = self.team_ewma_learning.get_team_ewma_features(
                    league_code=league_code,
                    team_name=home_team,
                    match_date=match_date,
                )
                away_ewma = self.team_ewma_learning.get_team_ewma_features(
                    league_code=league_code,
                    team_name=away_team,
                    match_date=match_date,
                )
                if 'home_form' not in analysis_context and isinstance(home_ewma, dict) and home_ewma.get('available'):
                    analysis_context['home_form'] = int(home_ewma.get('form_scale', 3))
                if 'away_form' not in analysis_context and isinstance(away_ewma, dict) and away_ewma.get('available'):
                    analysis_context['away_form'] = int(away_ewma.get('form_scale', 3))
                realtime['context_applied']['ewma_form'] = {'home': home_ewma, 'away': away_ewma}
                analysis_context['ewma_form'] = {'home': home_ewma, 'away': away_ewma}
        except Exception as exc:
            realtime['context_applied']['ewma_form'] = {'attempted': True, 'error': str(exc)}

    @staticmethod
    def _inject_recent_signals(
        analysis_context: Dict[str, Any],
        side: str,
        ewma_feature: Any,
    ) -> None:
        """把 EWMA 连续近期信号写入 analysis_context(供 λ 动态重估)。

        side ∈ {'home','away'}；ewma_feature 为 get_team_ewma_features 返回。
        仅在 available 且对应值非空时写入，避免污染缺历史的比赛。

        正式链路直接读取带排他截止日、样本数与逐场日期的 ewma_form，
        不接受这里生成的无日期扁平字段作为近期 λ 证据。
        """
        if not isinstance(ewma_feature, dict) or not ewma_feature.get('available'):
            return
        ewma = ewma_feature.get('ewma') if isinstance(ewma_feature.get('ewma'), dict) else {}
        gf5 = ewma.get('gf_5')
        ga5 = ewma.get('ga_5')
        pts5 = ewma.get('points_5')
        sample = ewma_feature.get('sample_size')
        if gf5 is not None:
            analysis_context[f'{side}_gf5'] = float(gf5)
        if ga5 is not None:
            analysis_context[f'{side}_ga5'] = float(ga5)
        if pts5 is not None:
            analysis_context[f'{side}_points5'] = float(pts5)
        if sample is not None:
            analysis_context[f'{side}_recent_sample'] = int(sample)

    def refresh_live_snapshot(
        self,
        *,
        league_code: str,
        home_team: str,
        away_team: str,
        match_date: str,
        current_odds: Optional[Dict[str, Any]],
        realtime: Dict[str, Any],
        force_refresh_odds: bool,
        okooo_driver: str,
        okooo_headed: bool,
        match_time: str,
        match_id: str,
        league_name_override: str = '',
        sfc_identity: bool = False,
        repair_budget=None,
    ) -> Optional[Dict[str, Any]]:
        if (
            not force_refresh_odds
            or os.environ.get('OKOOO_REFRESH_LIVE', '1') == '0'
            or not home_team
            or not away_team
        ):
            return current_odds

        realtime['okooo']['attempted'] = True
        realtime['okooo']['refresh_status'] = 'fetch_failed'
        mid = str(match_id or '')
        realtime['okooo']['warnings'].extend(
            describe_unavailable_okooo_drivers(okooo_driver)
        )
        drivers = build_okooo_driver_chain(okooo_driver)
        if not drivers:
            realtime['okooo']['errors'].append(
                {
                    'driver': okooo_driver,
                    'error': '没有可用的抓取 driver；已跳过实时刷新，请先检查 browser-use / local-chrome 环境',
                }
            )
            return current_odds

        for driver in drivers:
            try:
                assert_okooo_access_allowed(self.base_dir)
                if repair_budget:
                    repair_budget.claim("refresh")
                refreshed = refresh_okooo_snapshot(
                    self.base_dir,
                    league_code,
                    home_team,
                    away_team,
                    match_date,
                    driver=driver,
                    match_id=mid,
                    headed=bool(okooo_headed),
                    match_time=match_time or '',
                    strict_identity=True,
                    league_name_override=league_name_override or '',
                )
                if not refreshed:
                    continue
                path, payload = refreshed
                if sfc_identity and not self.verified_sfc_teams(
                    payload, home_team=home_team, away_team=away_team, match_id=mid,
                    match_date=match_date, match_time=match_time, league_code=league_code,
                    league_name=league_name_override,
                ):
                    realtime['okooo']['errors'].append({
                        'driver': driver, 'error': 'sfc_schedule_identity_mismatch',
                        'requested_match_id': mid, 'identity_proof': payload.get('identity_proof')})
                    if repair_budget:
                        repair_budget.stop("pilot_market_identity_conflict")
                        break
                    continue
                if not snapshot_matches_request(
                    payload,
                    home_team=home_team,
                    away_team=away_team,
                    match_date=match_date,
                ):
                    realtime['okooo']['errors'].append(
                        {
                            'driver': driver,
                            'error': 'snapshot_payload_mismatch',
                            'requested_match_id': mid,
                            'payload_match_id': str(payload.get('match_id') or ''),
                            'payload_home_team': str(payload.get('home_team') or payload.get('team1') or ''),
                            'payload_away_team': str(payload.get('away_team') or payload.get('team2') or ''),
                        }
                    )
                    if repair_budget:
                        repair_budget.stop("pilot_market_identity_conflict")
                        break
                    continue
                existing_match_id = str((current_odds or {}).get('match_id') or realtime['okooo'].get('match_id') or '').strip()
                payload_match_id = str(payload.get('match_id') or '').strip()
                if (
                    existing_match_id
                    and payload_match_id
                    and payload_match_id != existing_match_id
                    and self._has_real_totals_line(current_odds)
                ):
                    realtime['okooo']['errors'].append(
                        {
                            'driver': driver,
                            'error': 'snapshot_match_id_conflict',
                            'existing_match_id': existing_match_id,
                            'payload_match_id': payload_match_id,
                            'snapshot_path': path or '',
                        }
                    )
                    if repair_budget:
                        repair_budget.stop("pilot_market_identity_conflict")
                        break
                    continue
                realtime['okooo']['snapshot_path'] = path or ''
                realtime['okooo']['match_id'] = str(payload.get('match_id') or mid or '')
                realtime['okooo']['driver'] = driver
                quality = assess_full_real_market(payload)
                blocked = [
                    key for key in ('欧赔', '亚值', '大小球')
                    if market_access_requires_verification(payload.get(key))
                ]
                state = realtime['okooo']
                state['captured_at'] = payload.get('captured_at')
                state['missing_markets'] = quality['missing_markets']
                state['verification_required'] = bool(blocked)
                state['refreshed'] = not blocked and any(
                    quality['checks'].get(key)
                    for key in ('euro_final', 'asian_final', 'totals_final')
                )
                state['refresh_status'] = (
                    'verification_required' if blocked else
                    'complete' if quality['passed'] else
                    'partial' if state['refreshed'] else 'fetch_failed'
                )
                state['retryable'] = not blocked and not quality['passed']
                if not quality['passed'] or blocked:
                    state['errors'].append({
                        'driver': driver,
                        'error': 'verification_required' if blocked else 'incomplete_market_snapshot',
                        'missing_markets': quality['missing_markets'],
                        'market_errors': {
                            key: payload[key].get('error') or payload[key].get('status')
                            for key in blocked
                        },
                        'retry_after': max(
                            (float(payload[key].get('breaker_expires_at') or 0) for key in blocked),
                            default=0,
                        ),
                    })
                # #region debug-point C:live-refresh-hit
                emit_local_debug_event({"sessionId":"snapshot-routing-chain","runId":"pre-fix","hypothesisId":"C","location":"domain/live.py:196","msg":"[DEBUG] live refresh snapshot hit","data":{"league_code":league_code,"home_team":home_team,"away_team":away_team,"requested_match_id":mid,"driver":driver,"snapshot_path":path,"payload_match_id":str(payload.get("match_id") or ""),"payload_home_team":str(payload.get("home_team") or payload.get("team1") or ""),"payload_away_team":str(payload.get("away_team") or payload.get("team2") or ""),"totals_found":bool(isinstance(payload.get("大小球"), dict) and payload.get("大小球", {}).get("found")),"totals_final_line":((payload.get("大小球") or {}).get("final") or {}).get("line")}})
                # #endregion
                merged = extract_okooo_current_odds(payload)
                merged['snapshot_path'] = str(path or '')
                return merged
            except (OkoooAccessBlocked, MarketRepairLimit) as exc:
                reason = "okooo_site_access_blocked" if isinstance(exc, OkoooAccessBlocked) else str(exc)
                realtime["okooo"].update(refreshed=False, retryable=False, refresh_status=reason,
                                         local_collection_stop=reason)
                error = {"driver": driver, "error": reason}
                if isinstance(exc, OkoooAccessBlocked):
                    error["access_block"] = exc.state
                realtime["okooo"]["errors"].append(error)
                break
            except subprocess.TimeoutExpired as exc:
                # Keep transport timeouts separate from local deadline/identity
                # stops. Command text includes --strict-identity and must never
                # decide classification through a substring match.
                realtime["okooo"].update(refreshed=False, retryable=True,
                                         refresh_status="capture_timeout")
                realtime["okooo"]["errors"].append({
                    "driver": driver, "error": "capture_timeout",
                    "error_type": type(exc).__name__, "timeout": exc.timeout,
                    "owned_cleanup": getattr(exc, "owned_cleanup", {})})
                break
            except Exception as exc:
                realtime['okooo']['errors'].append({'driver': driver, 'error': str(exc)})
                if repair_budget and any(k in str(exc) for k in (
                        "budget", "deadline", "kickoff", "identity", "verification",
                        "access_blocked", "repair_in_progress")):
                    if str(exc) != "pilot_market_repair_in_progress":
                        repair_budget.stop(str(exc))
                    realtime["okooo"].update(refreshed=False, retryable=False,
                                             refresh_status=str(exc))
                    break
        return current_odds

    def ensure_totals_if_needed(
        self,
        *,
        league_code: str,
        match_date: str,
        home_team: str,
        away_team: str,
        current_odds: Optional[Dict[str, Any]],
        analysis_context: Dict[str, Any],
        realtime: Dict[str, Any],
        force_refresh_odds: bool,
        okooo_driver: str,
        okooo_headed: bool,
        match_time: str,
        diag_key: str,
        league_name_override: str = '',
    ) -> Optional[Dict[str, Any]]:
        if not force_refresh_odds:
            realtime['context_applied'][diag_key] = {
                'attempted': False,
                'ok': False,
                'skipped': 'force_refresh_odds=False',
            }
            return current_odds
        try:
            current_odds, diag = auto_fetch_okooo_totals_if_needed(
                base_dir=self.base_dir,
                league_code=league_code,
                league_name=(self.league_config.get(league_code, {}) or {}).get('name') or '',
                match_date=match_date,
                home_team=home_team,
                away_team=away_team,
                current_odds=current_odds,
                analysis_context=analysis_context,
                to_float=self.to_float,
                okooo_driver=okooo_driver,
                okooo_headed=bool(okooo_headed),
                match_time=match_time or '',
                match_id=realtime['okooo']['match_id'],
                league_name_override=league_name_override or '',
            )
            # #region debug-point D:totals-fetch-result
            emit_local_debug_event({"sessionId":"snapshot-routing-chain","runId":"pre-fix","hypothesisId":"D","location":"domain/live.py:230","msg":"[DEBUG] totals fetch result","data":{"league_code":league_code,"home_team":home_team,"away_team":away_team,"match_date":match_date,"match_id":str((realtime or {}).get("okooo", {}).get("match_id") or ""),"diag":diag,"current_odds_totals_final_line":((current_odds or {}).get("大小球") or {}).get("final", {}).get("line"),"current_odds_match_id":str((current_odds or {}).get("match_id") or "") if isinstance(current_odds, dict) else ""}})
            # #endregion
            realtime['context_applied'][diag_key] = diag
            return current_odds
        except Exception as exc:
            realtime['context_applied'][diag_key] = {'attempted': True, 'ok': False, 'error': str(exc)}
            return current_odds

    def prepare_prediction_inputs(
        self,
        *,
        home_team: str,
        away_team: str,
        league_code: str,
        match_date: Optional[str],
        current_odds: Optional[Dict[str, Any]],
        match_id: str,
        force_refresh_odds: bool,
        okooo_driver: str,
        okooo_headed: bool,
        match_time: str,
        analysis_context: Optional[Dict[str, Any]],
    ) -> Dict[str, Any]:
        effective_match_date = match_date or datetime.now().strftime('%Y-%m-%d')
        effective_analysis_context = dict(analysis_context or {})
        if effective_match_date <= datetime.now().strftime('%Y-%m-%d'):
            effective_analysis_context['as_of_date'] = effective_match_date
        league_name_override = str(effective_analysis_context.get('okooo_league_name_override') or '').strip()
        realtime = self.build_realtime(match_id, okooo_driver, okooo_headed)
        report_receipt = effective_analysis_context.get("report_refresh_receipt")
        if report_receipt and not force_refresh_odds:
            from storage.revisions import digest
            request = [league_code, effective_match_date, home_team, away_team,
                       str(match_id or ""), match_time]
            valid = (
                isinstance(report_receipt, dict)
                and report_receipt == self.report_refresh_receipt
                and report_receipt.get("request") == request
                and report_receipt.get("odds_hash") == digest(current_odds)
                and assess_full_real_market(current_odds)["passed"]
            )
            if valid:
                realtime["okooo"].update(
                    attempted=True, refreshed=True, refresh_status="complete",
                    captured_at=report_receipt["captured_at"],
                    snapshot_path=report_receipt["snapshot_path"],
                    match_id=report_receipt["match_id"],
                    evidence_record=report_receipt.get("evidence_record"),
                )
            else:
                effective_analysis_context["report_refresh_failed"] = True
        if effective_analysis_context.get('report_refresh_failed'):
            realtime['okooo'].update(attempted=True, refreshed=False, refresh_status='fetch_failed')
            realtime['okooo']['errors'].append('report_live_refresh_failed')
            realtime['sot_capture'] = SotPersistenceFacade(self.base_dir).record_capture(
                payload={},
                match_id=str(match_id or ''),
                external_match_id=str(match_id or ''),
                league_code=league_code,
                match_date=effective_match_date,
                match_time=match_time,
                home_team=home_team,
                away_team=away_team,
                realtime=realtime,
                capture_status='report_refresh_failed',
            )
            return {'match_date': effective_match_date, 'analysis_context': effective_analysis_context,
                    'current_odds': {}, 'realtime': realtime, 'cache_params': {}}

        self.fill_ewma_form(
            league_code=league_code,
            home_team=home_team,
            away_team=away_team,
            match_date=effective_match_date,
            analysis_context=effective_analysis_context,
            realtime=realtime,
        )
        current_odds = self.hydrate_existing_snapshot_odds(
            league_code=league_code,
            current_odds=current_odds,
            realtime=realtime,
            match_id=match_id,
            home_team=home_team,
            away_team=away_team,
            match_date=effective_match_date,
        )
        repair_budget = None
        resumed_capture = None
        repair_error = ""
        use_repair_loop = bool(force_refresh_odds and os.environ.get("OKOOO_REFRESH_LIVE", "1") != "0")
        if use_repair_loop:
            from storage.market_repair_budget import MarketRepairBudget
            try:
                repair_budget = MarketRepairBudget(self.base_dir, {
                    "league": league_code, "home_team": home_team, "away_team": away_team,
                    "match_date": effective_match_date, "match_time": match_time,
                    "match_id": str(match_id or ""),
                    "kickoff": f"{effective_match_date}T{match_time}:00+08:00",
                }, run_id=effective_analysis_context.get("market_repair_budget_id")
                    or os.environ.get("PREDICT_MARKET_BUDGET_ID"))
                resumed_capture = repair_budget.completed_capture()
                if resumed_capture is None:
                    repair_budget.check()
                effective_analysis_context["market_repair_budget_id"] = repair_budget.run_id
            except (ValueError, OSError, RuntimeError) as exc:
                repair_error = str(exc)
                if repair_budget:
                    repair_budget.stop(repair_error)
        if resumed_capture is not None:
            current_odds, acquired_realtime = resumed_capture
            realtime.update(acquired_realtime)
            realtime["okooo"]["resumed_completed_capture"] = True
            from runtime.prediction_progress import stage
            stage("market_capture_resumed", budget_id=repair_budget.run_id)
        elif repair_error:
            realtime["okooo"].update(attempted=True, refreshed=False, retryable=False,
                                     refresh_status=repair_error)
            realtime["okooo"]["errors"].append({"error": repair_error})
        else:
            current_odds = self.refresh_live_snapshot(
                league_code=league_code,
                home_team=home_team,
                away_team=away_team,
                match_date=effective_match_date,
                current_odds=current_odds,
                realtime=realtime,
                force_refresh_odds=force_refresh_odds,
                okooo_driver=okooo_driver,
                okooo_headed=okooo_headed,
                match_time=match_time,
                match_id=str(realtime.get('okooo', {}).get('match_id') or match_id or ''),
                league_name_override=league_name_override,
                sfc_identity=bool(effective_analysis_context.get('sfc_issue')),
                repair_budget=repair_budget,
            )
        if resumed_capture is not None:
            effective_analysis_context["prematch_pilot_market"] = realtime.get("prematch_pilot")
        elif use_repair_loop or effective_analysis_context.get("prematch_pilot") is True:
            from domain.prematch_pilot import run_market_pilot
            try:
                local_stop = repair_error or realtime["okooo"].get("local_collection_stop")
                if local_stop:
                    state = repair_budget.state() if repair_budget else {}
                    pilot = {"status": local_stop, "attempts": state.get("attempts", {}),
                             "error": local_stop,
                             "budget_id": repair_budget.run_id if repair_budget else ""}
                else:
                    current_odds, pilot = run_market_pilot(
                        self.base_dir, current_odds, realtime,
                        kickoff=f"{effective_match_date}T{match_time}:00+08:00",
                        budget=repair_budget)
            except (ImportError, ValueError, OSError, RuntimeError) as exc:
                pilot = {"status": "pilot_failed", "error": str(exc),
                         "production_qualified": False}
            realtime["prematch_pilot"] = pilot
            effective_analysis_context["prematch_pilot_market"] = pilot
            if pilot["status"] != "complete":
                # Continue through the original bottom quality gate, including refresh.
                realtime["okooo"].update(refreshed=False, refresh_status=pilot["status"])
                realtime["okooo"]["retryable"] = pilot["status"] == "pilot_initial_refresh_failed"
                realtime["okooo"]["errors"].append({"error": pilot.get("error", pilot["status"])})
            else:
                realtime["okooo"].update(refresh_status="complete", missing_markets=[], retryable=False)
        else:
            current_odds = self.ensure_totals_if_needed(
                league_code=league_code,
                match_date=effective_match_date,
                home_team=home_team,
                away_team=away_team,
                current_odds=current_odds,
                analysis_context=effective_analysis_context,
                realtime=realtime,
                force_refresh_odds=force_refresh_odds,
                okooo_driver=okooo_driver,
                okooo_headed=okooo_headed,
                match_time=match_time,
                diag_key='okooo_totals_fetch',
                league_name_override=league_name_override,
            )
        resolved_external_match_id = str(
            realtime.get('okooo', {}).get('match_id') or match_id or ''
        )
        capture_status = str(
            realtime.get('okooo', {}).get('refresh_status') or 'prepared'
        )
        if repair_budget and resumed_capture is None:
            repair_budget.save_completed_capture(current_odds, realtime)
        realtime['sot_capture'] = SotPersistenceFacade(self.base_dir).record_capture(
            payload=current_odds if isinstance(current_odds, dict) else {},
            match_id=str(match_id or resolved_external_match_id),
            external_match_id=resolved_external_match_id,
            league_code=league_code,
            match_date=effective_match_date,
            match_time=match_time,
            home_team=home_team,
            away_team=away_team,
            realtime=realtime,
            capture_status=capture_status,
        )
        auto_enrich_team_context_if_enabled(
            base_dir=self.base_dir,
            league_code=league_code,
            home_team=home_team,
            away_team=away_team,
            analysis_context=effective_analysis_context,
            realtime_context_applied=realtime['context_applied'],
        )
        cache_params = {
            'schema_v': 6,
            'home': home_team,
            'away': away_team,
            'league': league_code,
            'date': effective_match_date,
            'current_odds': current_odds,
            'match_id': realtime['okooo']['match_id'],
            'force_refresh_odds': force_refresh_odds,
            'okooo_driver': okooo_driver,
            'okooo_headed': bool(okooo_headed),
            'analysis_context': effective_analysis_context,
        }
        return {
            'match_date': effective_match_date,
            'analysis_context': effective_analysis_context,
            'current_odds': current_odds,
            'realtime': realtime,
            'cache_params': cache_params,
        }

    @staticmethod
    def _has_market_content(current_odds: Optional[Dict[str, Any]]) -> bool:
        if not isinstance(current_odds, dict):
            return False
        for key in ('胜平负赔率', '欧赔', '亚值', '大小球', '凯利', '离散率'):
            block = current_odds.get(key)
            if not isinstance(block, dict):
                continue
            if key == '离散率':
                if block:
                    return True
                continue
            initial = block.get('initial') if isinstance(block.get('initial'), dict) else {}
            final = block.get('final') if isinstance(block.get('final'), dict) else {}
            if initial or final:
                return True
        return False

    def refresh_report_match_odds(
        self,
        *,
        league_code: str,
        match_date: str,
        home_team: str,
        away_team: str,
        current_odds: Optional[Dict[str, Any]],
        prefer_existing: bool = False,
        okooo_driver: str = 'local-chrome',
        okooo_headed: bool = False,
        match_time: str = '',
        match_id: str = '',
    ) -> Optional[Dict[str, Any]]:
        self.report_refresh_receipt = None
        if os.environ.get('OKOOO_REFRESH_LIVE', '1') == '0' or not home_team or not away_team:
            return current_odds
        if prefer_existing and self._has_market_content(current_odds):
            return current_odds
        resolved_match_id = str(match_id or '')
        if not resolved_match_id and isinstance(current_odds, dict):
            resolved_match_id = str(current_odds.get('match_id') or '')
        for driver in build_okooo_driver_chain(okooo_driver):
            try:
                started = datetime.now(timezone.utc)
                refreshed = refresh_okooo_snapshot(
                    self.base_dir,
                    league_code,
                    home_team,
                    away_team,
                    match_date,
                    driver=driver,
                    match_id=resolved_match_id,
                    headed=bool(okooo_headed),
                    match_time=match_time or '',
                    strict_identity=True,
                )
                if not refreshed:
                    continue
                _path, payload = refreshed
                if not snapshot_matches_request(
                    payload,
                    home_team=home_team,
                    away_team=away_team,
                    match_date=match_date,
                ):
                    continue
                odds = extract_okooo_current_odds(payload)
                from domain.prediction_evidence import parse_time
                from storage.revisions import digest
                captured = parse_time(payload.get("captured_at"))
                payload_id = str(payload.get("match_id") or "")
                if (captured and started <= captured <= datetime.now(timezone.utc)
                        and payload_id and (not resolved_match_id or payload_id == resolved_match_id)
                        and assess_full_real_market(payload)["passed"]):
                    # Kept by this service instance: callers cannot certify arbitrary cached odds.
                    self.report_refresh_receipt = {
                        "request": [league_code, match_date, home_team, away_team,
                                    str(match_id or ""), match_time],
                        "odds_hash": digest(odds), "captured_at": payload["captured_at"],
                        "snapshot_path": str(_path or ""), "match_id": payload_id,
                        "evidence_record": payload.get("evidence_record"),
                    }
                return odds
            except Exception:
                continue
        return None
