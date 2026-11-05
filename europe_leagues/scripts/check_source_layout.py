#!/usr/bin/env python3
"""核对源码归属、静态引用和入口；--update 重建索引，默认只读检查。"""
import argparse
import ast
from collections import Counter, defaultdict
from fnmatch import fnmatchcase
import json
import hashlib
import os
from pathlib import Path
import plistlib
import subprocess


ROOT = Path(__file__).resolve().parents[1]
POLICY = ROOT / "config/source_layout.json"
INVENTORY = ROOT / "docs/source_inventory.json"
INDEX = ROOT / "docs/SOURCE_INVENTORY.md"


def source_paths(policy):
    paths = []
    excluded = set(policy["excluded_directories"])
    for directory, children, files in os.walk(ROOT, followlinks=False):
        children[:] = sorted(name for name in children
                             if not name.startswith(".") and name not in excluded
                             and not (Path(directory) / name).is_symlink())
        for name in files:
            if not name.endswith(".py") or name.startswith("."):
                continue
            relative = (Path(directory) / name).relative_to(ROOT)
            if len(relative.parts) > 1 and relative.parts[0] not in policy["source_directories"]:
                raise ValueError(f"source_directory_undeclared:{relative.as_posix()}")
            paths.append(relative.as_posix())
    return sorted(paths)


def ownership(path, policy):
    parts = Path(path).parts
    name = parts[-1]
    if name.startswith("test_"):
        return "tests", "test"
    if len(parts) == 1:
        matches = [group for group in policy["root_groups"] if path in group["files"]]
        if len(matches) != 1:
            raise ValueError(f"root_owner_missing_or_ambiguous:{path}")
        return matches[0]["owner"], matches[0]["role"]
    if parts[0] in policy["package_owners"]:
        return policy["package_owners"][parts[0]], "library"
    if parts[0] == "scripts":
        matches = [group for group in policy["script_groups"]
                   if any(fnmatchcase(name, pattern) for pattern in group["patterns"])]
        if len(matches) != 1:
            raise ValueError(f"script_owner_missing_or_ambiguous:{path}")
        owner = matches[0]["owner"]
        return owner, owner + "_entry"
    if parts[0] == "tools" or "/analysis/predictions/" in path:
        return "research", "legacy_tool"
    raise ValueError(f"package_owner_missing:{path}")


def module_name(path):
    name = path.removesuffix(".py").replace("/", ".")
    return name.removesuffix(".__init__")


def imported_names(tree, path):
    package = module_name(path).split(".")
    if not path.endswith("/__init__.py"):
        package = package[:-1]
    names = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            prefix = ".".join(package[:len(package) - node.level + 1]) if node.level else ""
            base = ".".join(part for part in (prefix, node.module) if part)
            names.add(base)
            names.update(".".join(part for part in (base, alias.name) if part)
                         for alias in node.names if alias.name != "*")
    return names


def main_guard(tree):
    return any(isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
               and "__main__" in ast.unparse(node.test) and "__name__" in ast.unparse(node.test)
               for node in tree.body)


def literal_file_references(tree, paths):
    return sorted({node.value for node in ast.walk(tree)
                   if isinstance(node, ast.Constant) and isinstance(node.value, str)
                   and node.value in paths})


def caller_route(caller, target, graph):
    pending = [(caller, [caller])]
    visited = set()
    for current, route in pending:
        if current == target:
            return route
        if current in visited:
            continue
        visited.add(current)
        pending.extend((dependency, route + [dependency])
                       for dependency in graph.get(current, ()) if dependency not in visited)
    return []


def formal_commands(tree):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "FORMAL_COMMANDS"
                for target in node.targets):
            return list(ast.literal_eval(node.value))
    raise ValueError("formal_commands_missing")


def cli_command_routes(tree, commands):
    parser_names = []
    routes = {}
    for function in tree.body:
        if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        if function.name == "build_parser":
            for node in ast.walk(function):
                if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                        and node.func.attr == "add_parser" and node.args
                        and isinstance(node.args[0], ast.Constant)
                        and isinstance(node.args[0].value, str)):
                    parser_names.append(node.args[0].value)
        elif function.name == "main":
            for node in ast.walk(function):
                if (isinstance(node, ast.If) and isinstance(node.test, ast.Compare)
                        and ast.unparse(node.test.left) == "args.command"
                        and len(node.test.ops) == 1 and isinstance(node.test.ops[0], ast.Eq)
                        and len(node.test.comparators) == 1
                        and isinstance(node.test.comparators[0], ast.Constant)
                        and isinstance(node.test.comparators[0].value, str)):
                    command = node.test.comparators[0].value
                    if command in routes:
                        raise ValueError(f"cli_dispatch_duplicate:{command}")
                    routes[command] = [
                        ast.unparse(call.func) for statement in node.body for call in ast.walk(statement)
                        if isinstance(call, ast.Call)]
    if len(parser_names) != len(set(parser_names)):
        raise ValueError("cli_parser_commands_duplicated")
    if set(commands) != set(parser_names) or set(commands) != set(routes):
        raise ValueError("cli_command_surface_mismatch:" + json.dumps({
            "formal": sorted(commands), "parser": sorted(parser_names),
            "dispatch": sorted(routes)}, ensure_ascii=False))
    return {command: routes[command] for command in commands}


def cli_command_roles(tree, commands):
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "COMMAND_AGENT_ROLES"
                for target in node.targets):
            roles = ast.literal_eval(node.value)
            if set(commands) != set(roles):
                raise ValueError("cli_command_roles_mismatch")
            return {command: roles[command] for command in commands}
    raise ValueError("cli_command_roles_missing")


def build_inventory(policy):
    paths = source_paths(policy)
    modules = {module_name(path): path for path in paths}
    trees = {path: ast.parse((ROOT / path).read_text(encoding="utf-8"), filename=path)
             for path in paths}
    incoming = defaultdict(set)
    outgoing = {}
    for path, tree in trees.items():
        dependencies = {modules[name] for name in imported_names(tree, path) if name in modules}
        outgoing[path] = sorted(dependencies - {path})
        for dependency in outgoing[path]:
            incoming[dependency].add(path)
    rows = []
    for path, tree in trees.items():
        owner, role = ownership(path, policy)
        entry = next((item for item in policy["registered_entries"] if item["path"] == path), None)
        if entry:
            role = entry["kind"]
        if path in policy.get("compatibility_shims", {}):
            role = "compatibility_entry"
        if owner not in policy["owners"]:
            raise ValueError(f"owner_undefined:{path}:{owner}")
        description = ast.get_docstring(tree) or ""
        rows.append({
            "path": path, "owner": owner, "role": role,
            "executable": main_guard(tree),
            "description": description.splitlines()[0] if description else "",
            "imports": outgoing[path], "imported_by": sorted(incoming[path]),
            "literal_file_references": literal_file_references(tree, trees),
        })
    commands = formal_commands(trees["app/cli.py"])
    if len(commands) != len(set(commands)):
        raise ValueError("formal_commands_duplicated")
    command_routes = cli_command_routes(trees["app/cli.py"], commands)
    command_roles = cli_command_roles(trees["app/cli.py"], commands)
    # 导入和文件名原文构成静态路线；不证明运行时一定执行该分支。
    graph = {row["path"]: sorted(set(row["imports"] + row["literal_file_references"])) for row in rows}
    compatibility_routes = []
    for shim, implementation in policy.get("compatibility_shims", {}).items():
        if shim not in trees or implementation not in trees or shim == implementation:
            raise ValueError(f"compatibility_target_missing:{shim}:{implementation}")
        if (not main_guard(trees[shim]) or not main_guard(trees[implementation])
                or implementation not in outgoing[shim]
                or ownership(shim, policy)[0] != ownership(implementation, policy)[0]):
            raise ValueError(f"compatibility_contract_mismatch:{shim}:{implementation}")
        compatibility_routes.append({"caller": shim, "target": implementation,
                                     "route": [shim, implementation]})
    for wrapper, targets in policy["scheduler_wrappers"].items():
        graph[wrapper] = targets
    entry_routes = []
    for entry in policy["registered_entries"]:
        if entry["path"] not in trees or not main_guard(trees[entry["path"]]):
            raise ValueError(f"registered_entry_not_executable:{entry['path']}")
        for caller in entry["callers"]:
            if not (ROOT / caller).is_file():
                raise ValueError(f"entry_caller_missing:{caller}")
            route = caller_route(caller, entry["path"], graph)
            if not route:
                raise ValueError(f"entry_caller_route_missing:{caller}:{entry['path']}")
            entry_routes.append({"caller": caller, "target": entry["path"], "route": route})
    for wrapper, targets in policy["scheduler_wrappers"].items():
        text = (ROOT / wrapper).read_text(encoding="utf-8")
        for target in targets:
            if not (ROOT / target).is_file() or target not in text:
                raise ValueError(f"scheduler_target_missing:{wrapper}:{target}")
    for path in policy["repository_support"]:
        if not (ROOT / path).is_file():
            raise ValueError(f"repository_support_missing:{path}")
    for fixture in policy.get("test_data_files", []):
        path = ROOT / fixture["path"]
        if (not path.is_file()
                or hashlib.sha256(path.read_bytes()).hexdigest() != fixture["sha256"]):
            raise ValueError(f"test_fixture_missing_or_changed:{fixture['path']}")
    for reference in policy["external_references"]:
        text = (ROOT / reference["source"]).read_text(encoding="utf-8")
        for target in reference["targets"]:
            if target not in trees or target not in text:
                raise ValueError(f"external_entry_reference_missing:{reference['source']}:{target}")
    for path in policy["retired_entries"]:
        if (ROOT / path).exists():
            raise ValueError(f"retired_entry_reappeared:{path}")
    return {
        "schema_version": 1, "policy": "config/source_layout.json",
        "coverage": "Application sources only; includes local deferred imports, excludes runtime data and environments.",
        "formal_commands": commands, "counts": dict(sorted(Counter(row["owner"] for row in rows).items())),
        "cli_command_routes": command_routes, "cli_command_roles": command_roles,
        "entry_routes": entry_routes,
        "compatibility_routes": compatibility_routes,
        "test_data_files": policy.get("test_data_files", []),
        "external_references": policy["external_references"], "files": rows,
    }


def markdown_index(inventory, policy):
    rows = inventory["files"]
    lines = [
        "# 全量源码归属索引", "",
        "由 `scripts/check_source_layout.py --update` 生成；职责归属由 `config/source_layout.json` 维护。",
        "归属表示代码职责，不表示 Git 已交付、业务生产合格或研究脚本可安全直接运行。",
        "逐文件静态导入及被引用关系见 [source_inventory.json](source_inventory.json)。",
        "本索引不扫描虚拟环境、浏览器工具、缓存或数据文件；动态 import、子进程与外部技能须另行核对。", "",
        f"共 {len(rows)} 个 Python 文件；测试 {inventory['counts'].get('tests', 0)} 个；"
        f"非测试 {len(rows) - inventory['counts'].get('tests', 0)} 个。", "",
        "| 职责 | 文件数 |", "|---|---:|",
    ]
    lines += [f"| {policy['owners'][owner]} | {count} |"
              for owner, count in inventory["counts"].items()]
    lines += ["", "## 已登记入口", "",
              "| 文件 | 类型 | 调用方式 | 说明 |", "|---|---|---|---|"]
    for entry in policy["registered_entries"]:
        path = entry["path"]
        command = f"python -m {module_name(path)}" if entry["launch"] == "module" else f"python {path}"
        lines.append(f"| [{path}](../{path}) | {entry['kind']} | `{command}` | {entry['note']} |")
    lines += ["", "## 正式 CLI 子命令", "",
              " · ".join(f"`{command}`" for command in inventory["formal_commands"]), "",
              "## 逐文件归属", "",
              "`main` 列只表明存在 `__main__` 分支；示例、迁移、研究和发送入口均不自动执行。", "",
              "| 文件 | 职责 | 角色 | main |", "|---|---|---|---|"]
    for row in rows:
        lines.append(f"| [{row['path']}](../{row['path']}) | {policy['owners'][row['owner']]} | "
                     f"{row['role']} | {'是' if row['executable'] else '否'} |")
    lines += ["", "## 已迁移实现与兼容入口", "",
              "| 兼容文件 | 实际实现 |", "|---|---|"]
    for route in inventory["compatibility_routes"]:
        lines.append(f"| [{route['caller']}](../{route['caller']}) | "
                     f"[{route['target']}](../{route['target']}) |")
    return "\n".join(lines) + "\n"


def git_source_status(inventory):
    output = subprocess.check_output(
        ["git", "ls-files", "--others", "--exclude-standard", "--", "europe_leagues"],
        cwd=ROOT.parent, text=True)
    untracked = set(output.splitlines())
    paths = [row["path"] for row in inventory["files"]
             if row["owner"] != "tests" and "europe_leagues/" + row["path"] in untracked]
    return {"untracked_non_test_count": len(paths), "untracked_non_test_sources": paths}


def external_launchd(policy, directory):
    checks = []
    for mode, wrapper in (("nightly", "run_nightly_predict.sh"),
                          ("prematch", "run_prematch_predict.sh"),
                          ("review", "run_daily_review.sh")):
        path = directory / f"com.europeleagues.{mode}.plist"
        with path.open("rb") as handle:
            value = plistlib.load(handle)
        expected = str(ROOT / wrapper)
        arguments = value.get("ProgramArguments", [])
        if expected not in arguments:
            raise ValueError(f"launchd_target_mismatch:{path}")
        checks.append({"label": value.get("Label"), "wrapper": wrapper,
                       "targets": policy["scheduler_wrappers"][wrapper]})
    return checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--update", action="store_true", help="重建受维护的 JSON/Markdown 索引")
    parser.add_argument("--git-status", action="store_true", help="附加当前未跟踪源码清单")
    parser.add_argument("--launchagents", type=Path, help="只读核对本机三个 launchd plist")
    args = parser.parse_args()
    try:
        policy = json.loads(POLICY.read_text(encoding="utf-8"))
        inventory = build_inventory(policy)
        index = markdown_index(inventory, policy)
        if args.update:
            INVENTORY.write_text(json.dumps(inventory, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            INDEX.write_text(index, encoding="utf-8")
        elif (json.loads(INVENTORY.read_text(encoding="utf-8")) != inventory
              or INDEX.read_text(encoding="utf-8") != index):
            raise ValueError("source_inventory_stale:run --update after reviewing ownership")
        result = {"status": "ok", "sources": len(inventory["files"]),
                  "counts": inventory["counts"], "formal_commands": len(inventory["formal_commands"]),
                  "registered_entries": len(policy["registered_entries"]),
                  "compatibility_entries": len(inventory["compatibility_routes"]),
                  "external_skill_sources": len(policy["external_references"])}
        if args.git_status:
            result.update(git_source_status(inventory))
        if args.launchagents:
            result["launchd"] = external_launchd(policy, args.launchagents)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, SyntaxError, subprocess.CalledProcessError) as error:
        print(json.dumps({"status": "failed", "reason": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
