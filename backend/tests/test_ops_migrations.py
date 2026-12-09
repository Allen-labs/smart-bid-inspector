"""带版本号的迁移：文件识别、重复执行不重复跑、执行记录。"""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import text

from app.core import db
from app.ops import migrations
from app.ops.migrations import applied_versions, pending_files, run_migrations


def test_files_are_sorted_and_skip_baseline_and_applied(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    for name in ("003_b.sql", "001_a.sql", "002_c.sql", "notes.txt"):
        (tmp_path / name).write_text("select 1", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)
    files = pending_files({"002": "c"})
    assert [(version, name) for version, name, _ in files] == [("001", "a"), ("003", "b")]


def test_baseline_is_never_a_file_to_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "000_baseline.sql").write_text("select 1", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)
    assert pending_files({}) == []


def test_bad_file_name_is_an_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    (tmp_path / "01_typo.sql").write_text("select 1", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="迁移文件名不合规"):
        pending_files({})


@pytest.mark.asyncio
async def test_startup_runs_each_migration_once(client):
    engine = await db.startup()
    applied = await applied_versions(engine)
    assert "000" in applied
    assert "001" in applied
    # 再跑一次：没有待执行的，记录不变
    again = await run_migrations(engine, baseline_ready=True)
    assert again["applied"] == []
    assert await applied_versions(engine) == applied


@pytest.mark.asyncio
async def test_failing_migration_names_the_file(client, tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    engine = await db.startup()
    (tmp_path / "900_boom.sql").write_text("this is not sql", encoding="utf-8")
    monkeypatch.setattr(migrations, "MIGRATIONS_DIR", tmp_path)
    with pytest.raises(RuntimeError, match="900_boom.sql"):
        await run_migrations(engine, baseline_ready=True)
    # 失败的迁移不记录，修好后下次启动会重跑
    async with engine.connect() as conn:
        assert (await conn.execute(text("SELECT count(*) FROM schema_migrations WHERE version = '900'"))).scalar() == 0
