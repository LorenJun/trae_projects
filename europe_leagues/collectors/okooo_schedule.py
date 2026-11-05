"""Fetch an Okooo daily schedule through the canonical schedule script."""

from __future__ import annotations

import io
import json
import runpy
import sys
import traceback
from pathlib import Path
from typing import Any, Dict, Optional


def fetch_day(league_name: str, league_code: str, date: str) -> Optional[Dict[str, Any]]:
    del league_code  # Kept in the signature for callers that operate on league codes.
    original_argv = sys.argv.copy()
    original_stdout = sys.stdout
    try:
        captured_output = io.StringIO()
        sys.stdout = captured_output
        sys.argv = [
            "okooo_fetch_daily_schedule.py",
            "--league",
            league_name,
            "--date",
            date,
            "--chrome-port",
            "9222",
        ]
        script_path = Path(__file__).resolve().parent.parent / "okooo_fetch_daily_schedule.py"
        runpy.run_path(str(script_path), run_name="__main__")

        output_lines = captured_output.getvalue().strip().splitlines()
        out_path = Path(output_lines[-1].strip()) if output_lines else None
        if out_path and out_path.is_file():
            print(f"抓取成功: {league_name} {date} -> {out_path.name}")
            payload = json.loads(out_path.read_text(encoding="utf-8"))
            return payload if isinstance(payload, dict) else None
        print(f"未找到输出文件: {league_name} {date}")
        return None
    except KeyboardInterrupt:
        raise
    except BaseException as exc:
        print(f"抓取异常: {league_name} {date} -> {exc}")
        print(traceback.format_exc())
        return None
    finally:
        sys.argv = original_argv
        sys.stdout = original_stdout
