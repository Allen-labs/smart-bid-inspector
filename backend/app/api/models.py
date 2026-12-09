"""模型服务配置接口：按配置组管理模型接入。

- GET    /api/models                      当前生效组的完整配置
- GET    /api/models?profile=<组>         指定组
- POST   /api/models/profiles             新建配置组
- POST   /api/models/profiles/{name}/activate  切换生效组
- DELETE /api/models/profiles/{name}      删除配置组
- POST   /api/models/providers            在组里新增提供方
- PUT    /api/models/providers/{name}     改提供方的地址/模型/超时/启停/密钥
- DELETE /api/models/providers/{name}     删除提供方
- POST   /api/models/probe                探连通（真发极小请求）
"""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import _current_user
from app.audit.service import record
from app.core import db
from app.core.errors import invalid
from app.llm import settings as model_settings

router = APIRouter(tags=["models"])


def _guard(action: str):
    """写操作统一包一层：配置错误转成 422 带可读原因。"""
    del action
    return None


class ProviderUpdate(BaseModel):
    profile: str | None = None
    base_url: str | None = Field(default=None, max_length=500)
    enabled: bool | None = None
    model_remote_name: str | None = Field(default=None, max_length=200)
    api_key: str | None = Field(default=None, max_length=4000)
    timeout_s: float | None = Field(default=None, ge=1, le=600)
    max_retries: int | None = Field(default=None, ge=0, le=10)


class ProviderCreate(BaseModel):
    profile: str | None = None
    name: str = Field(min_length=1, max_length=40)
    base_url: str = Field(min_length=8, max_length=500)
    model_remote_name: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=4000)
    enabled: bool = True


class ProfileCreate(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    label: str = Field(min_length=1, max_length=60)
    description: str = Field(default="", max_length=200)


class ProbeIn(BaseModel):
    profile: str | None = None
    provider: str | None = None


@router.get("/models")
async def get_models(profile: str | None = Query(None)) -> dict:
    """一组模型配置。密钥只回“是否已配”，掩码不含任何真实字符。"""
    try:
        return model_settings.describe(profile)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None


@router.post("/models/profiles", status_code=201)
async def create_profile(body: ProfileCreate, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """新建一组配置：一组是自己的一套提供方、模型与路由。"""
    try:
        data = model_settings.create_profile(body.name, body.label, body.description)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    user = _current_user(request)
    await record(session, user, "model.profile_create", "model_profile", data["name"], None, {"label": data["label"]})
    await session.commit()
    return data


@router.post("/models/profiles/{name}/activate")
async def activate_profile(name: str, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """切换当前生效的配置组：之后的分析与问答都按这一组调用。"""
    try:
        data = model_settings.switch_active(name)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    await record(session, _current_user(request), "model.profile_activate", "model_profile", name, None, None)
    await session.commit()
    return data


@router.delete("/models/profiles/{name}", status_code=204)
async def delete_profile(name: str, request: Request, session: AsyncSession = Depends(db.get_session)) -> None:
    try:
        model_settings.delete_profile(name)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    await record(session, _current_user(request), "model.profile_delete", "model_profile", name, {"name": name}, None)
    await session.commit()


@router.post("/models/providers", status_code=201)
async def add_provider(body: ProviderCreate, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """在一组里新增提供方（带一个模型）。"""
    try:
        data = model_settings.add_provider(
            body.profile,
            name=body.name,
            base_url=body.base_url,
            model_remote_name=body.model_remote_name,
            api_key=body.api_key,
            enabled=body.enabled,
        )
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _current_user(request),
        "model.provider_create",
        "model_provider",
        body.name,
        None,
        {"profile": data["name"], "base_url": body.base_url, "api_key_changed": bool(body.api_key)},
    )
    await session.commit()
    return data


@router.put("/models/providers/{name}")
async def update_provider(
    name: str, body: ProviderUpdate, request: Request, session: AsyncSession = Depends(db.get_session)
) -> dict:
    try:
        data = model_settings.update_provider(
            body.profile,
            name,
            base_url=body.base_url,
            enabled=body.enabled,
            model_remote_name=body.model_remote_name,
            api_key=body.api_key,
            timeout_s=body.timeout_s,
            max_retries=body.max_retries,
        )
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _current_user(request),
        "model.provider_update",
        "model_provider",
        name,
        None,
        # 密钥本身永不进审计
        {"profile": data["name"], "base_url": body.base_url, "api_key_changed": bool(body.api_key)},
    )
    await session.commit()
    return data


@router.delete("/models/providers/{name}", status_code=204)
async def remove_provider(
    name: str, profile: str | None = Query(None), request: Request = None, session: AsyncSession = Depends(db.get_session)
) -> None:
    try:
        model_settings.remove_provider(profile, name)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    if request is not None:
        await record(session, _current_user(request), "model.provider_delete", "model_provider", name, {"name": name}, None)
    await session.commit()


@router.post("/models/probe")
async def probe_model(body: ProbeIn, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """探测连通：真发一个极小请求，返回是否通、耗时。"""
    try:
        result = await asyncio.to_thread(model_settings.probe, body.profile, body.provider)
    except model_settings.ModelConfigError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _current_user(request),
        "model.probe",
        "model_provider",
        body.provider or "",
        None,
        {"ok": result.get("ok"), "latency_ms": result.get("latency_ms")},
    )
    await session.commit()
    return result
