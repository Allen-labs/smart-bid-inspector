"""重置演示数据：删掉全部项目与材料，重新载入示例项目与演示账号。

既供命令行（python -m app.ops.reset，服务停止时）使用，也由运行中的
`POST /api/admin/reset-demo` 调用，所以不能因为“端口被占用”就拒绝。
真正需要拦下的是“有审查正在跑”：边删边写会留下半截数据。
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import delete, func, select, text

from app.core import db

log = logging.getLogger("inspector")

RUNNING_STATUSES = ("queued", "running")


async def reset_and_load_sample() -> dict:
    """清空业务数据后载入示例。返回示例项目与演示账号。"""
    from app.core.config import get_settings
    from app.models import Base, Project, Run

    engine = await db.startup()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    factory = db.session_factory()
    async with factory() as session:
        running = int(
            (
                await session.execute(
                    select(func.count()).select_from(Run).where(Run.status.in_(RUNNING_STATUSES))
                )
            ).scalar_one()
        )
        if running:
            raise RuntimeError(f"还有 {running} 次审查正在运行，请等它结束后再重置")

        project_ids = list((await session.execute(select(Project.id))).scalars())
        # 项目级联删除投标人、材料、运行、线索、复核、核验任务；知识库、审计、管理员不动
        await session.execute(delete(Project))
        # 用户表存在时只保留管理员，其余演示账号由载入示例重建（已存在的 demo-admin 会被复用）
        if await _table_exists(session, "users"):
            await session.execute(text("DELETE FROM users WHERE role <> 'admin'"))
        await session.commit()

        # 数据库记录删了，上传目录里的原文件也一并清掉，避免越积越多
        uploads = Path(get_settings().data_dir) / "uploads"
        for project_id in project_ids:
            shutil.rmtree(uploads / project_id, ignore_errors=True)

        # 关键：session 必须在同一个 async with 里交给 load_sample，关闭后再用会拿不到连接
        from app.samples.loader import load_sample

        result = await load_sample(session)

    log.info("已重置演示数据：%s", result.get("project_id"))
    return result


async def _table_exists(session, name: str) -> bool:
    result = await session.execute(text("SELECT to_regclass(:n) IS NOT NULL"), {"n": f"public.{name}"})
    return bool(result.scalar())
