"""系统状态、备份与日志。

健康检查的公开接口在 health.py（不需要登录）；这里是需要登录的运维接口：
系统状态（带版本、启动时间、最近一次错误）、立即备份、当天日志尾部、重置演示数据。
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path

from fastapi import APIRouter, Query, Request

from app.api import health as health_api
from app.core import errors
from app.core.config import VERSION, get_settings

router = APIRouter(tags=["system"])
log = logging.getLogger("inspector")

STARTED_AT = datetime.now(UTC)


@router.get("/system/status")
async def system_status(request: Request) -> dict:
    settings = get_settings()
    # 与公开的健康检查是同一份检查；这里不探活模型，不发真实请求
    report = await health_api.health(request, probe=False)
    return {
        "status": report["status"],
        "version": VERSION,
        "checks": report["checks"],
        "started_at": STARTED_AT.isoformat(),
        "last_error": errors.LAST_ERROR,
        "log_dir": str(settings.data_dir / "logs"),
    }


@router.post("/system/backup")
async def backup_now() -> dict:
    """立即备份：数据库逻辑备份加上传文件与主密钥，打成一个压缩包。"""
    from app.ops.backup import create_backup

    result = create_backup()
    return {"file_name": result["file_name"], "size": result["size"]}


@router.get("/system/logs")
async def logs(date: str | None = Query(default=None, description="日期，格式 YYYY-MM-DD；不填取当天")) -> dict:
    """当天日志的尾部（已脱敏）。只读最后 500 行。"""
    settings = get_settings()
    day = date or datetime.now().strftime("%Y-%m-%d")
    path = settings.data_dir / "logs" / f"app.log.{day}"
    if not path.exists():
        path = settings.data_dir / "logs" / "app.log"
    if not path.exists():
        return {"date": day, "lines": []}
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]
    return {"date": day, "lines": lines}


@router.post("/admin/reset-demo")
async def reset_demo() -> dict:
    """重置演示数据：删掉全部项目与材料，重新载入示例项目与演示账号。"""
    from app.ops.reset import reset_and_load_sample

    return await reset_and_load_sample()


def log_dir() -> Path:
    return get_settings().data_dir / "logs"
