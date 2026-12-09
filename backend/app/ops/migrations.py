"""带版本号的数据库迁移。

目录 backend/migrations，文件名 NNN_说明.sql，三位编号，按编号顺序执行，每个文件一个事务，
执行记录在 schema_migrations 表里。重复启动不会重复执行。

早期的库是建表语句直接建的，没有迁移记录：第一次运行时把基线（000）记为已执行，之后的迁移照常执行。
全新的库先由调用方建好基线表，再进来记基线。所以这里的迁移只需要写“在基线之后新增的东西”，
并且都要可重复执行（IF NOT EXISTS）。
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

log = logging.getLogger("inspector")

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"
BASELINE_VERSION = "000"
NAME_PATTERN = re.compile(r"^(\d{3})_[\w\u4e00-\u9fff-]+\.sql$")


async def ensure_table(engine: AsyncEngine) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text(
                "CREATE TABLE IF NOT EXISTS schema_migrations ("
                "version varchar(16) PRIMARY KEY, name varchar(120) NOT NULL, applied_at timestamptz NOT NULL)"
            )
        )


async def applied_versions(engine: AsyncEngine) -> dict[str, str]:
    async with engine.connect() as conn:
        rows = await conn.execute(text("SELECT version, name FROM schema_migrations ORDER BY version"))
        return {version: name for version, name in rows.all()}


def pending_files(applied: dict[str, str]) -> list[tuple[str, str, Path]]:
    """还没执行的迁移文件，按编号升序。文件名不合规的直接报错，免得悄悄漏掉。"""
    if not MIGRATIONS_DIR.is_dir():
        return []
    out: list[tuple[str, str, Path]] = []
    for path in sorted(MIGRATIONS_DIR.iterdir()):
        match = NAME_PATTERN.match(path.name)
        if path.suffix == ".sql" and not match:
            raise RuntimeError(f"迁移文件名不合规（应为 NNN_说明.sql）：{path.name}")
        if not match or match.group(1) == BASELINE_VERSION or match.group(1) in applied:
            continue
        out.append((match.group(1), path.stem[4:], path))
    return out


async def run_migrations(engine: AsyncEngine, *, baseline_ready: bool) -> dict:
    """执行还没跑过的迁移，返回本次执行了哪些。

    baseline_ready 表示基线表已经建好（全新的库先建表，已有的库本来就有）。
    """
    await ensure_table(engine)
    applied = await applied_versions(engine)
    if BASELINE_VERSION not in applied:
        if not baseline_ready:
            raise RuntimeError("基线表还没有建好，不能执行迁移")
        async with engine.begin() as conn:
            await conn.execute(
                text("INSERT INTO schema_migrations (version, name, applied_at) VALUES (:v, :n, :at)"),
                {"v": BASELINE_VERSION, "n": "baseline", "at": datetime.now(UTC)},
            )
        applied[BASELINE_VERSION] = "baseline"
    done: list[str] = []
    for version, name, path in pending_files(applied):
        sql = path.read_text(encoding="utf-8")
        try:
            async with engine.begin() as conn:
                await conn.execute(text(sql))
                await conn.execute(
                    text("INSERT INTO schema_migrations (version, name, applied_at) VALUES (:v, :n, :at)"),
                    {"v": version, "n": name, "at": datetime.now(UTC)},
                )
        except Exception as exc:  # noqa: BLE001 - 说清楚是哪个迁移失败，原样抛给启动流程
            raise RuntimeError(f"迁移 {path.name} 执行失败：{exc}") from exc
        log.info("已执行迁移 %s %s", version, name)
        done.append(version)
    return {"applied": done, "current": max(applied) if applied else None}
