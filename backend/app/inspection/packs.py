"""领域包注册表：规则、词典、平台表列名映射都从领域包读，代码里不再写死路径。

一个领域包是 packs/ 下的一个目录，里面有 pack.yaml 说明自己是谁、规则与词典在哪。
新增一个行业只需要复制目录、改内容，引擎代码不动；想换默认行业用环境变量 INSPECTOR_DOMAIN_PACK。
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from app.core.config import PACKS_DIR
from app.core.errors import not_found

MANIFEST = "pack.yaml"
DEFAULT_PACK_ID = "lighting-maintenance"


@dataclass(frozen=True)
class DomainPack:
    """一个领域包：目录、名称、是否启用，以及规则与词典的相对路径。"""

    id: str
    name: str
    root: Path
    enabled: bool = True
    rules: dict[str, str] = field(default_factory=dict)
    lexicon: str | None = None

    def rule_path(self, stage: str) -> Path | None:
        relative = self.rules.get(stage)
        return (self.root / relative) if relative else None

    def lexicon_path(self) -> Path | None:
        return (self.root / self.lexicon) if self.lexicon else None


def _load(manifest: Path) -> DomainPack | None:
    try:
        data = yaml.safe_load(manifest.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return None
    if not data.get("id"):
        return None
    return DomainPack(
        id=str(data["id"]),
        name=str(data.get("name") or data["id"]),
        root=manifest.parent,
        enabled=bool(data.get("enabled", True)),
        rules={str(k): str(v) for k, v in (data.get("rules") or {}).items()},
        lexicon=data.get("lexicon"),
    )


def list_packs() -> list[DomainPack]:
    """packs/ 下所有带 pack.yaml 的目录，按编号排序。"""
    if not PACKS_DIR.is_dir():
        return []
    manifests = [path / MANIFEST for path in sorted(PACKS_DIR.iterdir()) if path.is_dir() and (path / MANIFEST).is_file()]
    return [pack for pack in (_load(manifest) for manifest in manifests) if pack is not None]


def default_pack_id() -> str:
    """默认领域包：环境变量优先，其次第一个启用的，最后退回内置编号。"""
    wanted = (os.environ.get("INSPECTOR_DOMAIN_PACK") or "").strip()
    if wanted:
        return wanted
    for pack in list_packs():
        if pack.enabled:
            return pack.id
    return DEFAULT_PACK_ID


def get_pack(pack_id: str | None = None) -> DomainPack:
    wanted = pack_id or default_pack_id()
    for pack in list_packs():
        if pack.id == wanted:
            return pack
    raise not_found("领域包", wanted)


def rule_file(stage: str, pack_id: str | None = None) -> Path | None:
    """某个阶段的规则文件。stage 取 pre_tender、mid_bid。"""
    return get_pack(pack_id).rule_path(stage)


def lexicon_file(pack_id: str | None = None) -> Path | None:
    return get_pack(pack_id).lexicon_path()


def rules_version(stage: str, pack_id: str | None = None) -> str:
    """规则版本，写进报告附录。读不到就如实写未知。"""
    path = rule_file(stage, pack_id)
    if path is None or not path.is_file():
        return "未知"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return "未知"
    return str(data.get("version") or "未知")
