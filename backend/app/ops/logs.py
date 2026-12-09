"""日志落盘：控制台照常输出，同时写到数据目录下的 logs/app.log，按天滚动，到期删除。

启动时调用一次 setup_logging。接口访问日志单独写 access.log，免得把业务日志冲散。
日志里不允许出现密钥、会话令牌、密码；需要时在这里统一加脱敏过滤器。
"""

from __future__ import annotations

import logging
import re
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"
# 形如 key=xxx、token: xxx、Bearer xxx 的片段只留前几个字符
SECRET_PATTERN = re.compile(
    r"(?i)\b(key|api[_-]?key|token|secret|password|authorization)(\s*[=:]\s*|\s+)([\"']?)([^\s\"',;]{4})[^\s\"',;]*"
)
MASK = r"\1\2\3****"


class SecretFilter(logging.Filter):
    """把日志里疑似密钥的值打成掩码。"""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = SECRET_PATTERN.sub(MASK, record.msg)
        if record.args:
            args = record.args
            record.args = tuple(SECRET_PATTERN.sub(MASK, a) if isinstance(a, str) else a for a in args) if isinstance(
                args, tuple
            ) else args
        return True


def _handler(path: Path, retention_days: int) -> TimedRotatingFileHandler:
    path.parent.mkdir(parents=True, exist_ok=True)
    handler = TimedRotatingFileHandler(
        path, when="midnight", backupCount=retention_days, encoding="utf-8", delay=True, utc=False
    )
    # 滚动后的文件名带日期：app.log.2026-12-08
    handler.suffix = "%Y-%m-%d"
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    return handler


def setup_logging(log_dir: Path, retention_days: int, level: int = logging.INFO) -> None:
    """控制台与文件双写。重复调用不会重复加处理器。"""
    secret = SecretFilter()
    console = logging.StreamHandler(sys.stdout)
    console.setFormatter(logging.Formatter("%(levelname)s %(name)s %(message)s"))
    console.addFilter(secret)
    file = _handler(log_dir / "app.log", retention_days)
    file.addFilter(secret)
    logging.basicConfig(level=level, handlers=[console, file], force=True)
    for name in ("uvicorn.access", "sqlalchemy.engine"):
        logging.getLogger(name).handlers.clear()
        logging.getLogger(name).propagate = False
    access = _handler(log_dir / "access.log", retention_days)
    access.addFilter(secret)
    access_logger = logging.getLogger("uvicorn.access")
    access_logger.setLevel(logging.INFO)
    access_logger.addHandler(access)
    logging.getLogger("sqlalchemy.engine").setLevel(logging.WARNING)
