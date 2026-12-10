"""慧眼识标 SmartBidInspector 后端入口。"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import signal
import sys
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import (
    admin,
    assistant,
    auth,
    bidders,
    compare,
    documents,
    external,
    health,
    inspections,
    kb,
    knowledge,
    members,
    projects,
    providers,
    requirements,
    samples,
    system,
    websearch,
    workbench,
)
from app.api import (
    entities as entities_api,
)
from app.api import (
    models as models_api,
)
from app.api import (
    rules as rules_api,
)
from app.api import runs as recent_runs
from app.auth.middleware import install_auth
from app.core import db
from app.core.config import FRONTEND_DIST, VERSION, get_settings
from app.core.errors import error_body, install_handlers
from app.inspection.engine import mark_interrupted
from app.kb import service as kb_service
from app.knowledge import rules as rule_service
from app.knowledge import seeds as knowledge_seeds
from app.models import Base
from app.ops.migrations import run_migrations
from app.providers import registry

if sys.platform == "win32":
    # psycopg 的异步模式在 Windows 上需要 Selector 事件循环
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

log = logging.getLogger("inspector")


async def prepare_database() -> None:
    """建表、跑迁移；顺带确认 pgvector 可用（向量检索要用）。"""
    engine = await db.startup()
    try:
        async with engine.begin() as conn:
            await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        db.pgvector_ready = True
    except Exception as exc:  # noqa: BLE001 - 没有 pgvector 也要能启动，由健康检查如实报告
        log.warning("pgvector 不可用，语义检索将受影响：%s", type(exc).__name__)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # 知识库的表达式索引与向量列、核验任务表：各自幂等补齐，缺了也不影响其余功能
    await kb_service.ensure_schema()
    await registry.ensure_schema()
    # 建表语句只管新库和新增的表；已有表的新列、索引等增量改动走带版本号的迁移
    result = await run_migrations(engine, baseline_ready=True)
    if result["applied"]:
        log.info("本次执行了迁移：%s", "、".join(result["applied"]))
    # 规则库的强度与规则包对齐（只做一次）：规则库的启停与强度现在真正参与分析
    try:
        async with AsyncSession(engine) as rule_session:
            aligned = await rule_service.align_strengths_once(rule_session)
        if aligned:
            log.info("规则库里 %d 条规则的强度已对齐到规则包", aligned)
    except Exception as exc:  # noqa: BLE001 - 对齐失败不拦启动，规则按库里现有的设置执行
        log.warning("规则库强度对齐失败：%s: %s", type(exc).__name__, str(exc)[:160])
    # 内置知识（法规、规则）装进知识库：新装的系统开箱就有可检索的法规条文与完整的规则条目
    try:
        async with AsyncSession(engine) as seed_session:
            seeded = await knowledge_seeds.apply(seed_session)
        if any(seeded.values()):
            log.info(
                "知识库种子：新增法规 %d 部、更新 %d 部、补建规则条目 %d 条、按规则包刷新 %d 条",
                seeded["created"],
                seeded["updated"],
                seeded["rules_created"],
                seeded["rules_refreshed"],
            )
    except Exception as exc:  # noqa: BLE001 - 种子失败不拦启动，知识库里已有的内容照常可用
        log.warning("知识库种子装载失败：%s: %s", type(exc).__name__, str(exc)[:160])
    # 上次进程被强杀或退出时没跑完的运行：如实标成失败，不留“运行中”
    interrupted = await mark_interrupted()
    if interrupted:
        log.warning("有 %d 次运行在上次退出时被中断，已标记为失败", interrupted)


async def backfill_knowledge_vectors() -> None:
    """启动后给知识库里还没算向量的分段补向量（语义检索的加分项）。不拖慢启动；模型不可用时如实跳过。"""
    try:
        async with db.session_factory()() as session:
            count = await knowledge_seeds.backfill_embeddings(session)
        if count:
            log.info("知识库补算向量 %d 段", count)
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - 向量只是加分项，补不上不影响关键词检索
        log.warning("知识库向量补算失败：%s: %s", type(exc).__name__, str(exc)[:160])


@asynccontextmanager
async def lifespan(_: FastAPI):
    await prepare_database()
    # 向量在启动之后补算：服务先能访问，语义检索稍后就位
    backfill = asyncio.create_task(backfill_knowledge_vectors())
    try:
        yield
    finally:
        backfill.cancel()
        await asyncio.gather(backfill, return_exceptions=True)
        await db.shutdown()


def _trusted_peer(peer: str, trusted: str) -> bool:
    """来源地址是否属于受信任代理：支持单个地址、CIDR 网段与 *。"""
    rules = [item.strip() for item in trusted.split(",") if item.strip()]
    if not rules:
        return False
    if "*" in rules:
        return True
    try:
        address = ipaddress.ip_address(peer)
    except ValueError:
        return False
    for rule in rules:
        if rule == peer:
            return True
        try:
            if address in ipaddress.ip_network(rule, strict=False):
                return True
        except ValueError:
            continue
    return False


def create_app() -> FastAPI:
    settings = get_settings()
    # 接口文档默认不对外：线上用不到，开着只会把攻击面白送出去
    docs = {} if settings.expose_docs else {"docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title="慧眼识标 API", version=VERSION, lifespan=lifespan, **docs)
    install_handlers(app)
    # 响应压缩：JSON 与前端静态资源都能明显变小；1 KB 以下不压
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.get("/api")
    async def root() -> dict:
        return {"name": "慧眼识标", "version": VERSION}

    @app.get("/api/features")
    async def features() -> dict:
        """前端启动时读的环境开关。只回“有哪些能力”，不含任何配置细节。"""
        return {"fixtures": get_settings().fixtures_enabled}

    @app.post("/api/admin/shutdown")
    async def shutdown_server() -> dict:
        """本机一键停止。触发服务的正常退出流程，数据库会被妥善关闭；
        强杀进程会让数据库来不及收尾，下次启动可能读到最后一次的残留状态。"""
        asyncio.get_running_loop().call_later(0.5, signal.raise_signal, signal.SIGTERM)
        return {"message": "正在停止"}

    for router in (
        health.router,
        auth.router,
        admin.router,
        assistant.router,
        assistant.policy_router,
        models_api.router,
        entities_api.router,
        members.router,
        projects.router,
        bidders.router,
        documents.router,
        inspections.router,
        compare.router,
        recent_runs.router,
        requirements.router,
        kb.router,
        knowledge.router,
        # 项目知识：/projects/{id}/knowledge 与 projects.router 同一前缀，单独一个 router
        knowledge.project_router,
        providers.router,
        samples.router,
        system.router,
        external.router,
        websearch.router,
        workbench.router,
        rules_api.router,
    ):
        app.include_router(router, prefix="/api")

    # 登录与权限：必须在启动前装上；它在路由之后注册也要写在前面，避免带着旧进程跑
    install_auth(app)

    @app.middleware("http")
    async def forwarded_headers(request: Request, call_next):
        """反代后面还原真实来源地址与协议。

        只采信受信任代理（默认本机 nginx）发来的 X-Forwarded-For / X-Forwarded-Proto；
        客户端直连时这两个头一律忽略，否则谁都能把自己写成内网地址、把 http 写成 https。
        """
        settings = get_settings()
        peer = request.client.host if request.client else ""
        if _trusted_peer(peer, settings.trusted_proxies):
            forwarded_for = request.headers.get("x-forwarded-for", "")
            if forwarded_for:
                # 最左边是真实客户端；后面几段是逐层代理
                real_ip = forwarded_for.split(",")[0].strip()
                if real_ip:
                    request.scope["client"] = (real_ip, 0)
            proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip().lower()
            if proto in {"http", "https"}:
                request.scope["scheme"] = proto
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        """安全响应头：禁止被别的页面嵌入、禁止嗅探类型、不带来源信息、接口不缓存。"""
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        if request.url.path.startswith("/api"):
            response.headers.setdefault("Cache-Control", "no-store")
        return response

    @app.middleware("http")
    async def same_origin(request: Request, call_next):
        """本机服务只接受同源写操作：别的网页不能往这里塞文件或删项目。"""
        if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
            origin = request.headers.get("origin")
            if origin and origin.split("//", 1)[-1] != request.headers.get("host"):
                return JSONResponse(status_code=403, content=error_body("SYS_FORBIDDEN", "拒绝跨站请求"))
        return await call_next(request)

    # 前端构建产物由后端托管：单进程启动，本机一条命令就能跑。
    # 前端用的是历史路由，深链接（/projects/xxx）刷新时也要返回首页，不能 404。
    if FRONTEND_DIST.is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        async def spa(full_path: str):
            if full_path.startswith("api/") or full_path.startswith("api"):
                raise HTTPException(status_code=404, detail="接口不存在")
            # 关掉文档时，这几个路径不该回落到首页（否则看起来像“文档还开着”）
            if not settings.expose_docs and full_path in {"docs", "redoc", "openapi.json"}:
                raise HTTPException(status_code=404, detail="页面不存在")
            target = (FRONTEND_DIST / full_path).resolve()
            if full_path and target.is_file() and FRONTEND_DIST.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


app = create_app()
