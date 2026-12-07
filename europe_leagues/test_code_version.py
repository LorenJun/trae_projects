"""真实文件变更、旧模块重启及调度预算隔离；不访问网络或发送消息。"""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import daily_auto_predict as scheduler
from runtime import code_version as version


class CodeVersionTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name)
        (self.root / "config").mkdir()
        (self.root / "runtime").mkdir()
        (self.root / "config/source_layout.json").write_text(json.dumps({
            "source_directories": ["runtime"], "repository_support": [],
            "scheduler_wrappers": {"start.sh": []},
        }))
        (self.root / "start.sh").write_text("python runner.py\n")
        self.source = self.root / "feature.py"
        self.source.write_text("value = 'old'\n")
        self.guard = version.CodeVersionGuard(self.root)

    def test_same_timestamp_content_change_is_detected(self):
        old = self.source.stat()
        self.source.write_text("value = 'new'\n")
        os.utime(self.source, ns=(old.st_atime_ns, old.st_mtime_ns))
        with self.assertRaises(version.SourceChanged) as failure:
            self.guard.check("single")
        self.assertIn(str(self.source.resolve()), failure.exception.changed)

    def test_runtime_data_and_tests_do_not_restart_predictions(self):
        (self.root / "runtime/state.json").write_text('{"sent":true}')
        (self.root / "test_feature.py").write_text("assert True")
        self.assertEqual(self.guard.check("single")["sha256"], self.guard.sha256)

    def test_added_or_removed_sources_are_detected(self):
        added = self.root / "runtime/new_logic.py"
        added.write_text("value = 2")
        with self.assertRaises(version.SourceChanged):
            self.guard.check("added")
        added.unlink()
        self.source.unlink()
        with self.assertRaises(version.SourceChanged):
            self.guard.check("removed")

    def test_configuration_and_wrapper_changes_are_detected(self):
        (self.root / "start.sh").write_text("python new_runner.py\n")
        with self.assertRaises(version.SourceChanged):
            self.guard.check("wrapper")
        (self.root / "start.sh").write_text("python runner.py\n")
        (self.root / "config/policy.json").write_text('{"timeout":30}')
        with self.assertRaises(version.SourceChanged):
            self.guard.check("configuration")

    def test_changed_during_prediction_never_returns_old_result(self):
        @version.verified_prediction
        def predict():
            self.source.write_text("value = 'new'\n")
            return {"probabilities": [0.5, 0.3, 0.2]}
        with patch.object(version, "GUARD", self.guard):
            with self.assertRaises(version.SourceChanged):
                predict()

    def test_stable_prediction_contains_verification_evidence(self):
        @version.verified_prediction
        def predict():
            return {"success": True}
        with patch.object(version, "GUARD", self.guard):
            result = predict()
        self.assertEqual(result["code_version"]["status"], "current")
        self.assertEqual(result["code_version"]["sha256"], self.guard.sha256)

    def test_restart_happens_after_scheduler_lock_release(self):
        lock = self.root / "runtime/prediction.lock"
        def task():
            with scheduler.scheduler_run_lock("prematch", lock) as acquired:
                self.assertTrue(acquired)
                raise version.SourceChanged(["feature.py"])
        def execute(executable, argv):
            with lock.open("a+") as stream:
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.assertEqual(executable, sys.executable)
            self.assertEqual(argv[1], "-B")
        with patch.dict(os.environ, {"PREDICT_CODE_RESTART_COUNT": "0"}):
            with patch.object(version.os, "execv", side_effect=execute) as restart:
                version.run_entrypoint(task)
            restart.assert_called_once()
            self.assertEqual(os.environ["PREDICT_CODE_RESTART_COUNT"], "1")

    def test_restart_budget_is_bounded(self):
        def task():
            raise version.SourceChanged(["feature.py"])
        with patch.dict(os.environ, {"PREDICT_CODE_RESTART_COUNT": "3"}):
            with patch.object(version.os, "execv") as restart:
                with self.assertRaises(SystemExit) as outcome:
                    version.run_entrypoint(task)
            self.assertEqual(outcome.exception.code, 75)
            restart.assert_not_called()

    def test_real_reexec_loads_updated_module(self):
        script = self.root / "runner.py"
        project = str(Path(version.__file__).resolve().parents[1])
        script.write_text(
            "import sys, os\nfrom pathlib import Path\n"
            f"sys.path.insert(0, {project!r})\n"
            "from runtime import code_version as cv\n"
            "root=Path(__file__).parent\ncv.GUARD=cv.CodeVersionGuard(root)\n"
            "sys.path.insert(0, str(root))\nimport feature\n"
            "def main():\n"
            "    os.chdir(root/'runtime')\n"
            "    marker=root/'runtime/updated'\n"
            "    if not marker.exists():\n"
            "        marker.write_text('yes')\n"
            "        import py_compile\n"
            "        py_compile.compile(str(root/'feature.py'), "
            "cfile=str(root/'__pycache__'/('feature.'+sys.implementation.cache_tag+'.pyc')))\n"
            "        before=(root/'feature.py').stat()\n"
            "        (root/'feature.py').write_text(\"value = 'new'\\n\")\n"
            "        os.utime(root/'feature.py', ns=(before.st_atime_ns,before.st_mtime_ns))\n"
            "    cv.require_current_code('single')\n"
            "    print(feature.value)\n"
            "cv.run_entrypoint(main)\n"
        )
        env = {**os.environ, "PREDICT_CODE_RESTART_COUNT": "0"}
        env.pop("PREDICT_TRACE_PATH", None)
        process = subprocess.run([sys.executable, "-B", script.name], cwd=self.root,
                                 capture_output=True, text=True, timeout=15, env=env)
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(process.stdout.strip(), "new")
        self.assertIn("code_version_restart", process.stderr)

    def test_prematch_version_check_precedes_retry_state_changes(self):
        with patch.object(scheduler, "require_current_code",
                          side_effect=version.SourceChanged(["feature.py"])):
            with patch.object(scheduler, "save_prematch_retries") as save:
                with patch.object(scheduler, "ResultManager") as manager:
                    with self.assertRaises(version.SourceChanged):
                        scheduler.run_prematch("")
        save.assert_not_called()
        manager.assert_not_called()

    def test_child_result_is_rejected_when_parent_sources_change(self):
        match = {"league": "la_liga", "home_team": "A", "away_team": "B",
                 "match_date": "2026-11-08", "match_time": "23:15"}
        result = subprocess.CompletedProcess(["predict"], 0,
            '{"success":true,"data":{"probabilities":[0.5,0.3,0.2]}}', "")
        with patch.object(scheduler, "require_current_code", side_effect=[
                {"status": "current"}, version.SourceChanged(["feature.py"])]):
            with patch.object(scheduler, "run_owned", return_value=result) as execute:
                with self.assertRaises(version.SourceChanged):
                    scheduler._predict_once(match, 60)
        execute.assert_called_once()


if __name__ == "__main__":
    unittest.main()
