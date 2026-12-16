"""规则库：规则包里的每一条规则，带上规则库里的启停、强度与真实命中。

规则内容（编号、名称、等级、依据）以领域包为准；启停、强度、有效期是规则库里的设置，
分析引擎每次运行都照此执行（见 app/inspection/rule_state.py）。
命中次数从各项目最近一次分析里数出来，不另设计数器，所以不会和项目里看到的线索对不上。
"""

from __future__ import annotations

from collections import Counter

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.workbench import _latest_runs
from app.auth.access import project_ids_for
from app.core import db
from app.inspection import rule_templates as template_service
from app.inspection.packs import default_pack_id
from app.inspection.rules import MidRule, Rule, load_mid_config, load_pre_rules
from app.knowledge import rules as rule_service
from app.knowledge.models import KnowledgeItem
from app.models import Finding, RuleTemplate

router = APIRouter(prefix="/rules", tags=["rules"])


class RuleUpdate(BaseModel):
    enabled: bool | None = None
    strength: str | None = None


def _user(request: Request):
    return getattr(request.state, "user", None)


async def _hit_counts(session: AsyncSession, visible: list[str] | None) -> dict[str, int]:
    """各规则在最近一次分析里的命中数：每个项目每个阶段只看最近一次完成的那次，已排除的不算。"""
    counts: Counter = Counter()
    for stage in ("pre", "mid"):
        runs = await _latest_runs(session, visible, stage)
        if not runs:
            continue
        rows = await session.execute(
            select(Finding.rule_id, Finding.channel).where(Finding.run_id.in_([run.id for run in runs]))
        )
        for rule_id, channel in rows.all():
            if rule_id and channel != "excluded":
                counts[rule_id] += 1
    return dict(counts)


def _view(rule: Rule | MidRule, stage: str, entry: tuple[KnowledgeItem, str] | None, hits: dict[str, int]) -> dict:
    item = entry[0] if entry else None
    return {
        "code": rule.id,
        "stage": stage,
        "category": rule.category,
        "category_name": rule.category_name,
        "name": rule.name,
        "grade": rule.grade,
        "basis": rule.basis,
        "patterns": [pattern.pattern for pattern in getattr(rule, "patterns", ())],
        "pack_strength": rule.strength,
        # 生效的强度与启停：规则库里设过就是规则库的，没设过就是规则包的默认值
        "strength": item.strength if item is not None and item.strength else rule.strength,
        "enabled": bool(item.enabled) if item is not None else True,
        "effective_from": item.effective_from.isoformat() if item is not None and item.effective_from else None,
        "effective_to": item.effective_to.isoformat() if item is not None and item.effective_to else None,
        "statutory": bool(getattr(rule, "statutory", False)),
        "model_review": bool(getattr(rule, "model_review", False)),
        "needs": getattr(rule, "needs", "") or "",
        "note": getattr(rule, "note", "") or "",
        "hits": hits.get(rule.id, 0),
        "in_library": item is not None,
    }


async def _library_view(session: AsyncSession, visible: list[str] | None, stage: str | None) -> list[dict]:
    library = await rule_service.library(session)
    hits = await _hit_counts(session, visible)
    rows = [("pre", rule) for rule in load_pre_rules()] + [("mid", rule) for rule in load_mid_config().rules.values()]
    return [_view(rule, row_stage, library.get(rule.id), hits) for row_stage, rule in rows if stage in (None, row_stage)]


@router.get("")
async def list_rules(request: Request, stage: str | None = None, session: AsyncSession = Depends(db.get_session)) -> dict:
    """规则库全貌：招标文件规则与投标文件规则，各条现在的启停、强度与最近一次分析的命中数。"""
    visible = await project_ids_for(session, _user(request))
    items = await _library_view(session, visible, stage)
    return {
        "items": items,
        "total": len(items),
        "pack": default_pack_id(),
        "version": load_mid_config().version,
        "counts": {
            "pre": sum(1 for item in items if item["stage"] == "pre"),
            "mid": sum(1 for item in items if item["stage"] == "mid"),
            "disabled": sum(1 for item in items if not item["enabled"]),
        },
    }


@router.put("/{code}")
async def update_rule(code: str, body: RuleUpdate, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """停用、启用或调整一条规则的强度。下一次分析起照此执行；已经出的结论与报告不变。"""
    await rule_service.update_by_code(session, code, enabled=body.enabled, strength=body.strength, user=_user(request))
    visible = await project_ids_for(session, _user(request))
    return next(item for item in await _library_view(session, visible, None) if item["code"] == code)


# ---------- 规则模板 ----------


class TemplateNLBody(BaseModel):
    text: str = ""
    name: str = ""


@router.get("/templates")
async def list_templates(session: AsyncSession = Depends(db.get_session)) -> dict:
    rows = await template_service.list_templates(session)
    await session.commit()
    items = []
    for row in rows:
        enabled, strong = template_service.template_counts(row.rules or {})
        items.append(
            {
                "id": row.id,
                "name": row.name,
                "description": row.description,
                "builtin": row.builtin,
                "rules": row.rules or {},
                "enabled_count": enabled,
                "strong_count": strong,
                "updated_at": row.created_at.isoformat() if row.created_at else None,
            }
        )
    return {"items": items, "total": len(items)}


@router.post("/templates/nl", status_code=201)
async def create_template_from_text(body: TemplateNLBody, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """用一段自然语言生成规则模板：智能解析关注的规则/类别、停用与强度，再保存为可选模板。"""
    try:
        parsed = template_service.parse_natural_template(body.text, body.name)
    except ValueError as exc:
        raise invalid(str(exc)) from None
    import uuid

    row = RuleTemplate(
        id=uuid.uuid4().hex,
        name=parsed["name"],
        description=parsed["description"],
        rules=parsed["rules"],
        builtin=False,
        created_by=getattr(_user(request), "username", None),
    )
    session.add(row)
    await session.commit()
    enabled, strong = template_service.template_counts(row.rules or {})
    return {
        "id": row.id,
        "name": row.name,
        "description": row.description,
        "builtin": False,
        "rules": row.rules,
        "enabled_count": enabled,
        "strong_count": strong,
    }
