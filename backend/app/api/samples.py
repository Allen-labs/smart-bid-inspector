"""示例项目：一键载入示例项目、材料与演示账号。

路由登记见 app/auth/route_permissions.py（POST /api/samples/load，登录后可调用）；
权限点 project.create 由本路由自己校验，未登录由认证中间件先拦下。
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Request

from app.auth.permissions import PROJECT_CREATE
from app.core import db
from app.core.errors import AppError, conflict
from app.samples.loader import load_sample

router = APIRouter(prefix="/samples", tags=["samples"])

# 同一进程内串行载入：示例项目虽是“先删后建”的幂等操作，并发触发仍会互相删掉刚建的项目
_load_lock = asyncio.Lock()


@router.post("/load")
async def load(request: Request) -> dict:
    """载入示例项目，返回项目、投标人、演示账号与审查运行编号。"""
    current = getattr(request.state, "user", None)
    if current is None:
        raise AppError("AUTH_REQUIRED", "请先登录", status=401)
    if not current.has(PROJECT_CREATE):
        raise AppError("AUTH_FORBIDDEN", "当前角色没有“新建审查”权限", status=403)
    if _load_lock.locked():
        raise conflict("示例项目正在载入，请稍候再试")

    async with _load_lock:
        factory = db.session_factory()
        async with factory() as session:
            result = await load_sample(session)

    # 本版载入示例只建项目与材料，不自动发起审查；run_ids 留给前端统计“审查次数”
    return {**result, "run_ids": []}
