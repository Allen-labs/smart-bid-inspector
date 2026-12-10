"""数据库连接。

本机形态不单独装数据库：由 pgserver 在本进程内拉起 PostgreSQL 16（自带 pgvector）。
设置了 INSPECTOR_DATABASE_URL 就连外部数据库，两种形态 SQL 相同。

启动、退出的几条规矩（都是实测踩出来的）：
- 数据库的程序文件和数据目录必须在纯英文路径下，否则初始化时解码日志会失败；
- 进程被强杀后，数据库进程可能还活着，重启时直接接管；接管前先真的连一次，一连上就被断开的库
  （它的子进程已经起不来）停掉重起；数据库也被强杀时，它下次启动会自动恢复；
- 退出时只有在没有别的后端进程在用的情况下才停数据库，否则会把别人正在用的库停掉。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from collections.abc import AsyncIterator
from contextlib import nullcontext
from pathlib import Path

import pgserver
import psutil
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import get_settings

log = logging.getLogger("inspector")
_server = None  # pgserver 句柄，进程存活期间保持
_engine: AsyncEngine | None = None
pgvector_ready = False  # 启动时确认 pgvector 可用后置 True，健康检查如实展示

START_TIMEOUT = 180  # 异常退出后的自动恢复实测约 35 秒，给足余量


def pgdata_dir() -> Path:
    """数据库数据目录的位置。

    pgserver 读取数据库子进程的输出时按 UTF-8 解码，而初始化日志会把目录路径原样打印；
    路径里有中文（系统按 GBK 输出）就会解码失败。所以数据目录必须是纯英文路径：
    工程本身在英文路径下就用 data/pgdata，否则落到用户目录下的 smart-bid-inspector/pgdata。
    也可以用环境变量 INSPECTOR_PGDATA 直接指定。
    """
    settings = get_settings()
    if settings.pgdata_dir:
        return Path(settings.pgdata_dir)
    default = Path(settings.data_dir) / "pgdata"
    if sys.platform != "win32" or str(default).isascii():
        # Linux 与 macOS 上数据库子进程的输出是 UTF-8，中文路径没有问题
        return default
    # Windows 上按 GBK 输出，pgserver 却按 UTF-8 解码，路径里有中文就会失败：换到纯英文的用户目录
    fallback = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "smart-bid-inspector" / "pgdata"
    if not str(fallback).isascii():
        raise RuntimeError("数据库数据目录需要纯英文路径，请用环境变量 INSPECTOR_PGDATA 指定")
    return fallback


def _psycopg_url(uri: str) -> str:
    # SQLAlchemy 对 postgresql:// 默认用 psycopg2；我们用的是 psycopg 3
    for prefix in ("postgresql+asyncpg://", "postgresql://"):
        if uri.startswith(prefix):
            return "postgresql+psycopg://" + uri[len(prefix) :]
    return uri


def _data_dir_of(argv: list[str]) -> str | None:
    """数据库进程命令行里 `-D` 指向的数据目录（归一化后）；没有这一项时返回 None。"""
    for index, item in enumerate(argv):
        if item in ("-D", "--pgdata"):
            return os.path.normcase(os.path.normpath(argv[index + 1])) if index + 1 < len(argv) else None
        if item.startswith("--pgdata="):
            return os.path.normcase(os.path.normpath(item[len("--pgdata=") :]))
    return None


def _postmaster(pgdata: Path):
    """正在运行的本数据目录的数据库进程信息；不是、或者拿不准时返回 None。

    能确定不是本目录的库，才动 pid 文件：
    - 进程号被别的程序占用，或者被另一个数据目录的库占用：pid 文件是残留的，删掉。
      不删的话数据库启动时只按进程号判断，会一直等。
    - 是数据库进程、但命令行里找不到数据目录：拿不准，原样留着。
      pid 文件一删，正在运行的库会在一分钟内自行关掉（它发现锁文件没了），
      连着它的后端全部超时。是不是真的没在跑，交给 pg_ctl 和数据库自己的锁文件检查去判定。
    """
    info = pgserver.postgres_server.PostmasterInfo.read_from_pgdata(pgdata)
    if info is None or not info.is_running():
        return None
    try:
        name = info.process.name()
        argv = info.process.cmdline()
    except psutil.Error:
        return None
    if not name.lower().startswith("postgres"):
        log.warning("数据库的进程号已被别的程序占用（%s），清掉残留的 pid 文件", name)
        (pgdata / "postmaster.pid").unlink(missing_ok=True)
        return None
    shown = _data_dir_of(argv)
    if shown is None:
        log.warning("数据库进程在运行，但命令行里找不到数据目录，保留 pid 文件：%s", argv)
        return None
    if shown == os.path.normcase(os.path.normpath(str(pgdata))):
        return info
    log.warning("进程号被另一个数据目录的数据库占用（%s），清掉残留的 pid 文件", shown)
    (pgdata / "postmaster.pid").unlink(missing_ok=True)
    return None


def _wait_ready(pgdata: Path, timeout: float) -> None:
    """数据库在启动或自动恢复期间状态是 starting，等它变成 ready。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        info = _postmaster(pgdata)
        if info is None or info.status == "ready":
            return
        time.sleep(1)
    raise RuntimeError("数据库启动后迟迟没有就绪，请查看数据目录下的 log")


def _probe(url: str) -> str | None:
    """真的连一次库：通返回 None，不通返回错误原文。

    进程在、端口也开着，不等于能连上：后端进程被强杀后留下的数据库，子进程一个都起不来，
    表现是一连上就被断开。只看进程和 pid 文件认不出这种情况。
    """
    import psycopg
    from sqlalchemy import make_url

    plain = make_url(url).set(drivername="postgresql")
    try:
        with psycopg.connect(plain.render_as_string(hide_password=False), connect_timeout=5):
            return None
    except psycopg.OperationalError as exc:
        return " ".join(str(exc).split())[:160]


def _stop_postgres(pgdata: Path) -> None:
    """把不接连接的库停掉：先正常停，停不下来就立刻停。"""
    for mode in ("fast", "immediate"):
        try:
            pgserver.pg_ctl(["-w", "-t", "30", "-m", mode, "stop"], pgdata=str(pgdata), timeout=40)
            return
        except Exception:  # noqa: BLE001 - 这一档停不下来换下一档，两档都不行在最后抛出
            continue
    raise RuntimeError(f"数据库停不下来，请查看数据目录下的 log：{pgdata}")


def _ensure_postgres_ready(pgdata: Path) -> None:
    """确保数据库进程在跑、已就绪，并且真的能连上。

    pgserver 自带的启动最多只等 10 秒，异常退出后的自动恢复要半分钟以上，
    所以这里自己启动并给足时间；首次初始化仍然交给 pgserver。
    """
    if not (pgdata / "PG_VERSION").exists():
        return
    lock = getattr(pgserver.PostgresServer, "_lock", None)
    with lock if lock is not None else nullcontext():  # 和 pgserver 共用一把跨进程锁，两个实例不会同时启动
        stale = (pgdata / "postmaster.pid").exists()
        running = _postmaster(pgdata)
        if running is not None:  # 已经在跑，或者别的进程刚把它启动起来
            _wait_ready(pgdata, START_TIMEOUT)
            broken = _probe(running.get_uri()) if running.port else None
            if broken is None:
                return
            # 接管到的库不接连接：停掉重起。已提交的数据都在数据目录里，不会丢
            log.warning("接管到的数据库不接连接（%s），正在重启数据库…", broken)
            _stop_postgres(pgdata)
            stale = True
        if stale:
            log.warning("数据库上次没有正常退出，正在自动恢复，通常一分钟内完成，请稍候…")
        port = pgserver.utils.find_suitable_port("127.0.0.1")
        try:
            pgserver.pg_ctl(
                [
                    "-w",
                    "-t",
                    str(START_TIMEOUT),
                    "-o",
                    '-h "127.0.0.1"',
                    "-o",
                    f"-p {port}",
                    "-l",
                    str(pgdata / "log"),
                    "start",
                ],
                pgdata=str(pgdata),
                timeout=START_TIMEOUT + 20,
            )
        except Exception:
            # 库其实已经在跑、只是上一步没认出来时，新起的那个会因数据目录被锁而退出：
            # 这时再认一次，认出来就直接接管
            if _postmaster(pgdata) is not None:
                _wait_ready(pgdata, START_TIMEOUT)
                return
            raise
        _wait_ready(pgdata, 60)


async def _start_pgserver(pgdata: Path):
    """启动或接管数据库，返回 pgserver 句柄；失败重试 5 次。"""
    loop = asyncio.get_running_loop()
    key = pgdata.expanduser().resolve()
    last_error: Exception | None = None
    for _ in range(5):
        try:
            await loop.run_in_executor(None, _ensure_postgres_ready, pgdata)
            # 上一次失败会在 pgserver 里留下句柄，清掉重来
            pgserver.PostgresServer._instances.pop(key, None)
            return await asyncio.wait_for(loop.run_in_executor(None, pgserver.get_server, str(pgdata)), timeout=60)
        except Exception as exc:  # noqa: BLE001 - 重试完仍失败，抛出带位置的错误
            last_error = exc
            await asyncio.sleep(3)
    raise RuntimeError(f"数据库启动失败，请查看数据目录下的 log：{pgdata}") from last_error


async def startup() -> AsyncEngine:
    """拉起或连接数据库，返回引擎。重复调用返回同一个。"""
    global _engine, _server
    if _engine is not None:
        return _engine
    settings = get_settings()
    if settings.database_url:
        url = _psycopg_url(settings.database_url)
    else:
        pgdata = pgdata_dir()
        pgdata.mkdir(parents=True, exist_ok=True)
        log.info("数据库数据目录：%s", pgdata)
        # 首次初始化和自动恢复都比较慢，放进线程，避免卡住事件循环
        _server = await _start_pgserver(pgdata)
        url = _psycopg_url(_server.get_uri())
    _engine = create_async_engine(url, pool_pre_ping=True)
    return _engine


def _live_handles(server) -> list[int]:
    """还在使用这个数据库的其他后端进程。

    进程异常退出后，pgserver 的使用名单里会留下已经不存在的进程号；只算还活着的 Python 进程。
    """
    mine = os.getpid()
    alive = []
    for pid in server.global_process_id_list.get():
        if pid == mine:
            continue
        try:
            if psutil.Process(pid).name().lower().startswith("python"):
                alive.append(pid)
        except psutil.Error:
            continue
    return alive


def stop_database(pgdata: Path) -> None:
    """把数据库停干净。本工具是单进程使用，没人用了就不留后台进程。"""
    try:
        if _postmaster(pgdata) is not None:
            pgserver.pg_ctl(["-w", "-m", "fast", "stop"], pgdata=str(pgdata), timeout=30)
    except Exception as exc:  # noqa: BLE001 - 停不下来只记日志，不阻碍退出
        log.warning("停止数据库时出错：%s %s", type(exc).__name__, exc)


async def shutdown() -> None:
    global _engine, _server
    if _engine is not None:
        await _engine.dispose()
        _engine = None
    if _server is not None:
        server, _server = _server, None
        others = _live_handles(server)
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, server.cleanup)
        if not others:
            await loop.run_in_executor(None, stop_database, Path(server.pgdata))


async def ping() -> str:
    """返回“版本号，数据目录”；连不上会抛异常。"""
    engine = await startup()
    async with engine.connect() as conn:
        version = (await conn.execute(text("SHOW server_version"))).scalar_one()
    # 数据目录是本机个人路径，不出现在界面与接口里（可用 scripts/backup.py 查看实际位置）
    return f"PostgreSQL {version}" + ("，内嵌数据库运行中" if _server is not None else "")


def session_factory() -> async_sessionmaker[AsyncSession]:
    if _engine is None:
        raise RuntimeError("数据库尚未启动")
    return async_sessionmaker(_engine, expire_on_commit=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """FastAPI 依赖：一个请求一个会话。"""
    async with session_factory()() as session:
        yield session
