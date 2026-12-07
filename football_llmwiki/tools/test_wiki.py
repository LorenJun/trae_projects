"""维护和证据查询回归；所有测试数据写入临时知识库。"""
import json
from datetime import timedelta
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
import vault_integrity as integrity
import verify
import wiki


@pytest.fixture
def vault(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(wiki, "ROOT", tmp_path)
    archive = {"alpha": {"league_code": "la_liga", "match_date": "2026-01-01",
                         "home_team": "甲", "away_team": "乙"}}
    stamp = {"archive_records": {k: wiki.digest(v) for k, v in archive.items()},
             "documents": {}, "storage": {}}
    monkeypatch.setattr(wiki, "source", lambda: (archive, stamp, wiki.digest(stamp)))
    monkeypatch.setattr(wiki, "_load_team_rows", lambda _: [])
    monkeypatch.setattr(wiki, "load_team_alias_map", lambda _: {})
    for name in ("README.md", "AGENTS.md", "PROJECT_MANAGEMENT.md", "annotations/market_rules.md"):
        wiki.write(tmp_path / name, "")
    wiki.build()
    capsys.readouterr()
    return tmp_path


def options(**changes):
    values = dict(mode="research", before=None, league=None, text="",
                  include_gaps=True, limit=12)
    values.update(changes)
    return SimpleNamespace(**values)


def test_build_缺页可以重建且旧证据时钟不变(vault):
    manifest = wiki.load_json(vault / "manifest.json")
    raw = vault / manifest["cases"][0]["raw"]
    old_bytes = raw.read_bytes()
    (vault / "wiki/index.md").unlink()
    wiki.build()
    assert (vault / "wiki/index.md").is_file()
    assert raw.read_bytes() == old_bytes


def test_build_人工改页明确阻断(vault):
    wiki.write(vault / "wiki/index.md", "人工内容")
    with pytest.raises(RuntimeError, match="manual_edit"):
        wiki.build()
    assert (vault / "wiki/index.md").read_text() == "人工内容"


def test_build_重复执行保持清单不变(vault):
    original = (vault / "manifest.json").read_bytes()
    wiki.build()
    assert (vault / "manifest.json").read_bytes() == original


def test_query_清单与冻结证据不一致时阻断(vault):
    m = wiki.load_json(vault / "manifest.json")
    m["cases"][0]["home"] = "无来源球队"
    wiki.write(vault / "manifest.json", wiki.encoded(m))
    with pytest.raises(RuntimeError, match="integrity"):
        wiki.query(options())


def test_lint_清单与冻结证据不一致时报告失败(vault):
    m = wiki.load_json(vault / "manifest.json")
    m["cases"][0]["home"] = "无来源球队"
    wiki.write(vault / "manifest.json", wiki.encoded(m))
    assert wiki.lint() == 1


def test_query_源改变时拒绝陈旧知识(vault, monkeypatch):
    monkeypatch.setattr(wiki, "source", lambda: ({}, {}, "changed"))
    with pytest.raises(RuntimeError, match="stale_wiki"):
        wiki.query(options())


def test_query_缺证案例不能进入赛前分母(vault, capsys):
    wiki.query(options(mode="predict", before="2099-01-01", include_gaps=False))
    output = json.loads(capsys.readouterr().out)
    assert output["selected"] == 0
    assert output["patterns"] == []


@pytest.mark.parametrize("changes", [
    {"limit": 0}, {"limit": -1}, {"league": "not_a_league"},
    {"before": "2026-2-01"}, {"before": "2026-02-30"},
    {"mode": "predict", "before": None, "include_gaps": False},
    {"mode": "predict", "before": "2026-11-25", "include_gaps": True},
])
def test_query_非法参数明确拒绝(vault, changes):
    with pytest.raises(ValueError):
        wiki.query(options(**changes))


def test_query_返回数与完整分母分别展示(vault, capsys):
    wiki.query(options(limit=1))
    output = json.loads(capsys.readouterr().out)
    assert output["selected"] == output["returned"] == 1
    assert output["truncated"] is False


def test_lint_原文缺失给出诊断而非崩溃(vault, capsys):
    m = wiki.load_json(vault / "manifest.json")
    (vault / m["cases"][0]["raw"]).unlink()
    assert wiki.lint() == 1
    output = json.loads(capsys.readouterr().out)
    assert any("invalid_case:" in error for error in output["errors"])


def test_lint_非法知识时间给出诊断(vault, capsys):
    m = wiki.load_json(vault / "manifest.json")
    c = m["cases"][0]
    raw = wiki.load_json(vault / c["raw"])
    c["knowledge_available_at"] = raw["knowledge_available_at"] = "unknown"
    wiki.write(vault / c["raw"], wiki.encoded(raw))
    wiki.write(vault / "manifest.json", wiki.encoded(m))
    assert wiki.lint() == 1
    output = json.loads(capsys.readouterr().out)
    assert any("invalid_knowledge_clock" in error for error in output["errors"])


def test_query_不能通过删除页面登记绕过校验(vault):
    m = wiki.load_json(vault / "manifest.json")
    m["generated_pages"].pop("wiki/index.md")
    wiki.write(vault / "manifest.json", wiki.encoded(m))
    with pytest.raises(RuntimeError, match="ownership_mismatch"):
        wiki.query(options())


def test_query_旧知识在刷新当天仍按自身时钟隔离(tmp_path, monkeypatch, capsys):
    original_root = wiki.ROOT
    # 使用只追加的旧快照，避免测试依赖当前源仍有合格案例。
    for raw_path in sorted((original_root / "raw/records").glob("*.json")):
        raw = wiki.load_json(raw_path)
        if raw["projection"]["prematch_eligible"]:
            c = {**raw["projection"], "id": wiki.digest(raw["projection"]["source_key"])[:20],
                 "raw": str(raw_path.relative_to(original_root)),
                 "knowledge_available_at": raw["knowledge_available_at"]}
            raw_content = raw_path.read_bytes()
            break
    else:
        pytest.fail("缺少首次编译保留的严格赛前时钟快照")
    monkeypatch.setattr(wiki, "ROOT", tmp_path)
    stamp = {"archive_records": {c["source_key"]: c["source_record_sha256"]}, "documents": {}, "storage": {}}
    fingerprint = wiki.digest(stamp)
    monkeypatch.setattr(wiki, "source", lambda: ({}, stamp, fingerprint))
    wiki.write(tmp_path / c["raw"], raw_content)
    pages = ["wiki/index.md", "wiki/gaps.md", "wiki/sources.md", f'wiki/cases/{c["id"]}.md',
             f'wiki/leagues/{c["league"]}.md', f'wiki/patterns/{c["league"]}/{wiki.pattern_id(c)}.md']
    for page in pages:
        wiki.write(tmp_path / page, "")
    m = {"generated_at": wiki.datetime.now(wiki.BJ).isoformat(), "source_fingerprint": fingerprint,
         "source_stamp": stamp, "compiler_sha256": wiki.compiler_fingerprint(), "cases": [c], "documents": [],
         "generated_pages": {p: wiki.file_hash(tmp_path / p) for p in pages},
         "summary": dict(archive_cases=1, research_cases=1, prematch_cases=1,
                         pattern_pages=1, leagues=1, source_documents=0, duplicate_versions_excluded=0)}
    wiki.write(tmp_path / "manifest.json", wiki.encoded(m))
    day = wiki.parse_time(c["knowledge_available_at"]).astimezone(wiki.BJ).date()
    wiki.query(options(mode="predict", before=str(day), include_gaps=False))
    assert json.loads(capsys.readouterr().out)["selected"] == 0
    next_day = max(day, wiki.datetime.strptime(c["date"], "%Y-%m-%d").date()) + timedelta(days=1)
    wiki.query(options(mode="predict", before=str(next_day), include_gaps=False))
    assert json.loads(capsys.readouterr().out)["selected"] == 1
    assert (tmp_path / c["raw"]).read_bytes() == raw_content


@pytest.mark.parametrize("rel", ["../outside", "/tmp/outside", "wiki/../../outside"])
def test_safe_path_禁止越界(tmp_path, rel):
    with pytest.raises(RuntimeError, match="unsafe_vault_path"):
        integrity.safe_path(tmp_path, rel)


def test_safe_path_禁止链接目标(tmp_path):
    (tmp_path / "wiki").symlink_to(tmp_path.parent, target_is_directory=True)
    with pytest.raises(RuntimeError, match="symlink_vault_path"):
        integrity.safe_path(tmp_path, "wiki/escaped.md")


@pytest.mark.parametrize("human_edit", [False, True])
def test_publish_中断后恢复并保护人工内容(tmp_path, monkeypatch, human_edit):
    first, second = tmp_path / "wiki/a.md", tmp_path / "wiki/b.md"
    manifest = tmp_path / "manifest.json"
    integrity.atomic_write(manifest, "old manifest")
    replace = integrity.os.replace
    def interrupted(src, dst):
        if Path(dst) == second:
            raise OSError("模拟磁盘写入中断")
        return replace(src, dst)
    with monkeypatch.context() as patch:
        patch.setattr(integrity.os, "replace", interrupted)
        with pytest.raises(OSError, match="模拟"):
            integrity.publish(tmp_path, {"wiki/a.md": "A", "wiki/b.md": "B"}, {"new": True}, {}, wiki.encoded)
    assert first.read_text() == "A"
    assert manifest.read_text() == "old manifest"
    assert (tmp_path / "log/pending_build.json").is_file()
    if human_edit:
        integrity.atomic_write(first, "人工内容")
        with pytest.raises(RuntimeError, match="manual_edit_during_publication"):
            integrity.recover(tmp_path)
        assert first.read_text() == "人工内容"
        assert not second.exists()
    else:
        assert integrity.recover(tmp_path) is True
        assert second.read_text() == "B"
        assert json.loads(manifest.read_text()) == {"new": True}
        assert integrity.recover(tmp_path) is False


def test_publish_禁止覆盖未登记文件(tmp_path):
    path = tmp_path / "wiki/manual.md"
    integrity.atomic_write(path, "人工内容")
    with pytest.raises(RuntimeError, match="unowned_generated_page"):
        integrity.publish(tmp_path, {"wiki/manual.md": "generated"}, {}, {}, wiki.encoded)
    assert path.read_text() == "人工内容"


def test_maintenance_lock_可重入且跨进程互斥(tmp_path):
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from pathlib import Path; from vault_integrity import maintenance_lock\n"
            "try:\n"
            " with maintenance_lock(Path(sys.argv[2])): print('acquired')\n"
            "except RuntimeError as exc: print(str(exc))\n")
    with integrity.maintenance_lock(tmp_path):
        with integrity.maintenance_lock(tmp_path):
            result = subprocess.run([sys.executable, "-B", "-c", code,
                                     str(Path(wiki.__file__).parent), str(tmp_path)],
                                    capture_output=True, text=True, timeout=15, check=True)
            assert "vault_maintenance_busy" in result.stdout
    result = subprocess.run([sys.executable, "-B", "-c", code,
                             str(Path(wiki.__file__).parent), str(tmp_path)],
                            capture_output=True, text=True, timeout=15, check=True)
    assert result.stdout.strip() == "acquired"


def test_verify_require_优化模式仍拒绝失败检查():
    code = ("import sys; sys.path.insert(0, sys.argv[1]); "
            "from verify import require; require(False, 'must_reject')")
    result = subprocess.run([sys.executable, "-B", "-O", "-c", code, str(Path(verify.__file__).parent)],
                            capture_output=True, text=True, timeout=15)
    assert result.returncode != 0
    assert "verification_failed:must_reject" in result.stderr


def test_build_新增历史引用保留原文并产生失效提示(vault):
    annotation = vault / "annotations/history.md"
    text = "[历史模式](../wiki/patterns/la_liga/retired.md)\n"
    wiki.write(annotation, text)
    wiki.build()
    m = wiki.load_json(vault / "manifest.json")
    retired = vault / "wiki/patterns/la_liga/retired.md"
    assert retired.is_file()
    assert "退出当前统计" in retired.read_text()
    assert m["summary"]["pattern_pages"] == 0
    assert m["summary"]["retired_pattern_pages"] == 1
    assert annotation.read_text() == text
    assert wiki.lint() == 0
