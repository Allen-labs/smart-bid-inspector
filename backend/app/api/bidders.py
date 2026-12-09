"""投标人档案。投标文件必须挂在某一家投标人名下。"""

from __future__ import annotations

from fastapi import APIRouter, Depends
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
