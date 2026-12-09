"""核验源注册表：读 config/verifiers.yaml，叠上库里的运行配置。

注册表是配置驱动的：新增一个核验源只加配置；接口类另加一个适配器实现。
库里的 verifier_configs 只存“改过的值”（启用、模式、更新周期、字段映射），
没有行时一律用配置里的默认值，所以配置升级后不需要写数据迁移。

硬约束写在这里：access 不是 api 的核验源（本地库与官方无接口的来源）永远不出网，
把它的模式设成实时接口或演示数据一律拒绝。
"""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import BACKEND_DIR, CONFIG_DIR
from app.external import reasons
from app.external.clock import now_utc
from app.external.models import MODE_LIVE, MODE_MANUAL, MODE_OFF, MODES, VerifierConfig
from app.providers import registry as snapshot_store

log = logging.getLogger("inspector")

KINDS = ("regulation", "standard", "qualification", "public", "manual")
KIND_LABEL = {
    "regulation": "法规库",
    "standard": "标准库",
    "qualification": "资质平台",
    "public": "公开数据",
    "manual": "人工",
}
MODE_LABEL = {
    "off": "关闭",
    "live": "实时接口",
    "snapshot": "快照",
    "demo": "演示数据",
    "manual": "人工核验",
}
ACCESS_LOCAL = "local"
ACCESS_API = "api"
ACCESS_MANUAL = "manual"
ACCESS_LABEL = {"local": "本地库比对", "api": "官方接口", "manual": "人工核验"}


@dataclass(frozen=True)
class VerifierSpec:
    """注册表里的一条核验源。"""

    code: str
    name: str
    kind: str
    access: str
    has_official_api: bool
    official_url: str
    mode: str
    refresh_interval_days: int
    cache_ttl_hours: int
    fields: tuple[str, ...] = ()
    blocked_reasons: tuple[str, ...] = ()
    default_blocked_reason: str = reasons.NEEDS_CONFIRMATION
    mapping: dict = field(default_factory=dict)
    description: str = ""
    evidence: str = "none"
    domain: str = ""
    base_url: str = ""
    path: str = ""
    impl: str = ""

    @property
    def egress_allowed(self) -> bool:
        """是否允许出网。只有官方提供接口的核验源才可能出网。"""
        return self.access == ACCESS_API and self.has_official_api

    @property
    def item_name(self) -> str:
        """人工核验任务的核验事项：界面上看到的就是核验源的名字。"""
        return self.name


def _as_int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def config_path() -> Path:
    """配置文件位置：环境变量优先，其次工程根 config/，再次 backend/config/。"""
    override = os.environ.get("INSPECTOR_VERIFIERS_CONFIG")
    if override:
        return Path(override)
    root = CONFIG_DIR / "verifiers.yaml"
    if root.exists() or not (BACKEND_DIR / "config" / "verifiers.yaml").exists():
        return root
    return BACKEND_DIR / "config" / "verifiers.yaml"


def load_raw(path: str | Path | None = None) -> dict:
    """读整份注册表。文件不存在或读坏了都退回空表，不让接口 500。"""
    file = Path(path) if path else config_path()
    if file.exists():
        try:
            doc = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
            if isinstance(doc, dict) and isinstance(doc.get("verifiers"), list):
                return doc
            log.warning("核验源注册表格式不对：%s", file)
        except (OSError, yaml.YAMLError) as exc:
            log.warning("核验源注册表读不出来：%s %s", file, type(exc).__name__)
    return {"verifiers": []}


def _spec_from_entry(entry: dict) -> VerifierSpec | None:
    code = str(entry.get("code", "")).strip()
    if not code:
        return None
    access = str(entry.get("access", ACCESS_MANUAL) or ACCESS_MANUAL).strip()
    if access not in ACCESS_LABEL:
        access = ACCESS_MANUAL
    has_api = bool(entry.get("has_official_api", False))
    # 官方没有接口却标成 api：按无接口处理，宁可少查也不出网
    if access == ACCESS_API and not has_api:
        access = ACCESS_MANUAL
    mode = str(entry.get("mode", MODE_OFF) or MODE_OFF).strip()
    if mode not in MODES:
        mode = MODE_OFF
    if not has_api and access != ACCESS_LOCAL and mode in {MODE_LIVE, "demo"}:
        mode = MODE_MANUAL
    blocked = tuple(reasons.normalize(str(item)) or reasons.NEEDS_CONFIRMATION for item in entry.get("blocked_reasons") or [])
    return VerifierSpec(
        code=code,
        name=str(entry.get("name", code) or code).strip(),
        kind=str(entry.get("kind", "public") or "public").strip(),
        access=access,
        has_official_api=has_api,
        official_url=str(entry.get("official_url", "") or "").strip(),
        mode=mode,
        refresh_interval_days=max(1, _as_int(entry.get("refresh_interval_days"), 30)),
        cache_ttl_hours=max(0, _as_int(entry.get("cache_ttl_hours"), 24)),
        fields=tuple(str(item).strip() for item in entry.get("fields") or [] if str(item).strip()),
        blocked_reasons=blocked,
        default_blocked_reason=reasons.normalize(str(entry.get("default_blocked_reason", "")))
        or reasons.NEEDS_CONFIRMATION,
        mapping=dict(entry.get("mapping") or {}),
        description=str(entry.get("description", "") or ""),
        evidence=str(entry.get("evidence", "none") or "none"),
        domain=str(entry.get("domain", "") or "").strip().lower(),
        base_url=str(entry.get("base_url", "") or "").strip(),
        path=str(entry.get("path", "") or "").strip(),
        impl=str(entry.get("impl", "") or "").strip(),
    )


def load_specs(path: str | Path | None = None) -> list[VerifierSpec]:
    entries = load_raw(path).get("verifiers", [])
    specs = [_spec_from_entry(entry) for entry in entries if isinstance(entry, dict)]
    return [spec for spec in specs if spec is not None]


def get_spec(code: str, path: str | Path | None = None) -> VerifierSpec | None:
    return next((spec for spec in load_specs(path) if spec.code == code), None)


def egress_allowlist(path: str | Path | None = None) -> set[str]:
    """受限（白名单）模式下允许出网的域名。"""
    doc = load_raw(path)
    return {str(item).strip().lower() for item in doc.get("egress_allowlist") or [] if str(item).strip()}


def default_cache_ttl_hours(path: str | Path | None = None) -> int:
    return max(0, _as_int(load_raw(path).get("default_cache_ttl_hours"), 24))


# ---------- 库里的运行配置 ----------


@dataclass(frozen=True)
class VerifierSetting:
    """核验源当前生效的运行配置：配置里的默认值叠上库里改过的值。"""

    spec: VerifierSpec
    enabled: bool
    mode: str
    refresh_interval_days: int
    column_map: dict
    updated_by: str | None = None
    updated_at: str | None = None

    @property
    def code(self) -> str:
        return self.spec.code

    @property
    def cache_ttl_hours(self) -> int:
        return self.spec.cache_ttl_hours


async def settings_for(session: AsyncSession, specs: list[VerifierSpec] | None = None) -> list[VerifierSetting]:
    specs = specs if specs is not None else load_specs()
    rows = {
        row.id: row for row in (await session.execute(select(VerifierConfig))).scalars().all()
    }
    out: list[VerifierSetting] = []
    for spec in specs:
        row = rows.get(spec.code)
        out.append(
            VerifierSetting(
                spec=spec,
                enabled=bool(row.enabled) if row is not None else spec.mode != MODE_OFF,
                mode=row.mode if row is not None and row.mode in MODES else spec.mode,
                refresh_interval_days=row.refresh_interval_days if row is not None else spec.refresh_interval_days,
                column_map=dict(row.column_map or {}) if row is not None else dict(spec.mapping),
                updated_by=row.updated_by if row is not None else None,
                updated_at=row.updated_at.isoformat() if row is not None and row.updated_at else None,
            )
        )
    return out


async def setting_for(session: AsyncSession, code: str) -> VerifierSetting | None:
    spec = get_spec(code)
    if spec is None:
        return None
    row = await session.get(VerifierConfig, code)
    return VerifierSetting(
        spec=spec,
        enabled=bool(row.enabled) if row is not None else spec.mode != MODE_OFF,
        mode=row.mode if row is not None and row.mode in MODES else spec.mode,
        refresh_interval_days=row.refresh_interval_days if row is not None else spec.refresh_interval_days,
        column_map=dict(row.column_map or {}) if row is not None else dict(spec.mapping),
        updated_by=row.updated_by if row is not None else None,
        updated_at=row.updated_at.isoformat() if row is not None and row.updated_at else None,
    )


class VerifierUpdateError(ValueError):
    """改核验源配置不合法：模式不认识，或者违反“官方无接口不出网”的硬约束。"""


async def update_setting(
    session: AsyncSession,
    code: str,
    *,
    enabled: bool | None = None,
    mode: str | None = None,
    refresh_interval_days: int | None = None,
    column_map: dict | None = None,
    base_url: str | None = None,
    updated_by: str | None = None,
) -> VerifierSetting:
    spec = get_spec(code)
    if spec is None:
        raise KeyError(code)
    current = await setting_for(session, code)
    assert current is not None
    new_mode = current.mode if mode is None else mode
    if new_mode not in MODES:
        raise VerifierUpdateError(f"模式只能是 {'、'.join(MODE_LABEL[item] for item in MODES)}")
    if not spec.egress_allowed and new_mode in {MODE_LIVE, "demo"}:
        # 硬约束：官方没有接口的来源在任何模式下都不出网
        raise VerifierUpdateError("这个核验源官方没有接口，只能是关闭、快照或人工核验")
    row = await session.get(VerifierConfig, code)
    if row is None:
        row = VerifierConfig(id=code)
        session.add(row)
    row.enabled = current.enabled if enabled is None else bool(enabled)
    row.mode = new_mode
    row.refresh_interval_days = (
        current.refresh_interval_days if refresh_interval_days is None else max(1, int(refresh_interval_days))
    )
    row.column_map = current.column_map if column_map is None else dict(column_map)
    if base_url is not None:
        cleaned = base_url.strip()[:500]
        if cleaned and not cleaned.startswith(("http://", "https://")):
            raise VerifierUpdateError("接口地址要以 http:// 或 https:// 开头")
        row.base_url = cleaned or None
    row.updated_by = updated_by
    row.updated_at = now_utc()
    await session.flush()
    return await setting_for(session, code) or current


def latest_snapshot_date(code: str) -> str | None:
    """这个核验源最近一份快照的日期；没有快照时为 None。"""
    try:
        infos = snapshot_store.list_snapshots(code)
    except Exception as exc:  # noqa: BLE001 - 读不到快照目录不影响列核验源
        log.warning("读快照列表失败 %s：%s", code, type(exc).__name__)
        return None
    return infos[0].snapshot_date if infos else None
