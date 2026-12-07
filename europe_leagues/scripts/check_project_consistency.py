#!/usr/bin/env python3
"""Read-only checks of current documentation, CLI options and preserved evidence."""
import argparse
from datetime import datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def check(root=ROOT, *, cli_parser=None):
    root = Path(root).resolve()
    if cli_parser is None and (root / "app/cli.py").is_file():
        from app.cli import build_parser
        cli_parser = build_parser()
    commands = {}
    if cli_parser is not None:
        for action in cli_parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                commands.update(action.choices)
    documents = sorted(set((root / "docs").rglob("*.md")) |
                       set(root.glob("*.md")) |
                       {path for directory in ("app", "scripts", "collectors", "domain",
                                                "harness", "models", "runtime", "storage",
                                                "tools", "presentation", "fourteen_matches")
                        for path in (root / directory).glob("README.md")} |
                       set((root.parent / "agents").glob("*.md")) |
                       set((root.parent / "docs/architecture").glob("*.md")) |
                       ({root.parent / "agent.md"} if (root.parent / "agent.md").is_file() else set()))
    errors, links, snippets = [], 0, 0
    for path in documents:
        display_path = (str(path.relative_to(root)) if path.is_relative_to(root)
                        else "../" + str(path.relative_to(root.parent)))
        text = path.read_text(encoding="utf-8")
        prose = re.sub(r"(?ms)^```.*?^```[^\n]*", "", text)
        for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", prose):
            target = target.strip().split(" ", 1)[0].strip("<>")
            if not target or target.startswith("#") or re.search(r"[{}<>]", target):
                continue
            parsed = urlsplit(target)
            if parsed.scheme and parsed.scheme != "file":
                continue
            relative = unquote(parsed.path)
            resolved = Path(relative) if parsed.scheme == "file" else path.parent / relative
            links += 1
            if not resolved.exists():
                errors.append({"file": display_path, "kind": "missing_link",
                               "target": target})
        for line in text.replace("\\\n", " ").splitlines():
            match = re.search(r"(?:app/cli\.py|prediction_system\.py)\s+([a-z][a-z0-9-]*)(?=\s|`|$)(.*)", line)
            if not match or not commands:
                continue
            command, tail = match.groups()
            tail = tail.split("`", 1)[0]
            if command not in commands:
                errors.append({"file": display_path, "kind": "unknown_command",
                               "command": command})
                continue
            snippets += 1
            valid = {option for action in commands[command]._actions
                     for option in action.option_strings}
            for option in re.findall(r"(?<!\w)--[a-z][a-z0-9-]*", tail):
                if option not in valid:
                    errors.append({"file": display_path, "kind": "unknown_option",
                                   "command": command, "option": option})
    preserved = {}
    state_file = root / "docs/project_state_current.json"
    if state_file.exists():
        state = json.loads(state_file.read_text(encoding="utf-8"))
        inventory_path = root / "docs/source_inventory.json"
        if inventory_path.is_file():
            inventory = json.loads(inventory_path.read_text())
            recorded = state.get("source_layout") or {}
            if (recorded.get("sources") != len(inventory["files"])
                    or recorded.get("counts") != inventory["counts"]):
                errors.append({"kind": "source_state_stale", "file": "docs/project_state_current.json"})
        for relative, expected in state.get("preserved_evidence_sha256", {}).items():
            path = root.parent / relative
            actual = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
            preserved[relative] = actual == expected
            if actual != expected:
                errors.append({"kind": "preserved_evidence_changed", "file": relative})
    return {"schema": "project_consistency_check_v1", "checked_at": datetime.now().astimezone().isoformat(),
            "status": "PASS" if not errors else "FAIL", "documents": len(documents),
            "local_links": links, "cli_snippets": snippets, "errors": errors,
            "preserved_evidence": preserved, "read_only": True}


def update_state(root, *, regression_report=None):
    """Refresh only current metadata; old test and delivery evidence retain their own dates."""
    root = Path(root)
    path = root / "docs/project_state_current.json"
    state = json.loads(path.read_text())
    inventory = json.loads((root / "docs/source_inventory.json").read_text())
    clock = datetime.now().astimezone().isoformat()
    if regression_report:
        from scripts.run_regression import source_fingerprint
        regression = json.loads(Path(regression_report).read_text())
        if (regression.get("status") != "PASS" or not regression.get("shutdown_verified")
                or not regression.get("source_stable")
                or regression.get("tested_source") != source_fingerprint(root)):
            raise ValueError("regression_not_verified_for_current_source")
        state.setdefault("previous_code_regression", state.get("code_regression"))
        state["code_regression"] = regression
        state["regression_scope"] = "current_source_full_regression_and_shutdown"
    state.update(checked_at=clock, scope="documentation_index_and_current_verification")
    state["source_layout"].update(sources=len(inventory["files"]), counts=inventory["counts"],
                                  formal_commands=len(inventory["formal_commands"]))
    path.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--update-state", action="store_true")
    parser.add_argument("--regression-report", type=Path)
    args = parser.parse_args()
    if args.regression_report and not args.update_state:
        parser.error("--regression-report requires --update-state")
    if args.update_state:
        update_state(args.root, regression_report=args.regression_report)
    result = check(args.root)
    text = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    print(text)
    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
