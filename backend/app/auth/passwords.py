"""密码加盐哈希。

用 scrypt：它除了算力还吃内存，显卡与专用芯片批量猜密码的收益远低于 PBKDF2。
参数取 OpenSSL 与 OWASP 都认可的组合（N=2^14、r=8、p=1），单次约 50 毫秒：
本机登录不卡，暴力猜解每秒只能试二十来个。

库里的格式是 `scrypt$N$r$p$盐(base64)$哈希(base64)`：参数随哈希一起存，
以后要提高强度时改常量即可，老用户下次改密码时自动升到新参数。
明文密码不写日志、不写审计、不出现在任何响应里。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets

ALGORITHM = "scrypt"
# CPU/内存开销：N 是迭代次数的 2 的幂，r 是块大小，p 是并行度；三个数一起决定一次哈希要多少内存与时间
SCRYPT_N = 1 << 14
SCRYPT_R = 8
SCRYPT_P = 1
DKLEN = 32  # 输出的哈希长度（字节）
SALT_BYTES = 16  # 每个账号一份随机盐，相同密码也不会撞出相同的哈希
# scrypt 的内存需求约 128 * N * r 字节，这里约 16 MB；显式给上限，免得被 OpenSSL 的默认值卡住
MAXMEM = 64 * 1024 * 1024

MIN_PASSWORD_LENGTH = 10

# 公网服务的最低要求：长度之外再看字符种类。
# 只卡长度不够——"1234567890""aaaaaaaaaa" 这类在弱口令表里排最前，
# 攻击者一次字典就试到了；要求至少两类字符能把这类整片排除。
MIN_PASSWORD_CLASSES = 2

# 常见弱口令与站点相关的词：出现在密码里就直接拒绝。
# 这张表不求全（完整字典是攻击者的事），只挡住最常见的自选密码。
WEAK_PASSWORD_PARTS = (
    "123456",
    "123123",
    "111111",
    "000000",
    "888888",
    "666666",
    "password",
    "passwd",
    "qwerty",
    "abc123",
    "admin",
    "letmein",
    "welcome",
    "iloveyou",
    "inspector",
    "bidinspector",
    "demo",
)


def password_class_count(password: str) -> int:
    """密码里用到了几类字符：小写、大写、数字、符号。"""
    classes = 0
    if any(ch.islower() for ch in password):
        classes += 1
    if any(ch.isupper() for ch in password):
        classes += 1
    if any(ch.isdigit() for ch in password):
        classes += 1
    if any(not ch.isalnum() for ch in password):
        classes += 1
    return classes


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P, dklen=DKLEN, maxmem=MAXMEM
    )
    return "$".join(
        [
            ALGORITHM,
            str(SCRYPT_N),
            str(SCRYPT_R),
            str(SCRYPT_P),
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        ]
    )


def verify_password(password: str, stored: str) -> bool:
    """核对密码。格式不对、算法不认识都按“不匹配”处理，不抛异常。"""
    try:
        algorithm, n, r, p, salt_b64, digest_b64 = stored.split("$")
        if algorithm != ALGORITHM:
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected), maxmem=MAXMEM
        )
    except (ValueError, TypeError, AttributeError):
        return False
    # 定长比较：按字节逐个比完才返回，耗时与密码对不对无关
    return hmac.compare_digest(actual, expected)


def password_problem(password: str) -> str | None:
    """密码不合规时返回一句给人看的原因，合规则返回 None。"""
    if not password or len(password) < MIN_PASSWORD_LENGTH:
        return f"密码至少 {MIN_PASSWORD_LENGTH} 位"
    if password_class_count(password) < MIN_PASSWORD_CLASSES:
        return "密码要同时包含至少两类字符（小写字母、大写字母、数字、符号）"
    lowered = password.lower()
    if any(part in lowered for part in WEAK_PASSWORD_PARTS):
        return "这个密码包含常见弱口令片段，换一个"
    if len(set(password)) <= 3:
        return "密码重复字符过多，换一个"
    return None
