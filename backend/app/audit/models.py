"""审计表。平台组负责（迁移 014）。

只追加写，不修改不删除：不设外键，用户与项目被删后记录仍然留着。
before 与 after 在写入前已经脱敏（见 app/audit/service.py），不存凭据、原文摘录。
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import JSON, DateTime, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, utcnow


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    user_id: Mapped[str | None] = mapped_column(String(32), index=True)
    username: Mapped[str | None] = mapped_column(String(64))  # 用户被删后仍看得出是谁
    action: Mapped[str] = mapped_column(String(60), index=True)  # 小写下划线，如 finding.review
    object_type: Mapped[str | None] = mapped_column(String(30), index=True)
    object_id: Mapped[str | None] = mapped_column(String(32), index=True)
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    result: Mapped[str] = mapped_column(String(20), default="success")  # success | denied | failed
    ip: Mapped[str | None] = mapped_column(String(64))
