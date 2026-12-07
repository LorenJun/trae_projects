#!/usr/bin/env python3
"""Generate launchd jobs for this checkout; install only with --install."""
import argparse
from pathlib import Path
import plistlib
import subprocess
import os

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "migration_delivery/LaunchAgents")
    parser.add_argument("--install", action="store_true",
                        help="Enable tasks on this Mac after the old Mac has stopped scheduling")
    args = parser.parse_args()
    output = Path.home() / "Library/LaunchAgents" if args.install else args.output
    output.mkdir(parents=True, exist_ok=True)
    app = ROOT / "europe_leagues"
    for mode, wrapper in [("nightly", "run_nightly_predict.sh"),
                          ("prematch", "run_prematch_predict.sh"),
                          ("review", "run_daily_review.sh")]:
        label = "com.europeleagues." + mode
        job = {"Label": label, "ProgramArguments": ["/bin/bash", str(app / wrapper)],
               "WorkingDirectory": str(app), "RunAtLoad": False,
               "StandardOutPath": str(app / f"launchd.{mode}.out.log"),
               "StandardErrorPath": str(app / f"launchd.{mode}.err.log")}
        if mode == "prematch":
            job["StartInterval"] = 600
        elif mode == "review":
            job["StartCalendarInterval"] = {"Hour": 13, "Minute": 0}
        else:
            job["StartCalendarInterval"] = [
                {"Weekday": day, "Hour": 18 if day in (0, 6) else 20, "Minute": 0}
                for day in range(7)]
        target = output / (label + ".plist")
        if args.install and target.exists():
            raise FileExistsError("Existing job must be reviewed first: " + str(target))
        target.write_bytes(plistlib.dumps(job))
        if args.install:
            subprocess.run(["launchctl", "bootstrap", f"gui/{os.getuid()}", str(target)], check=True)
        print(target)


if __name__ == "__main__":
    main()
