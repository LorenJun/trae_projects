"""离线调用真实采集入口，确认使用本实例返回的 CDP 端口。"""
from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "europe_leagues"))
import okooo_fetch_daily_schedule as daily
import okooo_fetch_sfc_issue as sfc
import okooo_save_snapshot as snapshot


def main():
    with TemporaryDirectory() as scratch:
        app = Path(scratch) / "europe_leagues"
        app.mkdir()
        session = Mock(spec=["open", "eval_json", "close"])
        session.eval_json.return_value = {
            "clicked": True, "found": True, "year": 2026, "month": 10,
            "count": 1, "rows": [{
                "mid": "1", "href": "https://m.okooo.com/match/history.php?MatchID=1",
                "text": "2026-10-31 Alpha 21:00 Beta"}],
        }
        with patch.object(snapshot, "_ensure_local_chrome", return_value={"port": 43123}), patch.object(
            snapshot, "LocalChromeSession", return_value=session
        ) as factory, patch.object(daily, "__file__", str(app / "okooo_fetch_daily_schedule.py")), patch.object(
            daily.time, "sleep", return_value=None
        ), patch.object(sys, "argv", ["daily", "--league", "英超", "--date", "2026-10-31"]), redirect_stdout(StringIO()):
            daily.main()
            assert factory.call_args.args[0] == 43123
            session.close.assert_called_once()
            result = json.loads((app / ".okooo-scraper/schedules/premier_league/2026-10-31.json").read_text())
            assert result["matches"][0]["match_id"] == "1"
        session = Mock(spec=["open", "eval_json", "close"])
        session.eval_json.return_value = {"issue": "999", "rows": []}
        with patch.object(snapshot, "_ensure_local_chrome", return_value={"port": 43124}), patch.object(
            snapshot, "LocalChromeSession", return_value=session
        ) as factory, patch.object(sfc.time, "sleep", return_value=None):
            sfc.fetch_sfc_issue(base_dir=app, expected_issue="999", chrome_path="/isolated/chrome",
                                save_cache=False)
            assert factory.call_args.args[0] == 43124
            session.close.assert_called_once()
    output = {"daily_schedule_actual_port": 43123, "sfc_actual_port": 43124,
              "sessions_closed": True, "status": "PASS", "network_used": False}
    (Path(__file__).parent / "caller_port_probe.json").write_text(json.dumps(output, indent=2))
    print(json.dumps(output))


if __name__ == "__main__":
    main()
