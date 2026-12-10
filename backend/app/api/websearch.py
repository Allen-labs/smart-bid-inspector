"""全网检索的 HTTP 层：检索状态、单次检索、按投标人检索并落线索。

这一层只做三件事：解析请求、调用 app/external/websearch.py 的业务函数、把结果拼成前端要的形状。
出网判断、检索源选择、留痕都在 websearch 模块里，这里不重写。

如实说明：
- 检索到的是公开网页摘要，是「线索」不是已确认的事实：这里落的外部事实一律是未分析层级，
  不参与关系推理，报告里引用时必须带原文链接；
- 没有任何检索源可用（网关离线、未配置、缺凭据）时返回 409 WEB_SEARCH_UNAVAILABLE，
  而不是假装检索成功；单次查询的临时失败（超时、连不上）照常返回，由界面展示原因。
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.service import record
from app.core import db
from app.core.errors import AppError, invalid, not_found
from app.external import access, websearch
from app.external.clock import now_utc
from app.external.models import LEVEL_UNVERIFIED, ExternalFact
from app.models import Bidder, Project

log = logging.getLogger("inspector")

router = APIRouter(tags=["websearch"])

# 每家投标人固定检索这两类信息：中标记录与股权控制关系
LOOKUP_QUERIES = ("中标 公告", "股东 实际控制人")
MAX_FACT_RESULTS = 10  # 每家投标人存进外部事实的线索条数上限
MAX_FACT_SNIPPET = 200


def _user(request: Request):
    """当前登录用户；审计与业务函数都认这个对象。"""
    return getattr(request.state, "user", None)


def _hit_payload(hit: websearch.SearchHit) -> dict:
    return {
        "title": hit.title,
        "url": hit.url,
        "snippet": hit.snippet,
        "site": hit.site,
        "published": hit.published,
    }


class WebSearchRequest(BaseModel):
    """单次检索的入参。"""

    query: str = Field(min_length=1, max_length=200)
    project_id: str | None = Field(default=None, max_length=32)
    count: int = Field(default=8, ge=1, le=10)


class WebLookupRequest(BaseModel):
    """按投标人检索的入参：不填就检索项目里的全部投标人。"""

    bidder_ids: list[str] | None = None


def _unavailable(outcome: websearch.SearchOutcome) -> bool:
    """这个失败是「当前环境就没有检索能力」：要转成 409，而不是假装检索了一次。"""
    return not outcome.ok and outcome.reason in websearch.CONFIG_REASONS


@router.get("/web-search/status")
async def web_search_status(session: AsyncSession = Depends(db.get_session)) -> dict:
    """检索能力现在的样子：联网网关模式、各检索源是否可用与原因。"""
    return await websearch.status(session)


@router.post("/web-search")
async def run_web_search(
    body: WebSearchRequest,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """按关键词检索一次公开网页。带项目编号时要先过项目数据范围。"""
    if body.project_id:
        await access.ensure_project(session, access.actor_of(request), body.project_id)
        if await session.get(Project, body.project_id) is None:
            raise not_found("项目", body.project_id)
    outcome = await websearch.web_search(
        body.query,
        session=session,
        user=_user(request),
        project_id=body.project_id,
        count=body.count,
    )
    # 出网留痕要落库；检索本身不写业务表
    await session.commit()
    if _unavailable(outcome):
        raise AppError("WEB_SEARCH_UNAVAILABLE", outcome.error, status=409, detail=outcome.reason)
    return {
        "ok": outcome.ok,
        "backend": outcome.backend,
        "hits": [_hit_payload(hit) for hit in outcome.hits],
        "error": outcome.error,
        "reason": outcome.reason,
        "checked_at": now_utc().isoformat(),
    }


@router.post("/projects/{project_id}/web-lookup")
async def project_web_lookup(
    project_id: str,
    body: WebLookupRequest,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """按投标人检索公开网页：每家固定查「中标 公告」与「股东 实际控制人」两类。

    每家投标人落一条外部事实，层级固定是未分析：网页摘要是线索，
    不参与关系推理，也不得直接写进结论。检索能力不可用时返回 409。
    """
    actor = access.actor_of(request)
    await access.ensure_project(session, actor, project_id)
    if await session.get(Project, project_id) is None:
        raise not_found("项目", project_id)
    stmt = select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.created_at, Bidder.id)
    bidders = list((await session.execute(stmt)).scalars())
    if body.bidder_ids:
        wanted = {str(item) for item in body.bidder_ids}
        bidders = [row for row in bidders if row.id in wanted]
        if not bidders:
            raise invalid("指定的投标人不存在或不在项目里")
    user = _user(request)
    now = now_utc()
    items: list[dict] = []
    backend_name = ""
    total_hits = 0
    for bidder in bidders:
        queries = [f"{bidder.name} {tail}" for tail in LOOKUP_QUERIES]
        outcomes = [
            await websearch.web_search(
                query, session=session, user=user, project_id=project_id, count=6
            )
            for query in queries
        ]
        if all(not outcome.ok for outcome in outcomes) and any(_unavailable(outcome) for outcome in outcomes):
            message = outcomes[0].error or "还没有可用的检索源"
            raise AppError("WEB_SEARCH_UNAVAILABLE", message, status=409)
        hits: list[websearch.SearchHit] = []
        seen_urls: set[str] = set()
        for outcome in outcomes:
            if outcome.ok and not backend_name:
                backend_name = outcome.backend
            for hit in outcome.hits:
                if hit.url in seen_urls:
                    continue
                seen_urls.add(hit.url)
                hits.append(hit)
        errors = "；".join(outcome.error for outcome in outcomes if outcome.error and not outcome.ok)
        facts = {
            "queries": queries,
            "results": [
                {
                    "title": hit.title,
                    "url": hit.url,
                    "snippet": hit.snippet[:MAX_FACT_SNIPPET],
                    "site": hit.site,
                }
                for hit in hits[:MAX_FACT_RESULTS]
            ],
            "notice": websearch.FACT_NOTICE,
        }
        session.add(
            ExternalFact(
                project_id=project_id,
                bidder_id=bidder.id,
                verifier_id="web-search",
                level=LEVEL_UNVERIFIED,
                source=(backend_name or "web-search")[:300],
                queried_at=now,
                data_as_of=now.date().isoformat(),
                facts=facts,
                job_id=None,
            )
        )
        total_hits += len(hits)
        items.append(
            {
                "bidder_id": bidder.id,
                "bidder_name": bidder.name,
                "ok": bool(hits),
                "hits": [_hit_payload(hit) for hit in hits[:MAX_FACT_RESULTS]],
                "error": errors,
            }
        )
    await record(
        session,
        user,
        "web.lookup",
        "project",
        project_id,
        None,
        {"bidders": len(bidders), "backend": backend_name, "hits": total_hits},
        ip=access.client_ip(request),
    )
    await session.commit()
    return {"checked_at": now.isoformat(), "backend": backend_name, "items": items}
