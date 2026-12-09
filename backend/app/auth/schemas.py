"""认证、用户、角色、成员、复核申请、审计的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=200)


class SetupIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class MeUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    old_password: str | None = Field(default=None, max_length=200)
    new_password: str | None = Field(default=None, max_length=200)


class UserCreate(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    display_name: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)
    role: str = Field(min_length=1, max_length=32)


class UserUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=100)
    role: str | None = Field(default=None, max_length=32)
    disabled: bool | None = None
    password: str | None = Field(default=None, max_length=200)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    username: str
    display_name: str
    role: str
    role_name: str = ""
    disabled: bool
    created_at: datetime
    last_login_at: datetime | None = None


class PermissionOut(BaseModel):
    code: str
    name: str


class RoleOut(BaseModel):
    code: str
    name: str
    description: str
    built_in: bool
    permissions: list[PermissionOut]


class RolePermissionsIn(BaseModel):
    permissions: list[str] = Field(default_factory=list)


class MemberIn(BaseModel):
    user_id: str = Field(min_length=1, max_length=32)
    role_in_project: str = Field(default="member", max_length=20)


class MemberOut(BaseModel):
    user_id: str
    username: str
    display_name: str
    role_in_project: str
    role_in_project_name: str = ""


class ApprovalCreate(BaseModel):
    action_type: str = Field(min_length=1, max_length=30)
    object_type: str = Field(min_length=1, max_length=30)
    object_id: str = Field(min_length=1, max_length=32)
    payload: dict = Field(default_factory=dict)


class ApprovalDecision(BaseModel):
    decision: str = Field(min_length=1, max_length=20)
    note: str = Field(default="", max_length=2000)


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    action_type: str
    action_name: str = ""
    object_type: str
    object_id: str
    payload: dict
    status: str
    status_name: str = ""
    requested_by: str
    requested_by_name: str = ""
    decided_by: str | None = None
    decided_by_name: str = ""
    decided_at: datetime | None = None
    note: str = ""
    created_at: datetime


class AuditOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    at: datetime
    user_id: str | None = None
    username: str | None = None
    action: str
    object_type: str | None = None
    object_id: str | None = None
    before: dict | None = None
    after: dict | None = None
    result: str
    ip: str | None = None


class AuditPage(BaseModel):
    items: list[AuditOut]
    total: int
    page: int
    page_size: int


class SsoConfig(BaseModel):
    """统一身份只留配置位：本版不实现登录流程。"""

    enabled: bool = False
    entry_url: str = Field(default="", max_length=300)
    public_key: str = Field(default="", max_length=4000)
