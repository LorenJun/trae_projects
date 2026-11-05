"""Update evidence on manifest writes and finalize when the running batch finishes."""

import argparse
from contextlib import closing
import json
import select
import subprocess
import sys
from pathlib import Path


def read_manifest(path):
    try:
        return json.loads(path.read_text())
    except (json.JSONDecodeError, OSError):
        return None


def export(folder, inputs):
    tools = Path(__file__).resolve().parent
    for name in ("compare_draw_matchid_refresh.py", "summarize_refetch_patterns.py",
                 "export_report.py"):
        cmd = [sys.executable, "-B", str(tools/name), "--output", str(folder)]
        if name != "export_report.py":
            cmd.extend(("--inputs", str(inputs)))
        subprocess.run(cmd, check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--inputs", type=Path, required=True)
    args = parser.parse_args()
    folder, inputs = args.output.resolve(), args.inputs.resolve()
    path = folder/"fetch_manifest.json"
    last = None
    with path.open("rb") as stream, closing(select.kqueue()) as queue:
        event = select.kevent(stream.fileno(), filter=select.KQ_FILTER_VNODE,
                             flags=select.KQ_EV_ADD | select.KQ_EV_CLEAR,
                             fflags=select.KQ_NOTE_WRITE)
        queue.control([event], 0, 0)
        while True:
            manifest = read_manifest(path)
            if manifest:
                counts = manifest["counts"]
                fingerprint = json.dumps(counts, sort_keys=True)
                if fingerprint != last:
                    export(folder, inputs)
                    last = fingerprint
                    print("EVIDENCE_UPDATED", counts, flush=True)
                if not counts.get("pending"):
                    current = read_manifest(path)
                    if current and current["counts"] == counts:
                        assert current["original_sources_unchanged"]
                        full = json.loads((folder/"full_chain_comparison.json").read_text())
                        print("FINALIZED", json.dumps({
                            "counts": counts,
                            "stop_reason": current.get("stop_reason"),
                            "original_sources_unchanged": True,
                            "report": str(folder/"report.md"),
                            "full_chain_hits_before": full["baseline"]["top1_hits"],
                            "full_chain_hits_after": full["pressure"]["top1_hits"]},
                            ensure_ascii=False), flush=True)
                        return
            # Native filesystem notification; no repeated fetch or command polling.
            queue.control(None, 1, None)


if __name__ == "__main__":
    main()
