"""外部数据的表：核验源配置、凭据、一键核验任务与事实、待补充事项、自动更新、通知、联网策略。

表名与列名与《接口与数据契约》一致，也与 migrations/030_external_data.sql 对齐：
全新的库由 Base.metadata.create_all 建表，已有的库由迁移补齐列。

凭据的硬规则：库里只存密文与掩码（secret_enc / masked），任何响应都不含原值。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

# 与主表共用同一个 Base：外键要能解析到 projects 表，metadata.create_all 才会一起建
from app.models import Base, new_id, utcnow

__all__ = [
    "Base",
    "MODE_DEMO",
    "MODE_LIVE",
    "MODE_MANUAL",
    "MODE_OFF",
    "MODE_SNAPSHOT",
    "MODES",
    "LEVEL_CACHE",
    "LEVEL_LABEL",
    "LEVEL_LIVE",
    "LEVEL_MANUAL",
    "LEVEL_SNAPSHOT",
    "LEVEL_UNVERIFIED",
    "NET_MODES",
    "NET_OFFLINE",
    "NET_ONLINE",
    "NET_RANK",
    "NET_RESTRICTED",
    "GLOBAL_POLICY_ID",
    "AssistanceRequest",
    "Credential",
    "ExternalFact",
    "NetworkPolicy",
    "Notification",
    "NotificationChannel",
    "RefreshPlan",
    "RefreshRun",
    "VerificationJob",
    "VerifierConfig",
]


# ---------- 核验源：取数方式 ----------
MODE_OFF = "off"
MODE_LIVE = "live"
MODE_SNAPSHOT = "snapshot"
MODE_DEMO = "demo"
MODE_MANUAL = "manual"
MODES = (MODE_OFF, MODE_LIVE, MODE_SNAPSHOT, MODE_DEMO, MODE_MANUAL)

# ---------- 外部事实的可信程度 ----------
LEVEL_LIVE = "live"
LEVEL_SNAPSHOT = "snapshot"
LEVEL_CACHE = "cache"
LEVEL_MANUAL = "manual"
LEVEL_UNVERIFIED = "unverified"
LEVEL_LABEL = {
    LEVEL_LIVE: "实时",
    LEVEL_SNAPSHOT: "快照",
    LEVEL_CACHE: "缓存",
    LEVEL_MANUAL: "人工",
    LEVEL_UNVERIFIED: "未核",
}

# ---------- 联网策略：越靠后越宽 ----------
NET_OFFLINE = "offline"
NET_RESTRICTED = "restricted"
NET_ONLINE = "online"
NET_MODES = (NET_OFFLINE, NET_RESTRICTED, NET_ONLINE)
NET_RANK = {NET_OFFLINE: 0, NET_RESTRICTED: 1, NET_ONLINE: 2}
GLOBAL_POLICY_ID = "global"


class VerifierConfig(Base):
    """核验源的运行配置：注册表（config/verifiers.yaml）给默认值，这里存改过的值。"""

    __tablename__ = "verifier_configs"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # 核验源代码
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    mode: Mapped[str] = mapped_column(String(20), default=MODE_OFF)
    refresh_interval_days: Mapped[int] = mapped_column(Integer, default=30)
    column_map: Mapped[dict] = mapped_column(JSON, default=dict)
    # 接口地址：留空用注册表里的官方地址；换代理或网关头时填这里
    base_url: Mapped[str | None] = mapped_column(String(500))
    updated_by: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Credential(Base):
    """核验源凭据：只存密文与掩码，原值提交后不可再读取，只能覆盖或吊销。

    kind=api_key 时只有一个密钥；kind=account 时用户名明文存（它不是密钥），secret_enc 存密码。
    """

    __tablename__ = "credentials"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    verifier_id: Mapped[str] = mapped_column(String(64), index=True)
    label: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="api_key")
    username: Mapped[str | None] = mapped_column(String(200))
    secret_enc: Mapped[str] = mapped_column(Text)  # 密文，不进日志、不进响应
    masked: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VerificationJob(Base):
    """一键核验的一次任务：对选中的投标人跑选中的核验源，逐条写外部事实。"""

    __tablename__ = "verification_jobs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    total: Mapped[int] = mapped_column(Integer, default=0)
    done: Mapped[int] = mapped_column(Integer, default=0)
    dry_run: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(50))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    results: Mapped[list] = mapped_column(JSON, default=list)


class ExternalFact(Base):
    """一条外部事实：某项目的某家投标人，在某个核验源上查到什么、什么时候查的、可信到什么程度。"""

    __tablename__ = "external_facts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    bidder_id: Mapped[str] = mapped_column(String(32), index=True)
    verifier_id: Mapped[str] = mapped_column(String(64), index=True)
    level: Mapped[str] = mapped_column(String(20), default=LEVEL_UNVERIFIED)
    source: Mapped[str] = mapped_column(String(300), default="")
    queried_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    data_as_of: Mapped[str | None] = mapped_column(String(40))
    facts: Mapped[dict] = mapped_column(JSON, default=dict)
    blocked_reason: Mapped[str | None] = mapped_column(String(40))
    job_id: Mapped[str | None] = mapped_column(String(32), index=True)


class AssistanceRequest(Base):
    """待补充事项：某条取数被卡住（缺凭据、缺材料、要人确认），需要谁补什么。"""

    __tablename__ = "assistance_requests"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="blocked")
    reason_code: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(300))
    impact: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(20), default="open")
    assignee: Mapped[str | None] = mapped_column(String(50))
    resolution: Mapped[str] = mapped_column(Text, default="")
    detail: Mapped[str] = mapped_column(Text, default="")
    what_is_needed: Mapped[str] = mapped_column(Text, default="")
    alternatives: Mapped[list] = mapped_column(JSON, default=list)
    blocked_item: Mapped[str] = mapped_column(String(200), default="")
    verifier_id: Mapped[str | None] = mapped_column(String(64), index=True)
    subjects: Mapped[list] = mapped_column(JSON, default=list)
    secret_ref: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshPlan(Base):
    """自动更新计划：某个核验源多久刷新一次。没有定时器，run 是手动立即刷新。"""

    __tablename__ = "refresh_plans"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    verifier_id: Mapped[str] = mapped_column(String(64), index=True)
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    interval_days: Mapped[int] = mapped_column(Integer, default=7)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefreshRun(Base):
    """一次刷新执行：跑了什么、拿到多少、失败原因。"""

    __tablename__ = "refresh_runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    plan_id: Mapped[str] = mapped_column(ForeignKey("refresh_plans.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="running")
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)


class NotificationChannel(Base):
    """通知渠道：站内、邮件、Webhook。配置里的密钥类字段以密文存，响应只回掩码。"""

    __tablename__ = "notification_channels"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    config_enc: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)


class Notification(Base):
    """站内通知：user_id 为空表示全员可见。"""

    __tablename__ = "notifications"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(String(32), index=True)
    event: Mapped[str] = mapped_column(String(60), index=True)
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class NetworkPolicy(Base):
    """联网策略：全局一条（id=global），项目可以更严但不能更宽。"""

    __tablename__ = "network_policies"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scope: Mapped[str] = mapped_column(String(20), default="global")
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    mode: Mapped[str] = mapped_column(String(20), default=NET_RESTRICTED)
    updated_by: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
