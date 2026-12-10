"""规则管理：库里已发布的规则、启停、强度、有效期与命中次数。

规则生效以库内已发布版本为准：引擎组调 published_rules 拿规则，库里没有已发布规则时返回空列表，
引擎继续用规则包。命中次数由引擎组在出线索后调 record_rule_hits 累计。
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import func, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.core.errors import invalid, not_found
from app.inspection import packs
from app.inspection.rules import load_mid_config, load_pre_rules
from app.kb.models import KBChunk
from app.knowledge.constants import COLLECTIONS, STRENGTHS
from app.knowledge.integrations import audit
from app.knowledge.models import KnowledgeItem, KnowledgeVersion
from app.knowledge.rulepack import dump_rule, normalize_rule, parse_rule

log = logging.getLogger("inspector")


def _today() -> date:
    return datetime.now(UTC).date()


async def published_rules(domain: str | None = None, *, only_executable: bool = False) -> list[dict]:
    """库里已发布、已启用、在有效期内的规则，结构与规则包一致。

    domain 传了就返回该领域的规则加公用规则；不传返回全部。
    only_executable 为真时只返回带判定信号（正则）的规则：投标文件审查规则与通用规则是自然语言规则，
    没有正则，引擎按原逻辑处理。

    规则正文不是规则包结构时跳过并记一笔日志：迁移过来的老条目可能是纯文字。
    """
    await db.startup()
    async with db.session_factory()() as session:
        stmt = (
            select(KnowledgeVersion.content)
            .join(KnowledgeItem, KnowledgeItem.published_version_id == KnowledgeVersion.id)
            .where(
                KnowledgeItem.collection == "rule",
                KnowledgeItem.status == "published",
                KnowledgeItem.enabled.is_(True),
                or_(KnowledgeItem.effective_from.is_(None), KnowledgeItem.effective_from <= _today()),
                or_(KnowledgeItem.effective_to.is_(None), KnowledgeItem.effective_to > _today()),
            )
            .order_by(KnowledgeItem.id)
        )
        if domain:
            stmt = stmt.where(or_(KnowledgeItem.domain == domain, KnowledgeItem.layer == "shared"))
        rows = (await session.execute(stmt)).scalars().all()

    out: list[dict] = []
    for content in rows:
        rule = parse_rule(content or "")
        if rule is None:
            log.debug("规则正文不是规则包结构，已跳过")
            continue
        if only_executable and not rule.get("patterns"):
            continue
        out.append(normalize_rule(rule))
    out.sort(key=lambda item: item.get("id") or "")
    return out


async def record_rule_hits(rule_ids: list[str] | set[str] | tuple[str, ...]) -> int:
    """引擎组出线索后调用：给命中的规则累计命中次数。rule_ids 可以是规则编号，也可以是条目编号。

    返回这次累计了多少条规则。命中次数只用于规则管理页面展示，不影响审查结论。
    """
    ids = {str(value).strip() for value in (rule_ids or []) if str(value).strip()}
    if not ids:
        return 0
    await db.startup()
    async with db.session_factory()() as session:
        # 规则分段上的条款号就是规则编号，所以按编号也能找到条目
        by_clause = select(KBChunk.item_id).where(KBChunk.clause_no.in_(ids), KBChunk.item_id.is_not(None))
        stmt = (
            update(KnowledgeItem)
            .where(
                KnowledgeItem.collection == "rule",
                or_(KnowledgeItem.id.in_(ids), KnowledgeItem.id.in_(by_clause)),
            )
            .values(hit_count=KnowledgeItem.hit_count + 1)
        )
        result = await session.execute(stmt)
        await session.commit()
        return int(result.rowcount or 0)


async def list_rules(
    session: AsyncSession,
    *,
    status: str | None = None,
    collection: str | None = "rule",
    domain: str | None = None,
    q: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KnowledgeItem], int]:
    """规则管理列表：每条带启用状态、有效期、强度、命中次数（都在条目上，接口层负责展开）。"""
    stmt = select(KnowledgeItem)
    count_stmt = select(func.count()).select_from(KnowledgeItem)
    filters = []
    if collection:
        if collection not in COLLECTIONS:
            raise invalid(f"未知的知识集合：{collection}", detail="可选：" + "、".join(COLLECTIONS))
        filters.append(KnowledgeItem.collection == collection)
    if status:
        filters.append(KnowledgeItem.status == status)
    if domain:
        filters.append(KnowledgeItem.domain == domain)
    if q and q.strip():
        keyword = f"%{q.strip()}%"
        content_hit = select(KnowledgeVersion.item_id).where(KnowledgeVersion.content.ilike(keyword))
        filters.append(
            or_(
                KnowledgeItem.title.ilike(keyword),
                KnowledgeItem.source.ilike(keyword),
                KnowledgeItem.id.in_(content_hit),
            )
        )
    for condition in filters:
        stmt = stmt.where(condition)
        count_stmt = count_stmt.where(condition)
    total = int((await session.execute(count_stmt)).scalar_one())
    stmt = (
        stmt.order_by(KnowledgeItem.title.asc(), KnowledgeItem.id.asc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars()), total


async def update_rule(
    session: AsyncSession,
    rule_id: str,
    *,
    enabled: bool | None = None,
    strength: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """启停、强度、有效期：这三项是条目属性，不是内容，改它们不需要发新版本。"""
    item = await session.get(KnowledgeItem, rule_id)
    if item is None:
        raise not_found("规则条目", rule_id)
    before = {
        "enabled": item.enabled,
        "strength": item.strength,
        "effective_from": item.effective_from.isoformat() if item.effective_from else None,
        "effective_to": item.effective_to.isoformat() if item.effective_to else None,
    }
    if strength is not None:
        if strength not in STRENGTHS:
            raise invalid(f"未知的规则强度：{strength}", detail="可选：" + "、".join(STRENGTHS))
        item.strength = strength
    if enabled is not None:
        item.enabled = bool(enabled)
    if effective_from is not None:
        item.effective_from = effective_from
    if effective_to is not None:
        item.effective_to = effective_to
    if item.effective_from and item.effective_to and item.effective_to <= item.effective_from:
        raise invalid("失效时间要晚于生效时间")
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.rule_update",
        "knowledge_item",
        item.id,
        before=before,
        after={
            "enabled": item.enabled,
            "strength": item.strength,
            "effective_from": item.effective_from.isoformat() if item.effective_from else None,
            "effective_to": item.effective_to.isoformat() if item.effective_to else None,
        },
    )
    return item


async def rule_detail(session: AsyncSession, item: KnowledgeItem) -> dict:
    """规则管理页面要的一条：规则编号、名称、依据等来自已发布版本的正文。"""
    version = None
    if item.published_version_id:
        version = await session.get(KnowledgeVersion, item.published_version_id)
    rule = parse_rule(version.content) if version else None
    return {
        "id": item.id,
        "rule_id": rule.get("id") if rule else None,
        "title": item.title,
        "collection": item.collection,
        "layer": item.layer,
        "domain": item.domain,
        "status": item.status,
        "enabled": item.enabled,
        "strength": item.strength,
        "wording": item.wording,
        "effective_from": item.effective_from,
        "effective_to": item.effective_to,
        "hit_count": item.hit_count,
        "needs_recheck": item.needs_recheck,
        "recheck_reason": item.recheck_reason,
        "source": item.source,
        "source_url": item.source_url,
        "grade": rule.get("grade") if rule else None,
        "basis": rule.get("basis") if rule else None,
        "category": rule.get("category") if rule else None,
        "category_name": rule.get("category_name") if rule else None,
        "updated_at": item.updated_at,
    }


# ---------- 与分析引擎的衔接 ----------


@lru_cache(maxsize=2)
def _pack_rule_names() -> dict[str, str]:
    """规则包里“名称 → 编号”的对照。早期种进去的招标文件规则正文是纯文字，只能按名称对回规则包。"""
    names = {rule.name: rule.id for rule in load_pre_rules()}
    names.update({rule.name: rule_id for rule_id, rule in load_mid_config().rules.items()})
    # 改过名的规则：早期种进去的条目标题还是旧名称，按旧名称也认得
    names.update(
        {
            "要求进入本地供应商库或名录库": "A1-05",
            "限定供应商所属行业": "A2-01",
            "直接指定品牌、型号、原产地或供应商": "A5-01",
        }
    )
    return names


def code_of(title: str | None, content: str | None) -> str | None:
    """规则条目对应的规则编号：正文是规则包结构时取正文里的编号，否则按名称对回规则包。"""
    rule = parse_rule(content or "")
    if rule and rule.get("id"):
        return str(rule["id"])
    return _pack_rule_names().get((title or "").strip())


async def library(session: AsyncSession, domain: str | None = None) -> dict[str, tuple[KnowledgeItem, str]]:
    """规则库里已发布的规则条目，按规则编号归位：{编号: (条目, 正文)}。

    生效与否看有没有已发布的版本，不看条目状态（种子写进去的个别条目状态停在草稿，但版本已发布）。
    """
    stmt = (
        select(KnowledgeItem, KnowledgeVersion.content)
        .join(KnowledgeVersion, KnowledgeItem.published_version_id == KnowledgeVersion.id)
        .where(KnowledgeItem.collection == "rule")
    )
    out: dict[str, tuple[KnowledgeItem, str]] = {}
    for item, content in (await session.execute(stmt)).all():
        if domain and item.domain not in (None, "", domain) and item.layer != "shared":
            continue
        code = code_of(item.title, content)
        if code and code not in out:
            out[code] = (item, content or "")
    return out


async def rule_states(session: AsyncSession, domain: str | None = None) -> dict[str, dict]:
    """分析引擎用：{规则编号: {"enabled": 启用没有, "strength": 强度}}。

    只列出规则库里有已发布版本的规则；库里没有的，引擎按规则包的默认设置走。
    不在有效期内的按停用处理。
    """
    today = _today()
    states: dict[str, dict] = {}
    for code, (item, _content) in (await library(session, domain)).items():
        in_effect = (item.effective_from is None or item.effective_from <= today) and (
            item.effective_to is None or item.effective_to > today
        )
        states[code] = {"enabled": bool(item.enabled) and in_effect, "strength": item.strength or None}
    return states


def _pack_entry(code: str) -> tuple[Any, str, str]:
    """规则包里的一条规则：(规则对象, 写成知识条目正文的 YAML, 来源文件)。规则包里没有这个编号才报错。"""
    from app.kb.service import mid_rule_yaml

    mid_rule = load_mid_config().rules.get(code)
    if mid_rule is not None:
        return mid_rule, mid_rule_yaml(mid_rule), (packs.rule_file("mid_bid") or Path("packs")).as_posix()
    rule = next((item for item in load_pre_rules() if item.id == code), None)
    if rule is None:
        raise not_found("规则", code)
    content = dump_rule(
        {
            "id": rule.id,
            "category": rule.category,
            "category_name": rule.category_name,
            "name": rule.name,
            "grade": rule.grade,
            "basis": rule.basis,
            "patterns": [pattern.pattern for pattern in rule.patterns],
            "exclude": list(rule.exclude),
        }
    )
    return rule, content, (packs.rule_file("pre_tender") or Path("packs")).as_posix()


async def _ensure_item(session: AsyncSession, code: str) -> KnowledgeItem:
    """规则库里还没有这条规则的条目时，按规则包建一个并直接发布（与启动时的规则种子同一种写法）。"""
    from app.inspection.packs import default_pack_id
    from app.knowledge import items as item_service

    rule, content, source = _pack_entry(code)
    item = await item_service.create_item(
        session,
        collection="rule",
        layer="domain",
        domain=default_pack_id(),
        title=rule.name,
        content=content,
        source=source,
        strength=rule.strength if rule.strength in ("strong", "weak") else "weak",
    )
    version = await session.get(KnowledgeVersion, item.current_version_id)
    if version is not None:
        await item_service.publish_seeded(session, item, version)
    return item


async def _refresh_seeded(session: AsyncSession, item: KnowledgeItem, content: str, name: str) -> None:
    """系统种进去的规则条目内容跟规则包不一样了：发一个新版本并发布，老版本退位。

    只动发布版本不是登录用户建的条目。用户维护过内容的条目以库里的为准。
    """
    from app.knowledge import items as item_service

    previous = await session.get(KnowledgeVersion, item.published_version_id) if item.published_version_id else None
    if previous is None or previous.created_by is not None:
        return
    current = parse_rule(previous.content or "")
    wanted = parse_rule(content)
    # 两边都是规则结构时逐字段比；老条目是纯文字，一律按规则包重写成规则结构
    if current and wanted and yaml.safe_load(previous.content) == yaml.safe_load(content):
        return
    latest = int(
        (
            await session.execute(select(func.max(KnowledgeVersion.version_no)).where(KnowledgeVersion.item_id == item.id))
        ).scalar_one()
        or 0
    )
    previous.state = "superseded"
    version = KnowledgeVersion(
        item_id=item.id, version_no=latest + 1, content=content, state="published", scope=previous.scope
    )
    session.add(version)
    await session.flush()
    item.published_version_id = version.id
    if item.current_version_id == previous.id:
        item.current_version_id = version.id
    item.title = name
    await item_service._write_segments(session, item, version, None)  # noqa: SLF001 - 与新建条目同一种分段写法


async def update_by_code(
    session: AsyncSession,
    code: str,
    *,
    enabled: bool | None = None,
    strength: str | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """按规则编号改启停或强度。规则包里没有这个编号才报错；库里缺条目时补建一个。"""
    entry = (await library(session)).get(code)
    item = entry[0] if entry is not None else await _ensure_item(session, code)
    return await update_rule(session, item.id, enabled=enabled, strength=strength, user=user)


async def ensure_pack_rules(session: AsyncSession) -> dict[str, int]:
    """规则包里的每一条规则，规则库里都要有已发布的条目——启停、强度才管得到它。

    缺的补建；系统种的、内容已经跟规则包不一样的（规则改了名、换了依据，早期种进去的纯文字正文）按规则包刷新。
    用户维护过内容的条目不动。返回 {"created": 补建条数, "refreshed": 刷新条数}。
    """
    codes = [rule.id for rule in load_pre_rules()] + list(load_mid_config().rules)
    # 先把缺的补建完：_ensure_item 内部会 commit，已加载的条目对象随之过期，
    # 之后再访问它们的属性会在异步上下文里触发懒加载并报 MissingGreenlet。
    # 所以补建阶段只记编号，补建完重新读一次规则库，再做内容刷新。
    missing = [code for code in codes if code not in (await library(session))]
    for code in missing:
        await _ensure_item(session, code)
    if missing:
        await session.commit()
    refreshed = 0
    library_now = await library(session)  # 补建之后重新读：此前的对象已随 commit 过期
    for code in codes:
        entry = library_now.get(code)
        if entry is None:
            continue
        item, _content = entry
        rule, wanted, _source = _pack_entry(code)
        before = item.published_version_id
        await _refresh_seeded(session, item, wanted, rule.name)
        refreshed += int(item.published_version_id != before)
    if missing or refreshed:
        await session.commit()
    return {"created": len(missing), "refreshed": refreshed}


ALIGN_MARK = "py-rule-strength"  # 写进 schema_migrations 的标记：这段对齐只执行一次


async def align_strengths_once(session: AsyncSession) -> int:
    """把规则库里各条规则的强度对齐到规则包，只执行一次。

    早期种进去的招标文件规则，强度一律落成了“弱”，规则包里的强证据规则在库里也成了弱信号。
    规则库的强度现在真正参与评级，接上的第一次先对齐；之后以用户在规则库里的设置为准，不再动。
    """
    marked = (
        await session.execute(text("SELECT 1 FROM schema_migrations WHERE version = :mark"), {"mark": ALIGN_MARK})
    ).first()
    if marked is not None:
        return 0
    pack = {rule.id: rule.strength for rule in load_pre_rules()}
    pack.update({code: rule.strength for code, rule in load_mid_config().rules.items()})
    changed = 0
    for code, (item, _content) in (await library(session)).items():
        wanted = pack.get(code)
        if wanted in STRENGTHS and item.strength != wanted:
            item.strength = wanted
            changed += 1
    await session.execute(
        text("INSERT INTO schema_migrations (version, name, applied_at) VALUES (:mark, :name, :at)"),
        {"mark": ALIGN_MARK, "name": "规则库强度对齐规则包", "at": datetime.now(UTC)},
    )
    await session.commit()
    return changed
