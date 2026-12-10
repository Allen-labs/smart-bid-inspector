"""内置知识种子：法规与规则随代码一起发布，装进知识库后开箱可用。

- 法规：仓库里核对过官方原文的法规种子（seeds/regulations.yaml），一条条文切成一段或几段，直接发布。
  种子随代码评审，所以不走起草、审核流程；用户自己录入的法规仍走完整流程。
  没取到原文的法规不装进库里——检索不到，也好过给出没核对过的条文。
- 规则：规则包里的每一条都要在规则库里有已发布的条目，规则库里的启停、强度才管得到它。

幂等：法规按来源标识认条目。种子内容变了、且库里的条文没被人改过，才发新版本；
被人改过、或者已经废止的，保留库里的状态不动。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.knowledge import chunks as chunk_service
from app.knowledge import items as item_service
from app.knowledge import rules as rule_service
from app.knowledge.models import KnowledgeItem, KnowledgeVersion

log = logging.getLogger("inspector")

SEED_FILE = Path(__file__).parent / "seeds" / "regulations.yaml"
# 一段的目标长度：法规检索把整段交给模型，段太长后半句会被截掉
SEGMENT_GOAL = 520
SEGMENT_HARD = 800
# 条文里的最小单元：以句号、分号收尾的一句话（“（一）……；”各算一句）
_UNIT_RE = re.compile(r"[^。；\n]+[。；\n]*")
# 生效期已经过去的法规（如已届满的旧规定）装进库里后标成已废止：查得到来龙去脉，但不作为现行依据返回
DEPRECATED_BY_DATE = "deprecated"


def origin_of(key: str) -> str:
    """种子条目的来源标识：按它认条目，重复启动不会重复装。"""
    return f"seed:regulation:{key}"


def load_regulations() -> list[dict[str, Any]]:
    """种子文件里核对过原文、带条文的法规。"""
    data = yaml.safe_load(SEED_FILE.read_text(encoding="utf-8")) or {}
    out = []
    for raw in data.get("items") or []:
        clauses = [clause for clause in raw.get("clauses") or [] if str(clause.get("text") or "").strip()]
        if raw.get("verified") and clauses:
            out.append({**raw, "clauses": clauses})
    return out


def regulation_content(regulation: dict[str, Any]) -> str:
    """条目的正文：全部条文，按条空一行；种子里的收录说明附在最后（只有条文参与检索）。"""
    clauses = "\n\n".join(str(clause["text"]).strip() for clause in regulation["clauses"])
    note = str(regulation.get("note") or "").strip()
    return f"{clauses}\n\n说明：{note}" if note else clauses


def clause_segments(clause_no: str, body: str) -> list[str]:
    """一条条文切成几段，每段单独被检索到时都看得出自哪一条：第一段带着条号，后面的段以条号加“（续）”开头。"""
    groups: list[str] = []
    buffer: list[str] = []
    size = 0
    for unit in _UNIT_RE.findall(body):
        unit = unit.strip()
        if not unit:
            continue
        if len(unit) > SEGMENT_HARD:
            if buffer:
                groups.append("".join(buffer))
                buffer, size = [], 0
            groups.extend(unit[start : start + SEGMENT_HARD] for start in range(0, len(unit), SEGMENT_HARD))
            continue
        if buffer and size + len(unit) > SEGMENT_GOAL:
            groups.append("".join(buffer))
            buffer, size = [], 0
        buffer.append(unit)
        size += len(unit)
    if buffer:
        groups.append("".join(buffer))
    out = []
    for index, group in enumerate(groups):
        if index and not group.startswith(clause_no):
            group = f"{clause_no}（续）{group}"
        out.append(group)
    return out


def regulation_segments(clauses: list[dict[str, Any]]) -> list[chunk_service.Segment]:
    """整部法规的分段：每段的条款号记条文编号，页码与坐标没有（不是从文件解析出来的）。"""
    segments = []
    for clause in clauses:
        clause_no = str(clause.get("clause_no") or "").strip()[:60]
        body = str(clause.get("text") or "").strip()
        for piece in clause_segments(clause_no, body) if clause_no else [body]:
            if piece:
                segments.append(
                    chunk_service.Segment(
                        clause_no=clause_no or None, page_no=0, bbox=None, text=piece, tokens=chunk_service.index_tokens(piece)
                    )
                )
    return segments


def _as_date(value: Any) -> date | None:
    if isinstance(value, date):
        return value
    if value and str(value).strip():
        return date.fromisoformat(str(value).strip())
    return None


def _digest(content: str) -> str:
    return hashlib.sha1(content.encode("utf-8")).hexdigest()  # noqa: S324 - 只用来认内容有没有变，不作安全用途


def _mark(key: str) -> str:
    """schema_migrations 的 version 只有 16 位：用键的摘要当标记，name 一栏记种子正文的摘要。"""
    return "py-seed-" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:8]  # noqa: S324


async def _stored_digest(session: AsyncSession, key: str) -> str | None:
    row = (
        await session.execute(text("SELECT name FROM schema_migrations WHERE version = :mark"), {"mark": _mark(key)})
    ).first()
    return row[0] if row else None


async def _store_digest(session: AsyncSession, key: str, digest: str) -> None:
    await session.execute(
        text(
            "INSERT INTO schema_migrations (version, name, applied_at) VALUES (:mark, :digest, :at) "
            "ON CONFLICT (version) DO UPDATE SET name = EXCLUDED.name"
        ),
        {"mark": _mark(key), "digest": digest, "at": datetime.now(UTC)},
    )


async def _create(session: AsyncSession, regulation: dict[str, Any], content: str) -> KnowledgeItem:
    item = await item_service.create_item(
        session,
        collection="regulation",
        layer="shared",
        title=str(regulation["title"]),
        content=content,
        source=regulation.get("source"),
        source_url=regulation.get("source_url"),
        legal_level=regulation.get("legal_level"),
        effective_from=_as_date(regulation.get("effective_from")),
        effective_to=_as_date(regulation.get("effective_to")),
        wording=regulation.get("wording"),
        credibility=regulation.get("credibility"),
        origin=origin_of(str(regulation["key"])),
        segments=regulation_segments(regulation["clauses"]),
        user=None,
    )
    version = await session.get(KnowledgeVersion, item.current_version_id)
    if version is not None:
        await item_service.publish_seeded(session, item, version)
    _expire_if_over(item)
    return item


def _expired(regulation: dict[str, Any]) -> bool:
    """种子里的生效期已经结束。"""
    effective_to = _as_date(regulation.get("effective_to"))
    return effective_to is not None and effective_to <= datetime.now(UTC).date()


def _expire_if_over(item: KnowledgeItem) -> None:
    """生效期已经结束的种子法规标成已废止：查得到它的条文和被谁引用，但不作为现行依据返回。"""
    if item.effective_to and item.effective_to <= datetime.now(UTC).date():
        item.status = DEPRECATED_BY_DATE


async def _republish(session: AsyncSession, item: KnowledgeItem, regulation: dict[str, Any], content: str) -> None:
    """种子内容更新：发一个新版本并发布，老版本退位。正在起草的版本不动。"""
    latest = int(
        (
            await session.execute(select(func.max(KnowledgeVersion.version_no)).where(KnowledgeVersion.item_id == item.id))
        ).scalar_one()
        or 0
    )
    previous = await session.get(KnowledgeVersion, item.published_version_id) if item.published_version_id else None
    if previous is not None:
        previous.state = "superseded"
    version = KnowledgeVersion(
        item_id=item.id,
        version_no=latest + 1,
        content=content,
        state="published",
        scope=previous.scope if previous is not None else "domain",
    )
    session.add(version)
    await session.flush()
    item.published_version_id = version.id
    if previous is not None and item.current_version_id == previous.id:
        item.current_version_id = version.id
    item.status = "published"
    item.published_at = datetime.now(UTC)
    for field, value in (
        ("title", str(regulation["title"])),
        ("source", regulation.get("source")),
        ("source_url", regulation.get("source_url")),
        ("legal_level", regulation.get("legal_level")),
        ("effective_from", _as_date(regulation.get("effective_from"))),
        ("effective_to", _as_date(regulation.get("effective_to"))),
        ("wording", regulation.get("wording")),
        ("credibility", regulation.get("credibility")),
    ):
        setattr(item, field, value)
    await item_service._write_segments(session, item, version, regulation_segments(regulation["clauses"]))  # noqa: SLF001
    _expire_if_over(item)


async def seed_regulations(session: AsyncSession) -> dict[str, int]:
    """把法规种子装进知识库。返回新增、更新、保留的部数。"""
    created = updated = kept = 0
    for regulation in load_regulations():
        key = str(regulation["key"])
        content = regulation_content(regulation)
        digest = _digest(content)
        item = (
            await session.execute(select(KnowledgeItem).where(KnowledgeItem.origin == origin_of(key)))
        ).scalars().first()
        if item is None:
            await _create(session, regulation, content)
            await _store_digest(session, key, digest)
            created += 1
            continue
        # 库里已经废止的不动：用户废止的算“保留”；生效期到了的本来就是已废止，不算
        if item.status in {"deprecated", "replaced"}:
            if not _expired(regulation):
                kept += 1
            continue
        published = await session.get(KnowledgeVersion, item.published_version_id) if item.published_version_id else None
        if published is None or published.content != content:
            if published is not None and await _stored_digest(session, key) != _digest(published.content):
                kept += 1  # 库里的条文被人改过：保留库里的版本
                continue
            await _republish(session, item, regulation, content)
            updated += 1
        await _store_digest(session, key, digest)
    await session.commit()
    return {"created": created, "updated": updated, "kept": kept}


@contextmanager
def _without_embeddings() -> Iterator[None]:
    """装种子时不算向量：启动不被模型下载拖住，向量由启动后的补算任务去补。"""
    saved = os.environ.get("INSPECTOR_KB_EMBEDDING")
    os.environ["INSPECTOR_KB_EMBEDDING"] = "0"
    try:
        yield
    finally:
        if saved is None:
            os.environ.pop("INSPECTOR_KB_EMBEDDING", None)
        else:
            os.environ["INSPECTOR_KB_EMBEDDING"] = saved


async def apply(session: AsyncSession) -> dict[str, int]:
    """启动时装齐内置知识：法规与规则。任何一步失败都只记日志，不影响启动。"""
    with _without_embeddings():
        result = await seed_regulations(session)
        rules = await rule_service.ensure_pack_rules(session)
        result["rules_created"] = rules["created"]
        result["rules_refreshed"] = rules["refreshed"]
    return result


async def backfill_embeddings(session: AsyncSession, limit: int = 600) -> int:
    """给已发布条目里还没算向量的分段补向量（语义检索的加分项）。模型不可用时如实跳过，返回 0。"""
    if not chunk_service.embedding_enabled() or not await chunk_service.vector_ready(session):
        return 0
    rows = (
        await session.execute(
            text(
                "SELECT c.id, c.text FROM kb_chunks c JOIN knowledge_items i ON i.published_version_id = c.version_id "
                "WHERE c.embedding IS NULL ORDER BY c.created_at LIMIT :limit"
            ),
            {"limit": limit},
        )
    ).all()
    if not rows:
        return 0
    done = await chunk_service.write_embeddings(session, [row[0] for row in rows], [row[1] for row in rows])
    return len(rows) if done else 0
