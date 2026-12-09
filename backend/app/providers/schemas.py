"""外部数据源与人工核验的请求、响应模型。字段与前端约定一致，不多不少。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ProviderOut(BaseModel):
    """一条数据源配置。snapshot_count 是该数据源已导入的离线快照份数。"""

    name: str
    label: str  # 界面上显示的中文名称
    kind: str
    kind_label: str
    mode: str
    enabled: bool
    rate_limit_rpm: int
    cache_ttl_s: int
    description: str
    fallback: str = ""
    last_error: str | None = None
    snapshot_count: int = 0


class ProviderUpdate(BaseModel):
    """改数据源配置。只传要改的字段；没传的保持原值。"""

    mode: str | None = None
    enabled: bool | None = None
    rate_limit_rpm: int | None = Field(default=None, ge=0, le=100000)
    cache_ttl_s: int | None = Field(default=None, ge=0, le=604800)
    fallback: str | None = None  # 降级模式；留空字符串表示不降级


class SnapshotOut(BaseModel):
    """一份离线快照的概况。"""

    snapshot_date: str
    count: int
    created_at: datetime


class ProviderQuery(BaseModel):
    """按数据源当前的配置取一条外部事实。不会联网：实时接口一律不可用。"""

    subject: str = Field(min_length=1, max_length=200)
    snapshot_date: str | None = Field(default=None, max_length=10)


class VerificationCreate(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    item: str = Field(min_length=1, max_length=200)
    official_source: str = Field(min_length=1, max_length=300)


class VerificationOut(BaseModel):
    """一条人工核验任务。存证文件在 data/verifications/{id}/{evidence_name}。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    subject: str
    item: str
    official_source: str
    status: str
    verifier: str | None = None
    verified_at: datetime | None = None
    evidence_name: str | None = None
    conclusion: str = ""
    # 自动派发的任务带这两列：为什么派（受阻九类之一）、关联的待补充事项
    reason_code: str | None = None
    assistance_id: str | None = None
    created_at: datetime
