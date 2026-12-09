"""备份与恢复：数据库逻辑备份 + 上传文件 + 主密钥，打成一个压缩包。

数据库由 pgserver 在本进程内拉起，所以备份脚本直接找到数据目录、连上正在跑的库做 pg_dump；
后端没在跑时自己把库拉起来，备份完再停掉。恢复要求后端先停掉（否则会边写边覆盖）。
"""

from __future__ import annotations

import json
import logging
import os
import shutil
import socket
import subprocess
import sys
import time
import zipfile
from pathlib import Path

log = logging.getLogger("inspector")

DATA_FILES = ("uploads", "verifications", "secret.key")


def _pg_bin(name: str) -> Path | None:
    """pg_dump / psql 的位置：优先用 pgserver 自带的，其次找系统里的。"""
    import pgserver

    bundled = Path(pgserver.__file__).resolve().parent / "pginstall" / "bin" / (f"{name}.exe" if sys.platform == "win32" else name)
    if bundled.exists():
        return bundled
    found = shutil.which(name)
    return Path(found) if found else None


def _data_dir() -> Path:
    from app.core.db import pgdata_dir

    return pgdata_dir()


def _database_uri() -> tuple[str, bool]:
    """返回（连接串，是否由本次调用拉起）。"""
    import pgserver
    from pgserver.postgres_server import PostmasterInfo

    from app.core.config import get_settings

    settings = get_settings()
    if settings.database_url:
        uri = settings.database_url
        for prefix in ("postgresql+asyncpg://", "postgresql://"):
            if uri.startswith(prefix):
                uri = "postgresql+psycopg://" + uri[len(prefix) :]
        return uri, False
    pgdata = _data_dir()
    info = PostmasterInfo.read_from_pgdata(pgdata)
    started = info is None or not info.is_running()
    server = pgserver.get_server(str(pgdata))
    return server.get_uri(), started


def _run(command: list[str], timeout: int = 900) -> subprocess.CompletedProcess:
    return subprocess.run(command, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace")


def _stop_if_started(pgdata: Path) -> None:
    import pgserver
    from pgserver.postgres_server import PostmasterInfo

    info = PostmasterInfo.read_from_pgdata(pgdata)
    if info is not None and info.is_running():
        pgserver.pg_ctl(["-w", "-m", "fast", "stop"], pgdata=str(pgdata), timeout=30)


def port_in_use(port: int = 8765) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.5)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def create_backup(out_dir: Path | None = None) -> dict:
    """做一次备份，返回压缩包路径与大小。"""
    from app.core.config import get_settings

    settings = get_settings()
    out_dir = out_dir or settings.data_dir / "backups"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"backup-{stamp}.zip"
    pg_dump = _pg_bin("pg_dump")
    if pg_dump is None:
        raise RuntimeError("没有找到 pg_dump，无法备份数据库")
    uri, started = _database_uri()
    try:
        dump = out_dir / f"database-{stamp}.sql"
        # --clean --if-exists：恢复时先删后建，可以覆盖现有的库
        result = _run([str(pg_dump), "-d", uri, "-F", "p", "--clean", "--if-exists", "--no-owner", "-f", str(dump)])
        if result.returncode != 0:
            raise RuntimeError(f"数据库备份失败：{result.stderr[-400:]}")
        manifest = {"created_at": stamp, "version": _version(), "database": "database.sql", "files": list(DATA_FILES)}
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            archive.write(dump, "database.sql")
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=1))
            for name in DATA_FILES:
                source = settings.data_dir / name
                if not source.exists():
                    continue
                if source.is_file():
                    archive.write(source, name)
                else:
                    for path in source.rglob("*"):
                        if path.is_file():
                            archive.write(path, str(path.relative_to(settings.data_dir)).replace(os.sep, "/"))
    finally:
        if started:
            _stop_if_started(_data_dir())
        dump.unlink(missing_ok=True)
    return {"file_name": target.name, "path": str(target), "size": target.stat().st_size}


def restore_backup(archive: Path) -> dict:
    """从压缩包恢复。后端在跑时拒绝（会边写边覆盖）。"""
    from app.core.config import get_settings

    settings = get_settings()
    if port_in_use():
        raise RuntimeError("慧眼识标正在运行，请先执行 python scripts/stop.py 再恢复")
    psql = _pg_bin("psql")
    if psql is None:
        raise RuntimeError("没有找到 psql，无法恢复数据库")
    work = settings.data_dir / "backups" / f"restore-{time.strftime('%Y%m%d-%H%M%S')}"
    work.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as zf:
        zf.extractall(work)
    uri, started = _database_uri()
    try:
        result = _run([str(psql), "-d", uri, "-v", "ON_ERROR_STOP=1", "-f", str(work / "database.sql")])
        if result.returncode != 0:
            raise RuntimeError(f"数据库恢复失败：{result.stderr[-400:]}")
    finally:
        if started:
            _stop_if_started(_data_dir())
    restored = []
    for name in DATA_FILES:
        source = work / name
        if not source.exists():
            continue
        target = settings.data_dir / name
        if source.is_file():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        else:
            if target.exists():
                shutil.rmtree(target)
            shutil.copytree(source, target)
        restored.append(name)
    shutil.rmtree(work, ignore_errors=True)
    return {"database": True, "files": restored}


def _version() -> str:
    from app.core.config import VERSION

    return VERSION
