"""知识条目与版本：新建、改内容生成新版本、提交审核、审核、发布、废止与替代。

状态机：草稿 → 待审 → 已发布 → 已废止 / 被替代。

几条硬规矩：
- 起草与审核分离：审核人不能是起草人。
- 已发布版本不可变：改内容生成新的草稿版本，发布之前正在生效的那一版不受影响。
- 只废止不删除：历史结论要能追溯当时依据的是哪一版。
- 检索按“行为发生时有效”过滤：条目带生效与失效时间。
- 法规失效触发关联规则待复核：规则里引用的法规废止了，规则要标出来等人看。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, conflict, invalid, not_found
from app.knowledge import chunks as chunk_service
from app.knowledge.constants import (
    COLLECTIONS,
    CREDIBILITIES,
    LAYERS,
    SCOPES,
    STATUSES,
    WORDINGS,
)
from app.knowledge.integrations import audit, register_rule_change_handler, request_rule_change, user_id
from app.knowledge.models import KnowledgeItem, KnowledgeReview, KnowledgeVersion
from app.knowledge.rulepack import parse_rule, rule_search_text

log = logging.getLogger("inspector")

# 规则的依据里用的是法规简称，这里把全称与简称对上，法规失效时才知道哪些规则要复核。
REGULATION_ALIASES: dict[str, tuple[str, ...]] = {
    "中华人民共和国政府采购法": ("政府采购法",),
    "中华人民共和国政府采购法实施条例": ("政采条例", "政府采购法实施条例"),
    "中华人民共和国招标投标法": ("招标投标法",),
    "中华人民共和国招标投标法实施条例": ("招投标条例", "招标投标法实施条例"),
    "中华人民共和国刑法（第二百二十三条 串通投标罪）": ("刑法第二百二十三条", "串通投标罪"),
    "评标委员会和评标方法暂行规定": ("12号令", "七部委令第12号"),
    "工程建设项目施工招标投标办法": ("30号令", "七部委令第30号"),
    "必须招标的工程项目规定": ("发改委令第16号",),
    "最高人民检察院 公安部关于公安机关管辖的刑事案件立案追诉标准的规定（二）": ("立案追诉标准",),
    "政府采购货物和服务招标投标管理办法": ("87号令", "财政部令第87号"),
    "招标投标领域公平竞争审查规则": ("16号令", "2024年第16号令"),
    "财政部关于促进政府采购公平竞争优化营商环境的通知": ("财库38号", "财库〔2019〕38号"),
    "政府采购需求管理办法": ("财库22号", "财库〔2021〕22号"),
    "国务院办公厅关于创新完善体制机制推动招标投标市场规范健康发展的意见": ("国办发〔2024〕21号",),
    "政府采购领域“整顿市场秩序、建设法规体系、促进产业发展”三年行动方案（2024—2026年）": ("国办发〔2024〕33号",),
    "国家发展改革委等部门关于加快招标投标领域人工智能推广应用的实施意见": ("发改法规〔2026〕195号",),
    "国家发展改革委等部门关于严格执行招标投标法规制度进一步规范招标投标主体行为的若干意见": ("1117号", "发改法规规〔2022〕1117号"),
    "上海市政府采购供应商信息登记管理办法": ("沪财发〔2024〕1号",),
    "外省市进沪建设工程企业信息报送管理规定": ("沪建管〔2015〕330号",),
    "上海市建设工程企业信用评价管理办法": ("沪建建管〔2020〕384号",),
}

# 一条规则里能引用的法规简称；法规条目按这些简称去规则正文里找引用。
SOURCE_SHORTCUTS = ("财政部令第", "国家发展和改革委员会令第", "国务院令第", "上海市人民政府令第")


@dataclass
class ChangeResult:
    """一次状态变更的结果。双人复核接入时，全局变更先停在“待确认”。"""

    item: KnowledgeItem
    pending_approval: bool = False
    approval_id: str | None = None


def _now() -> datetime:
    return datetime.now(UTC)


def _today() -> date:
    return _now().date()


def require_collection(collection: str) -> str:
    if collection not in COLLECTIONS:
        raise invalid(f"未知的知识集合：{collection}", detail="可选：" + "、".join(COLLECTIONS))
    return collection


def require_layer(layer: str) -> str:
    if layer not in LAYERS:
        raise invalid(f"未知的知识层级：{layer}", detail="可选：" + "、".join(LAYERS))
    return layer


def _check_optional(value: str | None, mapping: dict[str, str], what: str) -> str | None:
    if value is None or not str(value).strip():
        return None
    value = str(value).strip()
    if value not in mapping:
        raise invalid(f"未知的{what}：{value}", detail="可选：" + "、".join(mapping))
    return value


# ---------- 条目 ----------


async def create_item(
    session: AsyncSession,
    *,
    collection: str,
    layer: str,
    title: str,
    content: str = "",
    domain: str | None = None,
    project_id: str | None = None,
    source: str | None = None,
    source_url: str | None = None,
    legal_level: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    wording: str | None = None,
    credibility: str | None = None,
    strength: str | None = None,
    project_kind: str | None = None,
    origin: str | None = None,
    file_id: str | None = None,
    segments: list[chunk_service.Segment] | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """新建条目与第一个草稿版本。草稿不参与检索，发布后才生效。"""
    require_collection(collection)
    require_layer(layer)
    title = (title or "").strip()
    if not title:
        raise invalid("条目标题不能为空")
    if layer == "domain" and not (domain or "").strip():
        raise invalid("领域知识要写明所属领域")
    if layer == "project" and not (project_id or "").strip():
        raise invalid("项目知识要写明所属项目")
    wording = _check_optional(wording, WORDINGS, "措辞强度")
    credibility = _check_optional(credibility, CREDIBILITIES, "可信度")
    if effective_from and effective_to and effective_to <= effective_from:
        raise invalid("失效时间要晚于生效时间")

    item = KnowledgeItem(
        collection=collection,
        layer=layer,
        domain=(domain or "").strip() or None,
        project_id=(project_id or "").strip() or None,
        title=title[:300],
        source=(source or "").strip()[:300] or None,
        source_url=(source_url or "").strip()[:500] or None,
        legal_level=(legal_level or "").strip()[:50] or None,
        effective_from=effective_from,
        effective_to=effective_to,
        wording=wording,
        credibility=credibility,
        status="draft",
        strength=(strength or "weak").strip()[:10],
        project_kind=(project_kind or "").strip() or None,
        origin=(origin or "").strip()[:160] or None,
        created_by=user_id(user),
    )
    session.add(item)
    await session.flush()
    version = KnowledgeVersion(
        item_id=item.id,
        version_no=1,
        content=content or "",
        file_id=file_id,
        created_by=user_id(user),
        state="draft",
    )
    session.add(version)
    await session.flush()
    item.current_version_id = version.id
    await _write_segments(session, item, version, segments)
    await session.commit()
    await session.refresh(item)
    await audit(session, user, "knowledge.create", "knowledge_item", item.id, after={"title": item.title})
    return item


async def _write_segments(
    session: AsyncSession,
    item: KnowledgeItem,
    version: KnowledgeVersion,
    segments: list[chunk_service.Segment] | None,
) -> None:
    """给一个版本写分段。规则与术语一条就是一段，其余按句子分段。"""
    rule = parse_rule(version.content) if item.collection == "rule" else None
    if segments is None:
        if item.collection in {"rule", "term"}:
            segments = chunk_service.single_segment(_search_text(item, version.content))
        else:
            segments = chunk_service.segments_of_text(_search_text(item, version.content))
    if rule:
        # 规则分段的条款号记规则编号：命中统计与检索结果都能直接对上规则
        for segment in segments:
            segment.clause_no = rule["id"]
    await chunk_service.replace_segments(
        session,
        item_id=item.id,
        version_id=version.id,
        layer=item.layer,
        domain=item.domain,
        segments=segments,
    )


def _search_text(item: KnowledgeItem, content: str) -> str:
    """规则正文是 YAML，检索要的是人话：编号、名称、类别、等级、依据、判定信号。"""
    if item.collection == "rule":
        rule = parse_rule(content)
        if rule:
            return rule_search_text(rule)
    return content or ""


async def update_item(
    session: AsyncSession,
    item_id: str,
    *,
    content: str | None = None,
    title: str | None = None,
    source: str | None = None,
    source_url: str | None = None,
    legal_level: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    wording: str | None = None,
    credibility: str | None = None,
    domain: str | None = None,
    file_id: str | None = None,
    segments: list[chunk_service.Segment] | None = None,
    user: Any = None,
) -> KnowledgeItem:
    """修改内容，生成新的草稿版本。已发布的那一版不动，发布之前仍然生效。

    只改条目属性（标题、来源、生效时间、措辞强度）时不必发新版本：这些不是内容。
    """
    item = await get_item(session, item_id)
    if item.status in {"deprecated", "replaced"}:
        raise conflict("条目已废止，不能再修改；需要恢复请新建条目")
    changed_meta = False
    for field, value in (
        ("title", title),
        ("source", source),
        ("source_url", source_url),
        ("legal_level", legal_level),
        ("domain", domain),
    ):
        if value is not None and (str(value).strip() or None) != getattr(item, field):
            setattr(item, field, (str(value).strip() or None)[:300])
            changed_meta = True
    if wording is not None:
        item.wording = _check_optional(wording, WORDINGS, "措辞强度")
        changed_meta = True
    if credibility is not None:
        item.credibility = _check_optional(credibility, CREDIBILITIES, "可信度")
        changed_meta = True
    for field, value in (("effective_from", effective_from), ("effective_to", effective_to)):
        if value is not None and value != getattr(item, field):
            setattr(item, field, value)
            changed_meta = True
    if item.effective_from and item.effective_to and item.effective_to <= item.effective_from:
        raise invalid("失效时间要晚于生效时间")

    if content is None and segments is None:
        if not changed_meta:
            raise invalid("没有要修改的内容")
        await session.commit()
        await audit(session, user, "knowledge.update", "knowledge_item", item.id, after={"title": item.title})
        return item

    current = await _current_version(session, item)
    latest = int(
        (await session.execute(select(func.max(KnowledgeVersion.version_no)).where(KnowledgeVersion.item_id == item.id)))
        .scalar_one()
        or 0
    )
    # 旧的草稿版本不再有效：一条条目同一时刻只有一个在审的版本
    for version in (
        await session.execute(
            select(KnowledgeVersion).where(
                KnowledgeVersion.item_id == item.id, KnowledgeVersion.state.in_(("draft", "pending", "approved"))
            )
        )
    ).scalars():
        version.state = "superseded"
    new_version = KnowledgeVersion(
        item_id=item.id,
        version_no=latest + 1,
        content=content if content is not None else (current.content if current else ""),
        file_id=file_id if file_id is not None else (current.file_id if current else None),
        created_by=user_id(user),
        state="draft",
    )
    session.add(new_version)
    await session.flush()
    item.current_version_id = new_version.id
    # 从未发布过的条目回到草稿；已发布过的条目状态不变，正在生效的那一版不受影响
    if item.published_version_id is None:
        item.status = "draft"
    await _write_segments(session, item, new_version, segments)
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.update",
        "knowledge_item",
        item.id,
        before={"version_no": latest},
        after={"version_no": new_version.version_no},
    )
    return item


async def get_item(session: AsyncSession, item_id: str) -> KnowledgeItem:
    item = await session.get(KnowledgeItem, item_id)
    if item is None:
        raise not_found("知识条目", item_id)
    return item


async def _current_version(session: AsyncSession, item: KnowledgeItem) -> KnowledgeVersion | None:
    if not item.current_version_id:
        return None
    return await session.get(KnowledgeVersion, item.current_version_id)


async def _version(session: AsyncSession, item: KnowledgeItem, version_id: str | None) -> KnowledgeVersion:
    version = await session.get(KnowledgeVersion, version_id) if version_id else None
    if version is None or version.item_id != item.id:
        raise not_found("知识条目的版本", version_id or "")
    return version


# ---------- 状态机 ----------


async def submit(
    session: AsyncSession, item_id: str, *, note: str = "", scope: str = "domain", user: Any = None
) -> KnowledgeItem:
    """提交审核。scope=global 表示这是公用知识里的全局规则或法规，发布时要双人复核。"""
    item = await get_item(session, item_id)
    if item.status in {"deprecated", "replaced"}:
        raise conflict("条目已废止，不能再提交审核")
    if scope not in SCOPES:
        raise invalid(f"未知的提交范围：{scope}", detail="可选：" + "、".join(SCOPES))
    version = await _version(session, item, item.current_version_id)
    if version.state != "draft":
        raise conflict("当前版本不在草稿状态，无法提交审核")
    version.state = "pending"
    version.scope = scope
    if item.published_version_id is None:
        item.status = "pending"
    await session.commit()
    await audit(
        session,
        user,
        "knowledge.submit",
        "knowledge_item",
        item.id,
        after={"version_no": version.version_no, "scope": scope, "note": note},
    )
    return item


async def review(
    session: AsyncSession, item_id: str, *, decision: str, note: str = "", user: Any = None
) -> KnowledgeItem:
    """审核当前待审版本。审核人不能是起草人。"""
    if decision not in {"approve", "reject"}:
        raise invalid(f"未知的审核决定：{decision}", detail="可选：approve、reject")
    item = await get_item(session, item_id)
    version = await _version(session, item, item.current_version_id)
    if version.state != "pending":
        raise conflict("当前版本不在待审状态，无法审核")
    reviewer = user_id(user)
    if reviewer and version.created_by and reviewer == version.created_by:
        raise AppError("KB_REVIEW_SELF", "起草人不能审核自己起草的条目", status=409)
    version.state = "approved" if decision == "approve" else "draft"
    if decision == "reject" and item.published_version_id is None:
        item.status = "draft"
    session.add(
        KnowledgeReview(item_id=item.id, version_id=version.id, decision=decision, note=note or "", reviewer=reviewer)
    )
    if decision == "approve":
        item.reviewed_by = reviewer
    await session.commit()
    await audit(
        session,
        user,
        "knowledge.review",
        "knowledge_item",
        item.id,
        after={"decision": decision, "version_no": version.version_no, "note": note},
    )
    return item


async def publish(session: AsyncSession, item_id: str, *, note: str = "", user: Any = None) -> ChangeResult:
    """发布当前已审核通过的版本。全局规则与法规（scope=global）要第二人确认后才生效。"""
    item = await get_item(session, item_id)
    version = await _version(session, item, item.current_version_id)
    if version.state != "approved":
        raise conflict("当前版本还没有通过审核，不能发布")
    if version.scope == "global":
        approval = await request_rule_change(
            session,
            user,
            item.id,
            {"action": "publish", "item_id": item.id, "version_id": version.id, "note": note},
        )
        if approval is not None:
            await audit(
                session, user, "knowledge.publish", "knowledge_item", item.id, result="pending_approval"
            )
            return ChangeResult(item=item, pending_approval=True, approval_id=_approval_id(approval))
    await _publish_now(session, item, version, user=user, note=note)
    return ChangeResult(item=item)


async def _publish_now(
    session: AsyncSession, item: KnowledgeItem, version: KnowledgeVersion, *, user: Any, note: str = ""
) -> None:
    """真正执行发布：老版本退位，新版本生效。"""
    if item.collection == "regulation" and item.effective_from is None:
        raise invalid("法规条目发布前要写明生效时间")
    if item.effective_from is None:
        item.effective_from = _today()
    if item.published_version_id and item.published_version_id != version.id:
        previous = await session.get(KnowledgeVersion, item.published_version_id)
        if previous is not None:
            previous.state = "superseded"
    version.state = "published"
    item.published_version_id = version.id
    item.current_version_id = version.id
    item.status = "published"
    item.published_at = _now()
    item.needs_recheck = False
    item.recheck_reason = None
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.publish",
        "knowledge_item",
        item.id,
        after={"version_no": version.version_no, "note": note},
    )


async def deprecate(
    session: AsyncSession,
    item_id: str,
    *,
    reason: str = "",
    replaced_by: str | None = None,
    user: Any = None,
) -> ChangeResult:
    """废止：只废止不删除。写了替代条目就记为被替代，并让关联规则进入待复核。"""
    item = await get_item(session, item_id)
    if item.status != "published":
        raise conflict("只有已发布的条目才能废止")
    if replaced_by:
        replacement = await get_item(session, replaced_by)
        if replacement.id == item.id:
            raise invalid("替代条目不能是它自己")
    last_scope = await _last_scope(session, item)
    if last_scope == "global":
        approval = await request_rule_change(
            session,
            user,
            item.id,
            {
                "action": "deprecate",
                "item_id": item.id,
                "reason": reason,
                "replaced_by": replaced_by,
            },
        )
        if approval is not None:
            await audit(
                session, user, "knowledge.deprecate", "knowledge_item", item.id, result="pending_approval"
            )
            return ChangeResult(item=item, pending_approval=True, approval_id=_approval_id(approval))
    await _deprecate_now(session, item, reason=reason, replaced_by=replaced_by, user=user)
    return ChangeResult(item=item)


async def _deprecate_now(
    session: AsyncSession, item: KnowledgeItem, *, reason: str, replaced_by: str | None, user: Any
) -> None:
    item.status = "replaced" if replaced_by else "deprecated"
    item.replaced_by = replaced_by
    if item.effective_to is None:
        item.effective_to = _today()
    await session.commit()
    await session.refresh(item)
    await audit(
        session,
        user,
        "knowledge.deprecate",
        "knowledge_item",
        item.id,
        before={"status": "published"},
        after={"status": item.status, "reason": reason, "replaced_by": replaced_by},
    )
    if item.collection == "regulation":
        await mark_related_rules_for_recheck(session, item, reason=reason, user=user)


async def _last_scope(session: AsyncSession, item: KnowledgeItem) -> str:
    """最近一次提交时声明的范围：全局规则与法规的废止也要双人复核。"""
    version = await _version(session, item, item.published_version_id or item.current_version_id)
    return version.scope if version else "domain"


def _approval_id(approval: Any) -> str | None:
    if isinstance(approval, dict):
        return approval.get("id")
    return getattr(approval, "id", None)


async def apply_rule_change(session: AsyncSession, payload: dict, approver: Any) -> None:
    """双人复核的第二人确认后，平台组回调这里执行申请里的变更。"""
    item = await get_item(session, payload.get("item_id", ""))
    action = payload.get("action")
    if action == "publish":
        version = await _version(session, item, payload.get("version_id"))
        if version.state != "approved":
            raise conflict("申请里的版本已经不是待发布状态")
        await _publish_now(session, item, version, user=approver, note=payload.get("note", ""))
    elif action == "deprecate":
        await _deprecate_now(
            session,
            item,
            reason=payload.get("reason", ""),
            replaced_by=payload.get("replaced_by"),
            user=approver,
        )
    else:
        raise invalid(f"未知的变更类型：{action}")


register_rule_change_handler(apply_rule_change)


# ---------- 法规失效 → 关联规则待复核 ----------


def aliases_of(item: KnowledgeItem) -> list[str]:
    """一个条目在规则依据里可能出现的写法：全称、简称、文号。"""
    names: list[str] = []
    title = (item.title or "").strip().strip("《》")
    if title:
        names.append(title)
        if title.startswith("中华人民共和国"):
            names.append(title[len("中华人民共和国") :])
    if item.source:
        source = item.source.strip()
        names.append(source)
        for prefix in SOURCE_SHORTCUTS:
            if source.startswith(prefix):
                names.append(source[len(prefix) :])
    for alias in REGULATION_ALIASES.get(title, ()):
        names.append(alias)
    # 去掉重复与过短的名字，免得把“通知”这类词当成法规
    return [name for name in dict.fromkeys(names) if len(name) >= 4]


async def related_rules(session: AsyncSession, item: KnowledgeItem) -> list[KnowledgeItem]:
    """引用了这个条目的规则：按简称在规则正文里找。"""
    aliases = aliases_of(item)
    if not aliases:
        return []
    stmt = (
        select(KnowledgeItem)
        .join(KnowledgeVersion, KnowledgeVersion.item_id == KnowledgeItem.id)
        .where(
            KnowledgeItem.collection == "rule",
            or_(*[KnowledgeVersion.content.ilike(f"%{alias}%") for alias in aliases]),
        )
        .distinct()
    )
    return list((await session.execute(stmt)).scalars())


async def mark_related_rules_for_recheck(
    session: AsyncSession, item: KnowledgeItem, *, reason: str = "", user: Any = None
) -> list[str]:
    """法规失效：把引用它的规则标成待复核，写明原因。规则本身不自动改，等人来看。"""
    rules = await related_rules(session, item)
    marked: list[str] = []
    for rule in rules:
        rule.needs_recheck = True
        rule.recheck_reason = f"依据的法规《{item.title}》已失效" + (f"（{reason}）" if reason else "") + "，请复核"
        marked.append(rule.id)
    if marked:
        await session.commit()
        await audit(
            session,
            user,
            "knowledge.recheck",
            "knowledge_item",
            item.id,
            after={"rules": marked, "reason": reason},
        )
    return marked


# ---------- 查询 ----------


async def list_items(
    session: AsyncSession,
    *,
    collection: str | None = None,
    layer: str | None = None,
    domain: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
    q: str | None = None,
    project_kind: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[KnowledgeItem], int]:
    """按集合、层级、领域、项目、状态、关键词分页列出条目。"""
    if collection:
        require_collection(collection)
    if layer:
        require_layer(layer)
    stmt = select(KnowledgeItem)
    count_stmt = select(func.count()).select_from(KnowledgeItem)
    filters = []
    if collection:
        filters.append(KnowledgeItem.collection == collection)
    if layer:
        filters.append(KnowledgeItem.layer == layer)
    if domain:
        filters.append(KnowledgeItem.domain == domain)
    if project_id:
        filters.append(KnowledgeItem.project_id == project_id)
    if project_kind:
        filters.append(KnowledgeItem.project_kind == project_kind)
    if status:
        if status not in STATUSES:
            raise invalid(f"未知的条目状态：{status}", detail="可选：" + "、".join(STATUSES))
        filters.append(KnowledgeItem.status == status)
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
        stmt.order_by(KnowledgeItem.updated_at.desc(), KnowledgeItem.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return list((await session.execute(stmt)).scalars()), total


async def collection_counts(session: AsyncSession) -> list[dict]:
    """六个集合与各层级的条目数；没有数据的集合也返回，条数为 0。"""
    rows = await session.execute(
        select(KnowledgeItem.collection, KnowledgeItem.layer, func.count()).group_by(
            KnowledgeItem.collection, KnowledgeItem.layer
        )
    )
    counts: dict[tuple[str, str], int] = {(row[0], row[1]): int(row[2]) for row in rows.all()}
    published_rows = await session.execute(
        select(KnowledgeItem.collection, func.count())
        .where(KnowledgeItem.status == "published")
        .group_by(KnowledgeItem.collection)
    )
    published = {row[0]: int(row[1]) for row in published_rows.all()}
    out = []
    for key, label in COLLECTIONS.items():
        layers = {layer: counts.get((key, layer), 0) for layer in LAYERS}
        out.append(
            {
                "key": key,
                "label": label,
                "count": sum(layers.values()),
                "published": published.get(key, 0),
                "layers": layers,
            }
        )
    return out


async def review_queue(session: AsyncSession, *, page: int = 1, page_size: int = 20) -> tuple[list[dict], int]:
    """待审列表：当前版本处于待审状态的条目。"""
    stmt = (
        select(KnowledgeItem, KnowledgeVersion)
        .join(KnowledgeVersion, KnowledgeVersion.id == KnowledgeItem.current_version_id)
        .where(KnowledgeVersion.state == "pending")
        .order_by(KnowledgeVersion.created_at.asc())
    )
    rows = list((await session.execute(stmt)).all())
    total = len(rows)
    window = rows[(page - 1) * page_size : page * page_size]
    return [
        {
            "item": item,
            "version": version,
        }
        for item, version in window
    ], total


async def item_detail(session: AsyncSession, item_id: str) -> dict:
    """条目详情：条目本身、当前版本、已发布版本、历史版本、审核记录、关联规则。"""
    item = await get_item(session, item_id)
    versions = list(
        (
            await session.execute(
                select(KnowledgeVersion)
                .where(KnowledgeVersion.item_id == item.id)
                .order_by(KnowledgeVersion.version_no.desc())
            )
        ).scalars()
    )
    reviews = list(
        (
            await session.execute(
                select(KnowledgeReview).where(KnowledgeReview.item_id == item.id).order_by(KnowledgeReview.at.desc())
            )
        ).scalars()
    )
    rules = await related_rules(session, item) if item.collection == "regulation" else []
    return {
        "item": item,
        "current_version": next((v for v in versions if v.id == item.current_version_id), None),
        "published_version": next((v for v in versions if v.id == item.published_version_id), None),
        "versions": versions,
        "reviews": reviews,
        "related_rules": rules,
    }


# ---------- 给种子用：直接发布 ----------


async def publish_seeded(session: AsyncSession, item: KnowledgeItem, version: KnowledgeVersion) -> None:
    """种子入库：规则与术语直接发布。

    种子来自代码仓库里的规则包与术语表，随代码评审，所以不产生审核记录；
    法规一律待审，走完整的提交、审核、发布流程。
    """
    if item.effective_from is None:
        item.effective_from = _today()
    version.state = "published"
    item.published_version_id = version.id
    item.current_version_id = version.id
    item.status = "published"
    item.published_at = _now()
    await session.flush()
