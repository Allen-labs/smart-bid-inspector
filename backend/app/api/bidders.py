"""投标人档案。投标文件必须挂在某一家投标人名下。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import counts_by, guard_bidder, guard_project
from app.core.db import get_session
from app.core.errors import conflict
from app.models import Bidder, Document, Project
from app.schemas.material import BidderCreate, BidderOut, Page

router = APIRouter(tags=["bidders"])


async def _to_out(session: AsyncSession, rows: list[Bidder]) -> list[BidderOut]:
    counts = await counts_by(session, Document.bidder_id, [b.id for b in rows])
    return [
        BidderOut.model_validate(b, from_attributes=True).model_copy(update={"document_count": counts.get(b.id, 0)})
        for b in rows
    ]


@router.get("/projects/{project_id}/bidders", response_model=Page[BidderOut])
async def list_bidders(
    project: Project = Depends(guard_project), session: AsyncSession = Depends(get_session)
) -> Page[BidderOut]:
    project_id = project.id
    stmt = select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.created_at)
    rows = list((await session.execute(stmt)).scalars())
    return Page(items=await _to_out(session, rows), total=len(rows))


@router.post("/projects/{project_id}/bidders", response_model=BidderOut, status_code=201)
async def create_bidder(
    body: BidderCreate, project: Project = Depends(guard_project), session: AsyncSession = Depends(get_session)
) -> BidderOut:
    project_id = project.id
    bidder = Bidder(project_id=project_id, **body.model_dump(exclude_unset=True))
    session.add(bidder)
    await session.commit()
    return (await _to_out(session, [bidder]))[0]


class BidderBatchIn(BaseModel):
    """批量建档：一次带上多家的名称。同名的不重复建，已存在的原样返回。

    请求体字段名与前端的调用约定一致（bidders），改动要同步改前端。
    """

    bidders: list[BidderCreate] = Field(min_length=1, max_length=200)


class BidderBatchOut(BaseModel):
    created: list[BidderOut]
    existing: list[BidderOut]


@router.post("/projects/{project_id}/bidders/batch", response_model=BidderBatchOut, status_code=201)
async def create_bidders_batch(
    body: BidderBatchIn, project: Project = Depends(guard_project), session: AsyncSession = Depends(get_session)
) -> BidderBatchOut:
    """整文件夹拖入时一次把各家投标人建好。

    按名称去重：项目里已经有了的同名投标人放进 existing，不重复建、也不改它原来的资料；
    同名出现两次的只建一条。整批要么都进、要么都不进（同一事务）。
    """
    project_id = project.id
    current = {
        bidder.name.strip(): bidder
        for bidder in (await session.execute(select(Bidder).where(Bidder.project_id == project_id))).scalars()
    }
    created: list[Bidder] = []
    existing: list[Bidder] = []
    seen: set[str] = set()
    for item in body.bidders:
        name = item.name.strip()
        if not name or name in seen:
            continue
        seen.add(name)
        hit = current.get(name)
        if hit is not None:
            existing.append(hit)
            continue
        bidder = Bidder(
            project_id=project_id,
            name=name,
            credit_code=item.credit_code,
            package_no=item.package_no,
            note=item.note,
        )
        session.add(bidder)
        created.append(bidder)
    await session.commit()
    return BidderBatchOut(
        created=await _to_out(session, created),
        existing=await _to_out(session, existing),
    )


@router.put("/bidders/{bidder_id}", response_model=BidderOut)
async def update_bidder(
    body: BidderCreate, bidder: Bidder = Depends(guard_bidder), session: AsyncSession = Depends(get_session)
) -> BidderOut:
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(bidder, key, value)
    await session.commit()
    return (await _to_out(session, [bidder]))[0]


@router.delete("/bidders/{bidder_id}", status_code=204)
async def delete_bidder(bidder: Bidder = Depends(guard_bidder), session: AsyncSession = Depends(get_session)) -> None:
    bidder_id = bidder.id
    used = await counts_by(session, Document.bidder_id, [bidder_id])
    if used:
        raise conflict("该投标人名下还有投标文件，不能删除", detail=f"文件数 {used[bidder_id]}")
    await session.delete(bidder)
    await session.commit()
