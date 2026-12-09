"""统一通知入口：notify(event, payload)。

业务层只调用 notify，不关心渠道。护栏（《项目管理、用户管理与外部接入》3.6）：
- 脱敏：正文只放对象名称与链接，不放敏感原文；密钥类字段一律不进通知；
- 留痕：每次发送记审计，失败也记；
- 限频：同一事件对同一人在限频窗口内不重复推送；
- 回落：站内通知先落库，外部渠道失败时站内那条仍在，不会悄悄丢；
- 渠道配置里的密钥用主密钥加密，接口只回掩码。
"""

from __future__ import annotations

import asyncio
import json
import logging
import smtplib
from datetime import datetime, timedelta
from email.message import EmailMessage

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.external import network
from app.external.audit import record
from app.external.clock import now_utc
from app.external.models import NET_OFFLINE, Notification, NotificationChannel
from app.security.secret import decrypt, encrypt, mask

log = logging.getLogger("inspector")

# 契约 §3.8 的事件名
EVENTS = (
    "run.finished",
    "verification.blocked",
    "refresh.failed",
    "approval.requested",
    "approval.decided",
    "knowledge.review_requested",
    "backup.done",
)
EVENT_LABEL = {
    "run.finished": "审查完成",
    "verification.blocked": "核验受阻",
    "refresh.failed": "刷新失败",
    "approval.requested": "有待确认的申请",
    "approval.decided": "申请已处理",
    "knowledge.review_requested": "有待审条目",
    "backup.done": "备份完成",
}

KIND_IN_APP = "in_app"
KIND_WEBHOOK = "webhook"
KIND_EMAIL = "email"
KIND_BOT = "bot"
KIND_LABEL = {KIND_IN_APP: "站内", KIND_WEBHOOK: "Webhook", KIND_EMAIL: "邮件", KIND_BOT: "群机器人"}

RATE_WINDOW_MINUTES = 10  # 同一事件对同一人 10 分钟内不重复推送
MAX_BODY_LENGTH = 500
SEND_TIMEOUT_SECONDS = 8.0

# 通知里绝不能出现的字段名（按子串判断）
SENSITIVE_KEYS = ("secret", "token", "password", "api_key", "apikey", "credential", "authorization", "cookie")
# 渠道配置里可以明文回显的字段；其余一律掩码
CONFIG_PLAIN_KEYS = ("host", "port", "username", "from_addr", "to_addrs", "use_tls", "provider", "channel", "enabled")


def _is_sensitive(key: str) -> bool:
    lowered = str(key).lower()
    return any(item in lowered for item in SENSITIVE_KEYS)


def _sanitize(text: str) -> str:
    """正文脱敏：先过平台组的脱敏函数（没交付就跳过），再截断。"""
    body = (text or "").strip()
    try:
        from app.security.redaction import mask_text

        body = mask_text(body)
    except ImportError:
        pass
    except Exception as exc:  # noqa: BLE001 - 脱敏失败不能拦住通知，只记日志
        log.warning("通知正文脱敏失败：%s %s", type(exc).__name__, exc)
    return body[:MAX_BODY_LENGTH]


def _clean_payload(payload: dict) -> dict:
    """丢掉密钥类字段：通知里只放对象名称与链接。"""
    return {str(key): value for key, value in (payload or {}).items() if not _is_sensitive(str(key))}


# ---------- 渠道 ----------


async def ensure_defaults(session: AsyncSession) -> None:
    """站内渠道必须存在且不可关闭：没有它，外部渠道失败就没有回落。

    外部渠道（群机器人 / Webhook / 邮件）也预建好，默认停用、配置为空：
    管理员在配置页填上地址或 SMTP 再打开开关即可，不用自己先“新建一张空渠道”。
    """
    rows = {
        row.kind: row
        for row in (await session.execute(select(NotificationChannel))).scalars()
    }
    if KIND_IN_APP not in rows:
        session.add(NotificationChannel(kind=KIND_IN_APP, name="站内通知", config_enc="", enabled=True))
        await session.flush()
    for kind, name in (
        (KIND_BOT, "群机器人（飞书 / 企业微信 / 钉钉）"),
        (KIND_WEBHOOK, "Webhook"),
        (KIND_EMAIL, "邮件 SMTP"),
    ):
        if kind in rows:
            continue
        session.add(NotificationChannel(kind=kind, name=name, config_enc="", enabled=False))
        await session.flush()


def _config_of(channel: NotificationChannel) -> dict:
    if not channel.config_enc:
        return {}
    try:
        value = json.loads(decrypt(channel.config_enc))
    except (ValueError, json.JSONDecodeError) as exc:
        log.warning("通知渠道配置解不开 channel=%s：%s", channel.id, exc)
        return {}
    return value if isinstance(value, dict) else {}


def masked_config(channel: NotificationChannel) -> dict:
    """给接口看的配置：明文字段原样，密钥类字段只回掩码。"""
    config = _config_of(channel)
    out: dict = {}
    for key, value in config.items():
        if str(key).lower() in CONFIG_PLAIN_KEYS:
            out[key] = value
        else:
            out[key] = mask(str(value)) if value not in (None, "") else ""
    return out


def as_dict(channel: NotificationChannel) -> dict:
    return {
        "id": channel.id,
        "kind": channel.kind,
        "kind_name": KIND_LABEL.get(channel.kind, channel.kind),
        "name": channel.name,
        "enabled": channel.enabled,
        "config": masked_config(channel),
        "closable": channel.kind != KIND_IN_APP,
    }


async def list_channels(session: AsyncSession) -> list[NotificationChannel]:
    await ensure_defaults(session)
    rows = list((await session.execute(select(NotificationChannel))).scalars())
    # 站内永远排第一（它是兜底），其余按固定顺序，避免每次请求顺序乱跳
    weight = {KIND_IN_APP: 0, KIND_BOT: 1, KIND_WEBHOOK: 2, KIND_EMAIL: 3}
    rows.sort(key=lambda row: (weight.get(row.kind, 9), row.name))
    return rows


async def update_channel(
    session: AsyncSession,
    channel_id: str,
    *,
    enabled: bool | None,
    config: dict | None,
    user,
) -> NotificationChannel:
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise KeyError(channel_id)
    if channel.kind == KIND_IN_APP and enabled is False:
        raise ValueError("站内通知不能关闭：外部渠道失败时要靠它回落")
    before = {"enabled": channel.enabled, "config": masked_config(channel)}
    if enabled is not None:
        channel.enabled = bool(enabled)
    if config is not None:
        channel.config_enc = encrypt(json.dumps(config, ensure_ascii=False))
    await session.flush()
    await record(
        session,
        user,
        "notification.channel",
        "notification_channel",
        channel.id,
        before,
        {"enabled": channel.enabled, "config": masked_config(channel)},
    )
    return channel


# ---------- 站内通知 ----------


async def list_notifications(
    session: AsyncSession,
    *,
    user_id: str | None,
    unread_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """当前用户的站内通知；user_id 留空的行是全员可见的。"""
    stmt = select(Notification)
    if user_id:
        stmt = stmt.where((Notification.user_id == user_id) | (Notification.user_id.is_(None)))
    if unread_only:
        stmt = stmt.where(Notification.read_at.is_(None))
    total = (await session.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = list(
        (
            await session.execute(
                stmt.order_by(Notification.created_at.desc()).offset((page - 1) * page_size).limit(page_size)
            )
        ).scalars()
    )
    return {
        "items": [
            {
                "id": row.id,
                "event": row.event,
                "event_name": EVENT_LABEL.get(row.event, row.event),
                "title": row.title,
                "body": row.body,
                "link": row.link,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "read_at": row.read_at.isoformat() if row.read_at else None,
            }
            for row in rows
        ],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


async def mark_read(
    session: AsyncSession,
    *,
    user_id: str | None,
    ids: list[str] | None,
    everything: bool,
    now: datetime | None = None,
) -> int:
    now = now or now_utc()
    stmt = select(Notification).where(Notification.read_at.is_(None))
    if user_id:
        stmt = stmt.where((Notification.user_id == user_id) | (Notification.user_id.is_(None)))
    if not everything:
        if not ids:
            return 0
        stmt = stmt.where(Notification.id.in_(ids))
    rows = list((await session.execute(stmt)).scalars())
    for row in rows:
        row.read_at = now
    await session.flush()
    return len(rows)


# ---------- 发送 ----------


async def _recipients(session: AsyncSession, payload: dict, user_ids: list[str] | None) -> list[str | None]:
    if user_ids:
        return [str(item) for item in user_ids]
    if payload.get("user_ids"):
        return [str(item) for item in payload["user_ids"]]
    project_id = payload.get("project_id")
    if project_id:
        from app.models import Project

        project = await session.get(Project, str(project_id))
        if project is not None and project.owner_id:
            return [project.owner_id]
    return [None]  # 全员可见


async def _recently_sent(
    session: AsyncSession, event: str, link: str, user_id: str | None, now: datetime
) -> bool:
    since = now - timedelta(minutes=RATE_WINDOW_MINUTES)
    stmt = select(func.count()).select_from(Notification).where(
        Notification.event == event,
        Notification.link == link,
        Notification.created_at >= since,
    )
    if user_id is None:
        stmt = stmt.where(Notification.user_id.is_(None))
    else:
        stmt = stmt.where(Notification.user_id == user_id)
    return bool((await session.execute(stmt)).scalar_one())


async def _send_webhook(config: dict, title: str, body: str, link: str) -> None:
    url = str(config.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("渠道配置里没有可用的地址")
    async with httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS, trust_env=False) as client:
        response = await client.post(url, json={"title": title, "body": body, "link": link})
    if response.status_code >= 300:
        raise ValueError(f"渠道返回 {response.status_code}")


async def _send_bot(config: dict, title: str, body: str, link: str) -> None:
    """群机器人：飞书、企业微信、钉钉的文本消息形状各不相同，按配置里的 provider 选。"""
    url = str(config.get("url") or "").strip()
    if not url.startswith(("http://", "https://")):
        raise ValueError("渠道配置里没有可用的地址")
    provider = str(config.get("provider") or "wecom").lower()
    text = f"{title}\n{body}\n{link}".strip()
    if provider == "feishu":
        payload = {"msg_type": "text", "content": {"text": text}}
    elif provider == "dingtalk":
        payload = {"msgtype": "text", "text": {"content": text}}
    else:
        payload = {"msgtype": "text", "text": {"content": text}}
    async with httpx.AsyncClient(timeout=SEND_TIMEOUT_SECONDS, trust_env=False) as client:
        response = await client.post(url, json=payload)
    if response.status_code >= 300:
        raise ValueError(f"渠道返回 {response.status_code}")


def _smtp_send(config: dict, title: str, body: str, link: str) -> None:
    host = str(config.get("host") or "").strip()
    recipients = config.get("to_addrs") or []
    if isinstance(recipients, str):
        recipients = [item.strip() for item in recipients.split(",") if item.strip()]
    if not host or not recipients:
        raise ValueError("邮件渠道缺少服务器地址或收件人")
    message = EmailMessage()
    message["Subject"] = title
    message["From"] = str(config.get("from_addr") or config.get("username") or "inspector@localhost")
    message["To"] = ", ".join(recipients)
    message.set_content(f"{body}\n\n{link}".strip())
    port = int(config.get("port") or 25)
    with smtplib.SMTP(host, port, timeout=SEND_TIMEOUT_SECONDS) as smtp:
        if config.get("use_tls"):
            smtp.starttls()
        username, password = config.get("username"), config.get("password")
        if username and password:
            smtp.login(str(username), str(password))
        smtp.send_message(message)


async def _deliver(channel: NotificationChannel, title: str, body: str, link: str) -> None:
    config = _config_of(channel)
    if channel.kind == KIND_WEBHOOK:
        await _send_webhook(config, title, body, link)
    elif channel.kind == KIND_BOT:
        await _send_bot(config, title, body, link)
    elif channel.kind == KIND_EMAIL:
        await asyncio.to_thread(_smtp_send, config, title, body, link)
    else:
        raise ValueError("站内通知不需要外部发送")


async def notify(
    event: str,
    payload: dict,
    *,
    session: AsyncSession | None = None,
    user_ids: list[str] | None = None,
    user=None,
    now: datetime | None = None,
) -> dict:
    """发一条通知。返回 {event, in_app, sent, failed, skipped}。

    站内通知先落库，再按渠道外发；任何渠道失败都不影响站内那条。
    """
    now = now or now_utc()
    if event not in EVENTS:
        log.warning("通知事件名不在契约清单里：%s", event)
    clean = _clean_payload(payload)
    title = _sanitize(str(clean.get("title") or EVENT_LABEL.get(event, event)))[:200]
    body = _sanitize(str(clean.get("body") or ""))
    link = str(clean.get("link") or "")[:300]

    async def _run(active: AsyncSession) -> dict:
        await ensure_defaults(active)
        recipients = await _recipients(active, clean, user_ids)
        created = 0
        for recipient in recipients:
            if await _recently_sent(active, event, link, recipient, now):
                continue
            active.add(
                Notification(
                    user_id=recipient,
                    event=event,
                    title=title,
                    body=body,
                    link=link,
                    created_at=now,
                )
            )
            created += 1
        await active.flush()

        sent: list[str] = []
        failed: list[dict] = []
        skipped: list[dict] = []
        policy = await network.global_policy(active)
        channels = await list_channels(active)
        for channel in channels:
            if channel.kind == KIND_IN_APP:
                continue
            if not channel.enabled:
                skipped.append({"id": channel.id, "kind": channel.kind, "reason": "渠道已停用"})
                continue
            if policy.mode == NET_OFFLINE:
                # 离线项目不外发：项目名称也不该出本机
                skipped.append({"id": channel.id, "kind": channel.kind, "reason": "联网策略为离线，只发站内通知"})
                continue
            try:
                await _deliver(channel, title, body, link)
            except Exception as exc:  # noqa: BLE001 - 渠道失败回落站内，记审计
                log.warning("通知渠道发送失败 channel=%s：%s %s", channel.id, type(exc).__name__, exc)
                failed.append({"id": channel.id, "kind": channel.kind, "error": type(exc).__name__})
                await record(
                    active,
                    user,
                    "notification.send",
                    "notification_channel",
                    channel.id,
                    None,
                    {"event": event, "channel": channel.kind},
                    "failed",
                )
                continue
            sent.append(channel.id)
            await record(
                active,
                user,
                "notification.send",
                "notification_channel",
                channel.id,
                None,
                {"event": event, "channel": channel.kind},
                "success",
            )
        return {"event": event, "in_app": created, "sent": sent, "failed": failed, "skipped": skipped}

    if session is not None:
        return await _run(session)
    factory = db.session_factory()
    async with factory() as own:
        result = await _run(own)
        await own.commit()
        return result


async def send_test(session: AsyncSession, channel_id: str, user=None) -> dict:
    """测试发送：只发一次，不受限频影响，内容固定。"""
    channel = await session.get(NotificationChannel, channel_id)
    if channel is None:
        raise KeyError(channel_id)
    title = "通知渠道测试"
    body = "这是一条测试通知，用来确认渠道配置是否可用。"
    link = "/admin/notifications"
    if channel.kind == KIND_IN_APP:
        # 站内渠道不会失败，也不该伪造一条业务事件出来
        return {"ok": True, "kind": channel.kind, "message": "站内通知始终可用，无需测试发送"}
    try:
        await _deliver(channel, title, body, link)
    except Exception as exc:  # noqa: BLE001 - 测试发送失败要如实告诉配置人
        await record(
            session, user, "notification.test", "notification_channel", channel.id, None, None, "failed"
        )
        return {"ok": False, "kind": channel.kind, "message": f"发送失败：{type(exc).__name__}"}
    await record(session, user, "notification.test", "notification_channel", channel.id, None, None, "success")
    return {"ok": True, "kind": channel.kind, "message": "测试通知已发送"}
