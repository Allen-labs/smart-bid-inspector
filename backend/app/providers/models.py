"""外部数据源的库表与配置条目。

VerificationTask 是一张独立表：人工核验任务与存证。它挂在 projects 上，项目删除时一并删除。
表结构与 app/models.py 里的表一样由 Base.metadata 统一建表；registry.ensure_schema() 另有幂等建表，
给已经在运行、还没重启过的后端进程补表用。
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, new_id, utcnow

STATUS_PENDING = "pending"  # 待核验
STATUS_VERIFIED = "verified"  # 已核验，有结论
STATUS_UNABLE = "unable"  # 无法核验（官方入口查不到、无权限等）
STATUSES = (STATUS_PENDING, STATUS_VERIFIED, STATUS_UNABLE)


@dataclass(frozen=True)
class ProviderConfig:
    """config/providers.yaml 里的一条数据源配置。"""

    name: str
    kind: str
    mode: str
    enabled: bool
    rate_limit_rpm: int
    cache_ttl_s: int
    description: str = ""
    fallback: str = ""
    last_error: str = ""

    @classmethod
    def from_entry(cls, entry: dict) -> ProviderConfig:
        """YAML 里缺字段时用保守默认值补齐：模式不明按 off 处理，不会误取数。"""
        return cls(
            name=str(entry.get("name", "")).strip(),
            kind=str(entry.get("kind", "") or "").strip(),
            mode=str(entry.get("mode", "off") or "off").strip(),
            enabled=bool(entry.get("enabled", False)),
            rate_limit_rpm=_as_int(entry.get("rate_limit_rpm"), 0),
            cache_ttl_s=_as_int(entry.get("cache_ttl_s"), 0),
            description=str(entry.get("description", "") or ""),
            fallback=str(entry.get("fallback", "") or "").strip(),
            last_error=str(entry.get("last_error", "") or ""),
        )


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


class VerificationTask(Base):
    """一条人工核验任务：核谁、核什么、到哪个官方入口核、核验结论与存证。"""

    __tablename__ = "verification_tasks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    subject: Mapped[str] = mapped_column(String(200))  # 被核验的主体（投标人名称）
    item: Mapped[str] = mapped_column(String(200))  # 核验事项
    official_source: Mapped[str] = mapped_column(String(300), default="")  # 官方查询入口链接
    status: Mapped[str] = mapped_column(String(20), default=STATUS_PENDING)
    verifier: Mapped[str | None] = mapped_column(String(50))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    evidence_name: Mapped[str | None] = mapped_column(String(255))  # 存证文件名，文件在 data/verifications/{id}/
    conclusion: Mapped[str] = mapped_column(Text, default="")
    # 无接口的核验源自动派发时写这两列：为什么派（受阻九类之一）、处理完回到哪一条待补充事项
    reason_code: Mapped[str | None] = mapped_column(String(40))
    assistance_id: Mapped[str | None] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
