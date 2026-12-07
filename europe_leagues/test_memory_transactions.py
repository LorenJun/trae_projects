"""Prediction and result writers share one atomic MEMORY transaction."""
import builtins
from concurrent.futures import ThreadPoolExecutor
import multiprocessing
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch

from domain.persistence import PredictionPersistenceService
from result_manager import ResultManager
from storage._textio import atomic_write_text


def prediction(i):
    return {"league_code": "europa_league", "league_name": "欧联",
            "match_date": "2026-11-06", "home_team": f"主队{i}", "away_team": f"客队{i}",
            "match_id": str(1400000 + i), "prediction": "主胜", "predicted_winner": "home",
            "confidence": .6, "top_scores": [("2-1", .2)], "applied_weights": {"test": True}}


def process_write(base, i, barrier, queue):
    service = PredictionPersistenceService(base, None, None)
    barrier.wait(timeout=10)
    queue.put(service.update_prediction_memory(prediction(i), sync_derivatives=False))


class TestMemoryTransactions(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name) / "europe_leagues"
        self.base.mkdir()
        self.memory = self.base.parent / "MEMORY.md"
        self.original = "前文\n<!-- prediction-memory:start -->\n<!-- prediction-memory:end -->\n后文\n"
        self.memory.write_text(self.original)
        self.service = PredictionPersistenceService(str(self.base), None, None)

    def test_concurrent_prediction_waits_until_prior_read_modify_write_completes(self):
        first_read, second_read, release = threading.Event(), threading.Event(), threading.Event()
        counter, guard = [0], threading.Lock()

        def observed_open(file, mode="r", *args, **kwargs):
            stream = builtins.open(file, mode, *args, **kwargs)
            if Path(file).resolve() == self.memory.resolve() and mode == "r":
                with guard:
                    counter[0] += 1
                    number = counter[0]
                if number == 1:
                    first_read.set()
                    if not release.wait(timeout=5):
                        stream.close()
                        raise TimeoutError("first_reader_release")
                else:
                    second_read.set()
            return stream

        with patch("domain.persistence.open", side_effect=observed_open, create=True):
            with ThreadPoolExecutor(2) as pool:
                first = pool.submit(self.service.update_prediction_memory, prediction(1),
                                    sync_derivatives=False)
                self.assertTrue(first_read.wait(timeout=5))
                second = pool.submit(self.service.update_prediction_memory, prediction(2),
                                     sync_derivatives=False)
                try:
                    self.assertFalse(second_read.wait(timeout=.1))
                finally:
                    release.set()
                self.assertEqual(first.result(timeout=5)["status"], "updated")
                self.assertEqual(second.result(timeout=5)["status"], "updated")
        content = self.memory.read_text()
        for i in (1, 2):
            self.assertIn(f"主队{i}", content)
        self.assertTrue(content.startswith("前文\n"))
        self.assertTrue(content.endswith("后文\n"))

    def test_independent_processes_keep_all_prediction_entries(self):
        context = multiprocessing.get_context("spawn")
        barrier, queue = context.Barrier(3), context.Queue()
        processes = [context.Process(target=process_write,
                     args=(str(self.base), i, barrier, queue)) for i in (1, 2, 3)]
        try:
            for process in processes:
                process.start()
            statuses = [queue.get(timeout=10) for _ in processes]
            for process in processes:
                process.join(timeout=5)
                self.assertEqual(process.exitcode, 0)
            self.assertTrue(all(s["status"] == "updated" for s in statuses))
            content = self.memory.read_text()
            self.assertTrue(all(f"主队{i}" in content for i in (1, 2, 3)))
        finally:
            for process in processes:
                if process.is_alive():
                    process.terminate()
                    process.join()
            queue.close()

    def test_failed_replace_keeps_existing_memory_and_removes_temporary_file(self):
        with patch("storage._textio.os.replace", side_effect=OSError("replace_failed")):
            with self.assertRaisesRegex(OSError, "replace_failed"):
                atomic_write_text(self.memory, "新版")
        self.assertEqual(self.memory.read_text(), self.original)
        self.assertFalse(list(self.memory.parent.glob("MEMORY.md.tmp.*")))

    def test_result_update_keeps_other_predictions_and_protects_completed_entry(self):
        for i in (1, 2):
            self.assertEqual(self.service.update_prediction_memory(
                prediction(i), sync_derivatives=False)["status"], "updated")
        result = prediction(1) | {"actual_score": "2-1", "actual_winner": "home"}
        ResultManager(str(self.base))._update_memory_result_entry(result)
        completed = self.memory.read_text()
        self.assertIn("赛果:", completed)
        self.assertIn("主队2", completed)
        self.assertEqual(self.service.update_prediction_memory(
            prediction(1), sync_derivatives=False)["reason"], "settled_memory_protected")
        self.assertEqual(self.memory.read_text(), completed)

    def test_batch_results_replace_memory_once_and_report_unmatched_entry(self):
        for i in (1, 2):
            self.service.update_prediction_memory(prediction(i), sync_derivatives=False)
        manager = ResultManager(str(self.base))
        payloads = [prediction(i) | {"actual_score": "2-1", "actual_winner": "home"}
                    for i in (1, 2, 3)]
        with patch("storage._textio.atomic_write_text", wraps=atomic_write_text) as write:
            statuses = manager._update_memory_result_entries(payloads, archive={})
        self.assertEqual([row["status"] for row in statuses], ["updated", "updated", "no_match"])
        write.assert_called_once()
        self.assertEqual(self.memory.read_text().count("赛果: 主胜 2-1"), 2)

    def test_batch_replace_failure_never_reports_success(self):
        self.service.update_prediction_memory(prediction(1), sync_derivatives=False)
        previous = self.memory.read_text()
        manager = ResultManager(str(self.base))
        with patch("storage._textio.os.replace", side_effect=OSError("replace_failed")):
            statuses = manager._update_memory_result_entries(
                [prediction(1) | {"actual_score": "2-1", "actual_winner": "home"}], archive={})
        self.assertEqual(statuses[0]["status"], "write_failed")
        self.assertEqual(self.memory.read_text(), previous)

    def test_reconcile_read_failure_is_observable(self):
        with patch.object(Path, "read_text", side_effect=PermissionError("unreadable")):
            result = ResultManager(str(self.base)).reconcile_memory_pending_entries()
        self.assertEqual(result["status"], "read_failed")
        self.assertEqual(result["reconciled_count"], 0)

    def test_conflicting_batch_results_preserve_original_entry(self):
        self.service.update_prediction_memory(prediction(1), sync_derivatives=False)
        previous = self.memory.read_text()
        result = ResultManager(str(self.base))._update_memory_result_entries([
            prediction(1) | {"actual_score": "2-1", "actual_winner": "home"},
            prediction(1) | {"actual_score": "0-1", "actual_winner": "away"}], archive={})
        self.assertEqual([row["status"] for row in result], ["conflicting_results"] * 2)
        self.assertEqual(self.memory.read_text(), previous)


if __name__ == "__main__":
    unittest.main()
