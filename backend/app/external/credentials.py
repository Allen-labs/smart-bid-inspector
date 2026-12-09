"""凭据库：加密存储、掩码显示、有效期、吊销。

硬规则（《通用性设计、要求智能分析与交互式补齐》5.3）：
- 原值只在提交的那一刻用一次，之后任何接口、日志、审查过程都不再出现；
- 库里只存密文与掩码，接口只回掩码；
- 凭据不进提示词、不作为工具参数；
- 吊销立即失效。
"""

from __future__ import annotations

import logging
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.external.clock import now_utc
from app.external.models import Credential
from app.security.secret import decrypt, encrypt, mask

log = logging.getLogger("inspector")

STATUS_ACTIVE = "active"
STATUS_EXPIRED = "expired"
STATUS_REVOKED = "revoked"
STATUS_LABEL = {"active": "有效", "expired": "已过期", "revoked": "已吊销"}

MIN_SECRET_LENGTH = 4


def status_of(credential: Credential, now: datetime | None = None) -> str:
    now = now or now_utc()
    if credential.revoked_at is not None:
        return STATUS_REVOKED
    if credential.expires_at is not None and credential.expires_at <= now:
        return STATUS_EXPIRED
    return STATUS_ACTIVE


def as_dict(credential: Credential, now: datetime | None = None) -> dict:
    """给接口用的形状：只有掩码、有效期、状态，没有原值。"""
    status = status_of(credential, now)
    return {
        "id": credential.id,
        "verifier_id": credential.verifier_id,
        "label": credential.label,
        "masked": credential.masked,
        "expires_at": credential.expires_at.isoformat() if credential.expires_at else None,
        "revoked_at": credential.revoked_at.isoformat() if credential.revoked_at else None,
        "status": status,
        "status_name": STATUS_LABEL[status],
        "created_by": credential.created_by,
        "created_at": credential.created_at.isoformat() if credential.created_at else None,
    }


async def create(
    session: AsyncSession,
    *,
    verifier_id: str,
    label: str,
    secret: str,
    expires_at: datetime | None = None,
    created_by: str | None = None,
    kind: str = "api_key",
    username: str | None = None,
) -> Credential:
    """新增一条凭据。同一核验源已有有效凭据时把旧的吊销：只留一份生效，免得不知道用的是哪条。

    kind=api_key 只填密钥；kind=account 填用户名 + 密码，密码存密文，用户名明文存（它不是密钥）。
    """
    plain = (secret or "").strip()
    if len(plain) < MIN_SECRET_LENGTH:
        raise ValueError("凭据太短，请检查是否粘贴完整")
    if kind not in ("api_key", "account"):
        raise ValueError("凭据类型只能是 API 密钥或账号密码")
    account = (username or "").strip()[:200] or None
    if kind == "account" and not account:
        raise ValueError("账号密码型凭据要填用户名")
    now = now_utc()
    for old in (
        await session.execute(
            select(Credential).where(
                Credential.verifier_id == verifier_id,
                Credential.revoked_at.is_(None),
            )
        )
    ).scalars():
        old.revoked_at = now
    credential = Credential(
        verifier_id=verifier_id,
        label=label.strip()[:200] or "未命名凭据",
        kind=kind,
        username=account,
        secret_enc=encrypt(plain),
        masked=mask(plain),
        expires_at=expires_at,
        created_by=created_by,
    )
    session.add(credential)
    await session.flush()
    return credential


async def list_for(session: AsyncSession, verifier_id: str | None = None) -> list[Credential]:
    stmt = select(Credential).order_by(Credential.created_at.desc())
    if verifier_id:
        stmt = stmt.where(Credential.verifier_id == verifier_id)
    return list((await session.execute(stmt)).scalars())


async def active_for(session: AsyncSession, verifier_id: str, now: datetime | None = None) -> Credential | None:
    """当前生效的凭据：没吊销、没过期。"""
    now = now or now_utc()
    rows = list(
        (
            await session.execute(
                select(Credential)
                .where(Credential.verifier_id == verifier_id, Credential.revoked_at.is_(None))
                .order_by(Credential.created_at.desc())
            )
        ).scalars()
    )
    for row in rows:
        if row.expires_at is None or row.expires_at > now:
            return row
    return None


async def revoke(session: AsyncSession, credential_id: str, now: datetime | None = None) -> Credential | None:
    credential = await session.get(Credential, credential_id)
    if credential is None:
        return None
    if credential.revoked_at is None:
        credential.revoked_at = now or now_utc()
        await session.flush()
    return credential


def secret_of(credential: Credential) -> str | None:
    """取原值，只给适配器发请求用。解不开（换了主密钥）时返回 None，不抛错。"""
    try:
        return decrypt(credential.secret_enc)
    except ValueError as exc:
        log.warning("凭据解不开 verifier=%s：%s", credential.verifier_id, exc)
        return None
