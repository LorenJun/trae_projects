#!/usr/bin/env python3
"""隔离多进程并发检查。PASS=保护有效；FAIL=缺陷；ERROR=测试未完成。"""
from __future__ import annotations

import argparse
from datetime import datetime
import hashlib
import json
import multiprocessing as mp
from pathlib import Path
import queue
import sqlite3
import sys
import tempfile
from threading import BrokenBarrierError
import time
import traceback
from unittest.mock import patch

sys.dont_write_bytecode = True
PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))

from storage.revisions import RevisionRepository
from storage.sot_persistence import SotPersistenceFacade
from storage.sot_store import SotStore

CTX = mp.get_context("spawn")
WAIT = 60
CASES = (
    "cold_start", "append", "revisions", "result_cas", "exports",
    "legacy_migration", "stale_result", "stale_registry",
    "night_registration", "ledger_snapshot", "long_lock",
)


def require(condition, message):
    if not condition:
        raise AssertionError(message)


def primary(root):
    facade = SotPersistenceFacade(root)
    facade.save_state(mode="dual_write")
    facade.store().set_metadata("machine_sot", "true")
    facade.save_state(mode="sqlite_primary", machine_sot=True)
    return facade


def fixture(i):
    return {
        "match_id": f"fixture-{i}", "league": "premier_league",
        "match_date": "2026-11-12", "match_time": "20:00",
        "home_team": f"测试主队{i}", "away_team": "测试客队",
        "prediction": "主胜", "predicted_winner": "home",
        "as_of_time": "2026-11-12T19:00:00+08:00",
        "market_snapshot": {
            "captured_at": "2026-11-12T18:59:00+08:00",
            "欧赔": {"initial": {"home": 2.2, "draw": 3.25, "away": 3.4},
                     "final": {"home": 2.1, "draw": 3.2, "away": 3.5}},
            "亚值": {"final": {"handicap_value": -0.25,
                              "home_water": 1.91, "away_water": 1.95}},
            "大小球": {"final": {"line": 2.5, "over": 1.92, "under": 1.94}},
        },
        "over_under": {"line": 2.5, "over": .6, "under": .4},
    }


def score(old=False):
    return {"match_id": "m", "actual_score": "2-1" if old else "1-2",
            "actual_winner": "home" if old else "away",
            "result_available_at": "2026-11-12T22:00:00+08:00" if old
            else "2026-11-12T22:01:00+08:00"}


def pause(barrier):
    # A repaired implementation may serialize the reads. Do not deadlock it.
    try:
        barrier.wait(3)
    except BrokenBarrierError:
        pass


def wait_ready(event):
    if not event.wait(WAIT):
        raise TimeoutError("竞争暂停钩子未在期限内触发")


def work(root, action, i, extra):
    store = SotStore(Path(root) / "db.sqlite3")
    if action == "initialize":
        store.initialize()
        return "initialized"
    if action == "raw":
        return store.append_raw_capture(source_name="concurrency_test",
            request_fingerprint=str(i), payload={"i": i}, match_id="m",
            captured_at="2026-11-12T18:00:00+08:00")
    if action == "prediction":
        snapshot = store.append_market_snapshot(match_id="m", capture_id=extra,
            payload={"i": i}, captured_at="2026-11-12T18:00:00+08:00",
            euro_complete=True, asian_complete=True, totals_complete=True,
            is_prematch=True, normalizer_version="concurrency_test")
        return store.freeze_prediction(match_id="m", market_snapshot_id=snapshot,
            as_of_time="2026-11-12T19:00:00+08:00", decision={"i": i},
            model_version="concurrency_test", policy_hash="test", storage_mode="league_sot")
    if action == "result":
        return store.write_result(match_id="m", status="completed",
            home_score=i, away_score=0, winner="home", source_name="concurrency_test",
            payload={"i": i}, expected_previous_version=0)
    if action == "revision":
        return RevisionRepository(root).append("test", "m", {"i": i},
                                               idempotency_key=str(i))
    if action == "export":
        return SotPersistenceFacade(root).export_archive(Path(root) / "export.json")
    if action == "facade_prediction":
        return SotPersistenceFacade(root).record_prediction_entry(fixture(i))
    if action == "locked":
        store.set_metadata("after_lock", "committed")
        return "committed"
    if action == "migration":
        class PausedConnection(sqlite3.Connection):
            def execute(self, sql, *args, **kwargs):
                cursor = super().execute(sql, *args, **kwargs)
                if sql == "PRAGMA table_info(prediction_versions)":
                    rows = list(cursor)
                    pause(extra)
                    return rows
                return cursor

        class PausedStore(SotStore):
            def _connect(self, *, readonly=False):
                if readonly:
                    return super()._connect(readonly=True)
                conn = sqlite3.connect(self.path, timeout=30, factory=PausedConnection)
                conn.row_factory = sqlite3.Row
                conn.execute("PRAGMA foreign_keys=ON")
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=FULL")
                return conn
        PausedStore(store.path).initialize()
        return "upgraded"
    if action in ("old_result", "old_finalize"):
        ready, release = extra
        if action == "old_result":
            payload = score(old=True)
            ready.set()
            require(release.wait(WAIT), "旧赛果等待释放超时")
            return SotPersistenceFacade(root).record_result(payload)
        from result_manager_ratings import _RMRatingsMixin

        class Stub(_RMRatingsMixin):
            base_dir = root
            prediction_archive_store = type("Archive", (), {"path": Path(root)/"archive.json"})()

            def _auto_sync_upset_case(self, result):
                ready.set()
                require(release.wait(WAIT), "旧收尾等待释放超时")
                return {}

            def _update_memory_result_entry(self, result):
                pass

        return Stub()._finalize_saved_result(score(old=True),
            sync_archive=False, refresh_derivatives=False)["sot_persistence"]
    if action == "night":
        from domain.nightly_validation import register, KIND
        from domain.prediction_evidence import BEIJING
        original = RevisionRepository.history

        def read_then_pause(self, kind, entity):
            rows = original(self, kind, entity)
            if kind == KIND:
                pause(extra)
            return rows

        with patch.object(RevisionRepository, "history", read_then_pause):
            return register(root, "2026-11-18", [{
                "match_id": f"m{i}", "league": "premier_league",
                "kickoff": datetime(2026, 11, 18, 20, tzinfo=BEIJING),
            }], now=datetime(2026, 11, 18, 10, tzinfo=BEIJING))
    if action == "snapshot":
        ready, release = extra
        original = RevisionRepository.history

        def read_then_pause(self, kind, entity):
            rows = original(self, kind, entity)
            if entity == "a":
                ready.set()
                require(release.wait(WAIT), "快照读取等待释放超时")
            return rows

        with patch.object(RevisionRepository, "history", read_then_pause):
            return RevisionRepository(root).list_records("snapshot_test")
    raise ValueError(f"unknown_action:{action}")


def worker(root, action, i, barrier, out, extra):
    started = time.monotonic()
    try:
        if barrier is not None:
            barrier.wait(WAIT)
        result = {"ok": True, "value": work(root, action, i, extra)}
    except Exception as exc:
        result = {"ok": False, "error_type": type(exc).__name__,
                  "error": str(exc), "traceback": traceback.format_exc()}
    out.put({"action": action, "i": i, "seconds": time.monotonic()-started, **result})


class Processes:
    """Global deadline and unconditional child cleanup, including parent failure."""
    def __init__(self, root, jobs, *, synchronize=True):
        self.out = CTX.Queue()
        # Process.start drops its args. Keep semaphore owners alive until all
        # spawned children have finished unpickling and using them on macOS.
        self.jobs = jobs
        self.barrier = CTX.Barrier(len(jobs)) if synchronize else None
        self.children = [CTX.Process(target=worker,
            args=(str(root), action, i, self.barrier, self.out, extra))
            for action, i, extra in jobs]

    def __enter__(self):
        try:
            for child in self.children:
                child.start()
        except BaseException:
            self.close()
            raise
        return self

    def collect(self):
        deadline = time.monotonic() + WAIT
        rows = []
        for _ in self.children:
            while True:
                remaining = deadline-time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("子进程未在期限内返回完整证据")
                try:
                    rows.append(self.out.get(timeout=min(.2, remaining)))
                    break
                except queue.Empty:
                    failed = [p for p in self.children if p.exitcode not in (None, 0)]
                    if failed:
                        raise RuntimeError(
                            f"子进程启动或运行失败:{[(p.pid, p.exitcode) for p in failed]}"
                        )
        for child in self.children:
            child.join(timeout=max(.01, deadline-time.monotonic()))
            if child.is_alive() or child.exitcode != 0:
                raise RuntimeError(f"子进程退出异常:{child.pid}:{child.exitcode}")
        return rows

    def close(self):
        for child in self.children:
            if child.pid is not None:
                if child.is_alive():
                    child.terminate()
                child.join(2)
                if child.is_alive():
                    child.kill()
                    child.join(2)
        self.out.close()
        self.out.join_thread()

    def __exit__(self, *args):
        self.close()


def batch(root, action, ids, extra=None):
    with Processes(root, [(action, i, extra) for i in ids]) as group:
        return group.collect()


def successful(rows):
    require(all(row["ok"] for row in rows), f"并发调用失败:{rows}")


def setup(root):
    store = SotStore(root / "db.sqlite3")
    store.initialize()
    store.upsert_match(match_id="m", kickoff_at="2026-11-12T20:00:00+08:00")
    return store


def health(store):
    conn = store.read_connection()
    try:
        result = {"integrity_check": conn.execute("PRAGMA integrity_check").fetchone()[0],
                  "foreign_key_check": [list(r) for r in conn.execute("PRAGMA foreign_key_check")],
                  "summary": store.summary(conn)}
        require(result["integrity_check"] == "ok" and not result["foreign_key_check"],
                f"数据库完整性失败:{result}")
        return result
    finally:
        conn.close()


def result_row(facade):
    conn = facade.store().read_connection()
    try:
        return list(conn.execute(
            "SELECT home_score,away_score,result_version FROM results WHERE match_id='m'"
        ).fetchone())
    finally:
        conn.close()


def check(case, root, n, evidence):
    ids = list(range(n))
    if case == "cold_start":
        evidence["rows"] = batch(root, "initialize", ids)
        successful(evidence["rows"])
        evidence["health"] = health(SotStore(root/"db.sqlite3"))
    elif case == "append":
        store = setup(root)
        evidence["same_raw"] = batch(root, "raw", [0]*n)
        successful(evidence["same_raw"])
        capture = evidence["same_raw"][0]["value"]
        require(len({r["value"] for r in evidence["same_raw"]}) == 1, "采集幂等失败")
        evidence["different_raw"] = batch(root, "raw", list(range(1, n+1)))
        successful(evidence["different_raw"])
        evidence["same_prediction"] = batch(root, "prediction", [0]*n, capture)
        successful(evidence["same_prediction"])
        require(len({r["value"] for r in evidence["same_prediction"]}) == 1, "预测幂等失败")
        evidence["different_prediction"] = batch(root, "prediction", list(range(1, n+1)), capture)
        successful(evidence["different_prediction"])
        conn = store.read_connection()
        try:
            for table, column in (("prediction_versions", "version"),
                                  ("market_snapshots", "snapshot_version")):
                versions = [r[0] for r in conn.execute(f"SELECT {column} FROM {table} ORDER BY {column}")]
                evidence[table] = versions
                require(versions == list(range(1, n+2)), f"{table}版本不连续")
        finally:
            conn.close()
        evidence["health"] = health(store)
        require(evidence["health"]["summary"]["raw_captures"] == n+1, "采集记录数错误")
    elif case == "revisions":
        evidence["same"] = batch(root, "revision", [0]*n)
        evidence["different"] = batch(root, "revision", list(range(1, n+1)))
        successful(evidence["same"] + evidence["different"])
        history = RevisionRepository(root).history("test", "m")
        evidence["versions"] = [r["revision"] for r in history]
        require(evidence["versions"] == list(range(1, n+2)), "账本版本或散列链异常")
        require(len({r["value"]["record_id"] for r in evidence["same"]}) == 1, "账本幂等失败")
    elif case == "result_cas":
        store = setup(root)
        rows = evidence["rows"] = batch(root, "result", ids)
        accepted = [r for r in rows if r["ok"]]
        refused = [r for r in rows if not r["ok"]]
        require(len(accepted) == 1 and len(refused) == n-1, "CAS未拒绝竞争写入")
        require(all(r["error_type"] == "SotConflictError" and
                    "result_version_conflict" in r["error"] for r in refused),
                "拒绝原因不是受控版本冲突")
        evidence["health"] = health(store)
        require(evidence["health"]["summary"]["result_versions"] == 1, "结果版本数错误")
    elif case == "exports":
        facade = primary(root)
        successful(evidence.setdefault("writes", batch(root, "facade_prediction", ids)))
        successful(evidence.setdefault("exports", batch(root, "export", ids)))
        jobs = [("export" if i % 2 == 0 else "facade_prediction", n+i, None) for i in ids]
        with Processes(root, jobs) as group:
            evidence["mixed"] = group.collect()
        successful(evidence["mixed"])
        evidence["final_export"] = facade.export_archive(root/"export.json")
        exported = json.loads((root/"export.json").read_text())
        expected = {f"fixture-{i}" for i in ids} | {f"fixture-{n+i}" for i in ids if i % 2}
        require(set(exported) == expected, "导出缺失或残留记录")
        evidence["health"] = health(facade.store())
        require(evidence["health"]["summary"]["pending_outbox"] == 0, "导出事件未确认")
        require(evidence["final_export"]["output_hash"] ==
                hashlib.sha256((root/"export.json").read_bytes()).hexdigest(), "导出散列不一致")
    elif case == "legacy_migration":
        store = setup(root)
        conn = sqlite3.connect(store.path)
        try:
            conn.execute("ALTER TABLE prediction_versions DROP COLUMN source_key")
            conn.execute("ALTER TABLE prediction_versions DROP COLUMN source_name")
            conn.commit()
        finally:
            conn.close()
        evidence["rows"] = batch(root, "migration", [0, 1], CTX.Barrier(2))
        evidence["health"] = health(store)
        successful(evidence["rows"])
    elif case in ("stale_result", "stale_registry"):
        facade = primary(root)
        ready, release = CTX.Event(), CTX.Event()
        if case == "stale_registry":
            from runtime.result_sync import _load_registry, _save_registry, mark_result_sync_completed
            _save_registry(root, {"m": {"match_id": "m", "status": "pending"}})
        action = "old_result" if case == "stale_result" else "old_finalize"
        with Processes(root, [(action, 0, (ready, release))], synchronize=False) as group:
            wait_ready(ready)
            evidence["newer"] = facade.record_result(score())
            if case == "stale_registry":
                mark_result_sync_completed(root, "m", "1-2", "away")
            release.set()
            evidence["older"] = group.collect()
        evidence["current_result"] = result_row(facade)
        evidence["health"] = health(facade.store())
        if case == "stale_result":
            require(evidence["current_result"][:2] == [1, 2], "旧2-1覆盖较新1-2")
            for row in evidence["older"]:
                require(row["ok"] or row["error_type"] == "SotConflictError",
                        "旧赛果请求出现非受控错误")
        else:
            successful(evidence["older"])
            evidence["registry"] = dict(_load_registry(root))
            require(evidence["current_result"][:2] == [1, 2] and
                    evidence["registry"]["m"]["actual_score"] == "1-2",
                    "数据库与注册表不一致：旧收尾回写比分")
    elif case == "night_registration":
        evidence["rows"] = batch(root, "night", [0, 1], CTX.Barrier(2))
        successful(evidence["rows"])
        evidence["history"] = RevisionRepository(root).history(
            "candidate_night_preregistration", "2026-11-18")
        require(len(evidence["history"]) == 1, "无更正理由却产生两份首次预登记")
    elif case == "ledger_snapshot":
        repository = RevisionRepository(root)
        for entity in ("a", "b"):
            repository.append("snapshot_test", entity, {"state": "old"})
        ready, release = CTX.Event(), CTX.Event()
        with Processes(root, [("snapshot", 0, (ready, release))], synchronize=False) as group:
            wait_ready(ready)
            with repository.transaction() as conn:
                for entity in ("a", "b"):
                    repository.append_in_transaction(conn, "snapshot_test", entity, {"state": "new"})
            release.set()
            evidence["rows"] = group.collect()
        successful(evidence["rows"])
        latest = {r["entity"]: r["payload"]["state"] for r in evidence["rows"][0]["value"]}
        evidence["latest_states"] = latest
        require(len(set(latest.values())) == 1, "读到a旧/b新，集合不属于同一数据库快照")
    elif case == "long_lock":
        store = setup(root)
        conn = sqlite3.connect(store.path)
        try:
            conn.execute("BEGIN IMMEDIATE")
            started = time.monotonic()
            evidence["reader_value"] = store.metadata("machine_sot")
            evidence["reader_seconds"] = time.monotonic()-started
            rows = evidence["blocked"] = batch(root, "locked", [0])
            require(not rows[0]["ok"] and rows[0]["error_type"] == "OperationalError" and
                    "locked" in rows[0]["error"], "长写锁未产生明确超时")
            require(29 <= rows[0]["seconds"] < WAIT, "30秒忙等待边界异常")
        finally:
            conn.rollback()
            conn.close()
        evidence["recovered"] = batch(root, "locked", [0])
        successful(evidence["recovered"])
        evidence["health"] = health(store)
    else:
        raise ValueError(case)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=8, help="正常竞争场景进程数，2–32")
    parser.add_argument("--case", action="append", choices=CASES, help="只运行指定场景，可重复指定")
    parser.add_argument("--skip-long-lock", action="store_true", help="跳过约30秒的写锁超时检查")
    parser.add_argument("--output", type=Path, help="保存JSON到新的文件，父目录必须已存在")
    args = parser.parse_args()
    if not 2 <= args.workers <= 32:
        parser.error("--workers 必须为2–32")
    if args.output and (args.output.exists() or not args.output.parent.is_dir()
                        or args.output.suffix != ".json"):
        parser.error("--output 需要不存在的.json文件，且父目录已存在")
    selected = list(dict.fromkeys(args.case or CASES))
    if args.skip_long_lock:
        selected = [case for case in selected if case != "long_lock"]
    if not selected:
        parser.error("至少选择一个未跳过的场景")
    report = {"schema_version": 1, "workers": args.workers, "project": str(PROJECT),
              "meaning": "PASS=保护有效；FAIL=缺陷被复现；ERROR=测试未完成；退出码0/1/2",
              "instrumentation": "部分竞争在读取或收尾后暂停；不改变业务写入规则。"
                  "全部数据使用新建临时目录，外部同步副作用被测试桩关闭。",
              "cases": []}
    try:
        with tempfile.TemporaryDirectory(prefix="sot-concurrency-", dir="/tmp") as folder:
            report["isolated_root"] = folder
            for case in selected:
                root = Path(folder)/case
                root.mkdir()
                row = {"case": case, "evidence": {}}
                started = time.monotonic()
                print(f"RUN   {case}", flush=True)
                try:
                    check(case, root, args.workers, row["evidence"])
                    row["status"] = "PASS"
                except AssertionError as exc:
                    row.update(status="FAIL", reason=str(exc))
                except Exception as exc:
                    row.update(status="ERROR", reason=f"{type(exc).__name__}:{exc}",
                               traceback=traceback.format_exc())
                row["seconds"] = round(time.monotonic()-started, 3)
                report["cases"].append(row)
                print(f"{row['status']:<5} {case} ({row['seconds']}s)", flush=True)
    except KeyboardInterrupt:
        report["interrupted"] = True
    report["temporary_data_cleaned"] = not Path(report.get("isolated_root", "")).exists()
    report["summary"] = {status: sum(r["status"] == status for r in report["cases"])
                         for status in ("PASS", "FAIL", "ERROR")}
    code = 2 if report.get("interrupted") or report["summary"]["ERROR"] else (
        1 if report["summary"]["FAIL"] else 0)
    report["exit_code"] = code
    if args.output:
        try:
            with args.output.open("x", encoding="utf-8") as stream:
                json.dump(report, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
        except OSError as exc:
            print(f"ERROR 写入报告失败:{exc}", file=sys.stderr)
            return 2
    print(json.dumps({"summary": report["summary"], "exit_code": code,
                      "temporary_data_cleaned": report["temporary_data_cleaned"]}, ensure_ascii=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
