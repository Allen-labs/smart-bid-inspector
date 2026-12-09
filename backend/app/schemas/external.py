"""外部数据的请求模型：字段名与前端 src/lib/types/external.ts 一致。

响应不走这里：各业务模块已经给出“可直接回给前端”的字典（如 credentials.as_dict），
路由只做字段补齐，不另造一套响应模型，免得两边改一处漏一处。
凭据原值只出现在 CredentialCreate.secret 一处，任何响应都不含它。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class VerifierUpdate(BaseModel):
    enabled: bool | None = None
    mode: str | None = None
    refresh_interval_days: int | None = Field(default=None, ge=1, le=3650)
    column_map: dict[str, str] | None = None
    # 接口地址：留空用注册表默认；换代理或网关时填这里
    base_url: str | None = Field(default=None, max_length=500)


class VerificationStart(BaseModel):
    project_id: str = Field(min_length=1)
    bidder_ids: list[str] | None = None
    verifier_ids: list[str] | None = None
    dry_run: bool = False


class CredentialCreate(BaseModel):
    verifier_id: str = Field(min_length=1, max_length=64)
    label: str = Field(default="", max_length=200)
    # api_key：只填密钥；account：用户名 + 密码（secret 是密码）
    kind: str = Field(default="api_key", pattern="^(api_key|account)$")
    username: str | None = Field(default=None, max_length=200)
    secret: str = Field(min_length=1, max_length=4000)
    expires_at: datetime | None = None


class RefreshPlanCreate(BaseModel):
    verifier_id: str = Field(min_length=1, max_length=64)
    project_id: str | None = Field(default=None, max_length=32)
    interval_days: int = Field(default=7, ge=1, le=3650)
    enabled: bool = True


class RefreshPlanUpdate(BaseModel):
    interval_days: int | None = Field(default=None, ge=1, le=3650)
    enabled: bool | None = None


class NetworkPolicyUpdate(BaseModel):
    mode: str = Field(min_length=1, max_length=20)
    note: str | None = Field(default=None, max_length=500)


class AssistanceProvide(BaseModel):
    credential_id: str | None = Field(default=None, max_length=32)
    note: str | None = Field(default=None, max_length=2000)


class AssistanceResolve(BaseModel):
    action: str | None = Field(default=None, max_length=20)  # snapshot | manual
    note: str | None = Field(default=None, max_length=2000)


class AssistanceDismiss(BaseModel):
    note: str | None = Field(default=None, max_length=2000)


class NotificationRead(BaseModel):
    ids: list[str] | None = None
    all: bool = False


class NotificationChannelUpdate(BaseModel):
    enabled: bool | None = None
    config: dict[str, Any] | None = None


class NotificationTest(BaseModel):
    channel_id: str = Field(min_length=1, max_length=32)
