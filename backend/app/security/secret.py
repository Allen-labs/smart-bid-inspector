"""主密钥与对称加密：会话 Cookie 的签名、外部数据凭据的加密存储都用这里。

主密钥只来自环境变量 INSPECTOR_SECRET_KEY；没有配置时首次启动自动生成一份，
写在数据目录下的 secret.key（不进版本管理、不进备份压缩包以外的任何地方）。
丢了这份文件，已加密的凭据就解不开——所以备份脚本要把它一起备份。
"""

from __future__ import annotations

import base64
import hashlib
import logging
import os
import secrets
from functools import lru_cache
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import get_settings

log = logging.getLogger("inspector")


def _secret_file() -> Path:
    return get_settings().data_dir / "secret.key"


def _load_or_create_key() -> bytes:
    configured = get_settings().secret_key
    if configured:
        return configured.encode("utf-8")
    path = _secret_file()
    if path.exists():
        return path.read_text(encoding="utf-8").strip().encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    key = secrets.token_urlsafe(48)
    path.write_text(key, encoding="utf-8")
    try:
        os.chmod(path, 0o600)
    except OSError:  # Windows 上权限模型不同，尽力而为
        pass
    log.info("已自动生成主密钥文件：%s", path)
    return key.encode("utf-8")


@lru_cache
def _fernet() -> Fernet:
    raw = _load_or_create_key()
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw).digest()))


def encrypt(plain: str) -> str:
    """加密一段文本，返回可入库的字符串（带完整性校验）。"""
    return _fernet().encrypt(plain.encode("utf-8")).decode("ascii")


def decrypt(token: str) -> str:
    """解密；密文被改动或换了主密钥时抛 ValueError。"""
    try:
        return _fernet().decrypt(token.encode("ascii")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("密文无法解开：主密钥可能已更换") from exc


def mask(plain: str, keep: int = 4) -> str:
    """给人看的掩码：只留末尾几位，如 ****abcd。"""
    if len(plain) <= keep:
        return "*" * len(plain)
    return "*" * 8 + plain[-keep:]
