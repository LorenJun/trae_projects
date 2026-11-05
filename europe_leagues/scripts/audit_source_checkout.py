#!/usr/bin/env python3
"""隔离复制交付范围，验证入口与全量回归；--install-core 使用独立核心环境。"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import venv

ROOT = Path(__file__).resolve().parents[1]
SKIP = {".okooo-scraper", ".venv", "venv_browser", "node_modules", "__pycache__"}
SUFFIXES = {".py", ".md", ".json", ".csv", ".sh", ".txt", ".html"}
TEST_RUNNER = """
import json, time, unittest
started = time.monotonic()
suite = unittest.defaultTestLoader.discover(".", pattern="test_*.py")
result = unittest.TextTestRunner(verbosity=1).run(suite)
print(json.dumps({
    "tests": result.testsRun, "failures": len(result.failures),
    "errors": len(result.errors), "skipped": len(result.skipped),
    "seconds": round(time.monotonic() - started, 3),
    "failure_names": [test.id() for test, _ in result.failures],
    "error_names": [test.id() for test, _ in result.errors],
}))
raise SystemExit(not result.wasSuccessful())
"""


def copy_checkout(destination):
    """源码与静态夹具副本；MEMORY、运行库、盘口、浏览器 profile 均不作为启动依赖。"""
    application = destination / "europe_leagues"
    for directory, children, files in os.walk(ROOT, followlinks=False):
        children[:] = sorted(part for part in children
                             if part not in SKIP and not part.startswith(".")
                             and not (Path(directory) / part).is_symlink())
        for name in files:
            source = Path(directory) / name
            if name.startswith(".") or source.is_symlink() or source.suffix not in SUFFIXES:
                continue
            target = application / source.relative_to(ROOT)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    policy = json.loads((ROOT / "config/source_layout.json").read_text(encoding="utf-8"))
    support = [ROOT / path for path in policy["repository_support"]]
    support.extend(ROOT / item["source"] for item in policy["external_references"])
    for source in support:
        relative = source.resolve().relative_to(ROOT.parent.resolve())
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    for fixture in policy.get("test_data_files", []):
        source = ROOT / fixture["path"]
        raw = source.read_bytes()
        if hashlib.sha256(raw).hexdigest() != fixture["sha256"]:
            raise ValueError("test_fixture_content_changed:" + fixture["path"])
        target = application / fixture["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw)
    return application


def verify(output, *, install_core=False, run_tests=True):
    output = Path(output).resolve()
    if output.exists():
        raise ValueError("verification_output_already_exists")
    output.mkdir(parents=True)
    report = {"isolated_source_checkout": True, "fresh_core_environment": install_core,
              "steps": [], "status": "RUNNING"}
    summary = output / "verification.json"
    environment = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
    # 不能继承指回真实工作区的 Python 搜索路径。
    environment.pop("PYTHONPATH", None)
    environment.pop("PYTHONHOME", None)
    try:
        with TemporaryDirectory(prefix="europe-leagues-checkout-") as temporary:
            checkout = Path(temporary)
            application = copy_checkout(checkout)
            interpreter = Path(sys.executable)
            commands = []
            if install_core:
                isolated = checkout / ".venv"
                venv.EnvBuilder(with_pip=True).create(isolated)
                interpreter = isolated / "bin/python3"
                commands.append(("install", [str(interpreter), "-m", "pip", "install",
                    "--only-binary=:all:", "-r", str(checkout / "requirements-core.lock.txt")]))
            commands.extend([
                ("structure", [str(interpreter), "-B", "scripts/check_source_layout.py"]),
                ("formal_cli", [str(interpreter), "-B", "app/cli.py", "--help"]),
                ("compatibility_cli", [str(interpreter), "-B", "prediction_system.py", "--help"]),
                ("api_module", [str(interpreter), "-B", "-m", "app.api_server", "--help"]),
            ])
            if run_tests:
                commands.append(("regression", [str(interpreter), "-B", "-c", TEST_RUNNER]))
            for name, command in commands:
                started = time.monotonic()
                with (output / (name + ".log")).open("w", encoding="utf-8") as log:
                    result = subprocess.run(command, cwd=application, env=environment,
                                            stdout=log, stderr=subprocess.STDOUT, timeout=900)
                step = {"step": name, "returncode": result.returncode,
                        "seconds": round(time.monotonic() - started, 3)}
                report["steps"].append(step)
                print(json.dumps(step, ensure_ascii=False), flush=True)
                summary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                   encoding="utf-8")
                if result.returncode:
                    report["status"] = "FAIL"
                    break
            else:
                report["status"] = "PASS"
        report["temporary_checkout_removed"] = True
    except Exception as exc:
        report.update(status="FAIL", error=type(exc).__name__ + ":" + str(exc))
        raise
    finally:
        summary.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="新的持久验证证据目录")
    parser.add_argument("--install-core", action="store_true", help="安装锁定核心依赖，不复用共享 venv")
    parser.add_argument("--entries-only", action="store_true", help="仅核对结构和帮助入口")
    args = parser.parse_args()
    report = verify(args.output, install_core=args.install_core, run_tests=not args.entries_only)
    print(json.dumps({"status": report["status"], "output": str(args.output)}, ensure_ascii=False))
    return 0 if report["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
