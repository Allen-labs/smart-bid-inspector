"""健康检查：数据库、磁盘、模型、语义检索模型。只报事实，不假装正常。"""

from __future__ import annotations

import asyncio
import shutil

from fastapi import APIRouter

from app.core import db
from app.core.config import get_settings
from app.llm import client

router = APIRouter(tags=["health"])

DISK_MIN_FREE_GB = 10  # 与《性能容量估算与运维设计》的启动自检一致


def _check(status: str, detail: str, **extra) -> dict:
    return {"status": status, "detail": detail, **extra}


async def _database() -> dict:
    try:
        version = await db.ping()
    except Exception as exc:  # noqa: BLE001 - 健康检查要吞掉异常并如实上报
        return _check("down", f"数据库连不上：{type(exc).__name__}")
    return _check("ok", version)


def _disk(settings) -> dict:
    path = settings.data_dir
    if not path.exists():
        path.mkdir(parents=True, exist_ok=True)
    free_gb = shutil.disk_usage(path).free / 1024**3
    if free_gb < 1:
        return _check("down", f"磁盘剩余 {free_gb:.1f} GB", free_gb=round(free_gb, 1))
    if free_gb < DISK_MIN_FREE_GB:
        return _check("degraded", f"磁盘剩余 {free_gb:.1f} GB，低于 {DISK_MIN_FREE_GB} GB", free_gb=round(free_gb, 1))
    return _check("ok", f"磁盘剩余 {free_gb:.1f} GB", free_gb=round(free_gb, 1))


async def _llm(probe: bool) -> dict:
    if not client.is_configured():
        return _check("degraded", "未配置模型网关：语义研判不可用，将进入规则模式")
    if not probe:
        return _check("ok", "已配置；点右上角「重新检查」可验证连通性")
    result = await client.probe_once()
    if result.ok:
        return _check("ok", f"调用正常，{result.latency_ms} 毫秒", latency_ms=result.latency_ms)
    return _check("degraded", f"调用失败：{result.error}")


def _embedding(settings) -> dict:
    models_dir = settings.data_dir / "models"
    has_model = models_dir.is_dir() and any(models_dir.rglob("*.onnx"))
    if has_model:
        return _check("ok", "语义检索模型文件已就位")
    return _check("degraded", "语义检索模型尚未下载（首次检索时自动从镜像下载，约 90 MB）")


async def _ocr(settings) -> dict:
    """扫描页识别：引擎随包分发、离线可用；加载失败时扫描页只能标成未识别。"""
    if settings.ocr_max_pages <= 0:
        return _check("degraded", "扫描页识别已关闭：扫描页将标为未识别，不在检查范围内")
    try:
        from app.pipeline.ocr import _get_engine

        await asyncio.to_thread(_get_engine)
    except Exception as exc:  # noqa: BLE001 - 健康检查要吞掉异常并如实上报
        return _check("degraded", f"OCR 引擎不可用：{type(exc).__name__}，扫描页将标为未识别")
    return _check("ok", f"扫描页识别可用，每份文件最多识别 {settings.ocr_max_pages} 页")


@router.get("/health")
async def health(probe: bool = False) -> dict:
    settings = get_settings()
    checks = {
        "database": await _database(),
        "pgvector": (
            _check("ok", "语义检索可用")
            if db.pgvector_ready
            else _check("degraded", "pgvector 不可用：语义召回将失效，规则照常运行")
        ),
        "disk": _disk(settings),
        "llm": await _llm(probe),
        "embedding": _embedding(settings),
        "ocr": await _ocr(settings),
    }
    if checks["database"]["status"] == "down":
        overall = "down"
    elif any(c["status"] != "ok" for c in checks.values()):
        overall = "degraded"
    else:
        overall = "ok"
    return {"status": overall, "checks": checks}
