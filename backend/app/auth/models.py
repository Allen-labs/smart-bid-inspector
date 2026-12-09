"""平台组的表：用户、角色、权限、会话、项目成员、复核申请、进程内状态、一次性下载凭证。

审计表在 app/audit/models.py。表名与列名必须与 backend/migrations/010 至 019 里的 SQL 一致：
迁移负责把已有的库补齐，建表语句（Base.metadata.create_all）只管全新的库。

users.role、approvals.requested_by、audit_logs.user_id 都不设外键：
用户只停用不删除，审计与申请记录要能独立留存，不能因为用户行没了就跟着消失。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, new_id, utcnow


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    # 只存加盐哈希，格式见 app/auth/passwords.py；明文密码不进库、不进日志
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(32), index=True)  # 角色代码，见 app/auth/permissions.py
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(String(32))
    # 演示账号：登录页要列出它们方便点选。样例组创建演示账号时传 demo=True
    demo: Mapped[bool] = mapped_column(Boolean, default=False)


class Role(Base):
    __tablename__ = "roles"

    code: Mapped[str] = mapped_column(String(32), primary_key=True)  # owner、operator……
    name: Mapped[str] = mapped_column(String(50))  # 中文名，界面直接显示
    description: Mapped[str] = mapped_column(String(200), default="")
    built_in: Mapped[bool] = mapped_column(Boolean, default=True)  # 内置角色不可删除


class RolePermission(Base):
    __tablename__ = "role_permissions"

    role_code: Mapped[str] = mapped_column(
        String(32), ForeignKey("roles.code", ondelete="CASCADE"), primary_key=True
    )
    permission: Mapped[str] = mapped_column(String(64), primary_key=True)


class Session(Base):
    """登录会话。Cookie 里是随机令牌，库里只存它的哈希：库被读走也换不出可用的 Cookie。"""

    __tablename__ = "sessions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(300))


class ProjectMember(Base):
    """项目成员：经办人与复核人只能看自己是成员的项目。role_in_project 取 owner、member、reviewer。"""

    __tablename__ = "project_members"

    project_id: Mapped[str] = mapped_column(
        String(32), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[str] = mapped_column(String(32), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_in_project: Mapped[str] = mapped_column(String(20), default="member")


class Approval(Base):
    """双人复核申请：第二人确认后才生效。status 取 pending、approved、rejected、applied。"""

    __tablename__ = "approvals"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    action_type: Mapped[str] = mapped_column(String(30), index=True)  # regrade、export_raw、rule_change、network_relax
    object_type: Mapped[str] = mapped_column(String(30))
    object_id: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    requested_by: Mapped[str] = mapped_column(String(32))
    decided_by: Mapped[str | None] = mapped_column(String(32))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AppState(Base):
    """原来放在进程里的状态：登录限速、核验源限流窗口与缓存、取消标记。重启后不丢。"""

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(120), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # 契约 §4.1 只列了主要字段；带过期时间的状态（限速窗口、缓存）需要它才能在重启后自己失效
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ExportToken(Base):
    """未脱敏导出的一次性下载凭证：第二人确认后签发，10 分钟内有效，用一次即作废。"""

    __tablename__ = "export_tokens"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)  # 凭证本身就是编号
    run_id: Mapped[str] = mapped_column(String(32), ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[str] = mapped_column(String(32))
    approval_id: Mapped[str | None] = mapped_column(String(32))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# 复合索引：按项目查成员、按运行查凭证是高频查询
Index("ix_project_members_user_id", ProjectMember.user_id)
Index("ix_export_tokens_run_user", ExportToken.run_id, ExportToken.user_id)

__all__ = [
    "AppState",
    "Approval",
    "ExportToken",
    "ProjectMember",
    "Role",
    "RolePermission",
    "Session",
    "User",
]
