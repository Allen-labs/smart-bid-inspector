"""投标文件比对：把两家投标文件的段落对齐，供界面左右对照。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.utils import guard_project
from app.core import db
from app.core.config import get_settings
from app.core.errors import invalid, not_found
from app.inspection import mid
from app.inspection.common import Loaded
from app.inspection.units import split_units
from app.models import Bidder, Document, Project
from app.pipeline.parsing import parse

router = APIRouter(tags=["compare"])

MIN_LENGTH = 40  # 太短的段落不参与比对
HIGH = 0.85
PARTIAL = 0.6


def _units_of(loaded_files: list[Loaded], template: set[str]) -> list:
    """把一家投标人的全部投标文件拆成可比的段落（排除招标文件里的模板段落）。

    每段带上所在的文件，界面上“查看原文”才能打开原件并高亮到位置。
    """
    collected = []
    for loaded in loaded_files:
        try:
            parsed = parse(loaded.path)
        except Exception:  # noqa: BLE001 - 单份失败跳过
            continue
        for unit in split_units(parsed, min_length=MIN_LENGTH):
            if mid._norm(unit.text) not in template:
                collected.append((unit, mid._grams(unit.text), loaded))
    return collected


def _side(unit, loaded: Loaded) -> dict:
    return {
        "text": unit.text[:400],
        "page_no": unit.page_no,
        "bidder_id": loaded.bidder_id,
        "document_id": loaded.document_id,
        "file_name": loaded.file_name,
        "bbox": list(unit.bbox) if unit.bbox else None,
    }


@router.get("/projects/{project_id}/compare")
async def compare_bidders(
    project: Project = Depends(guard_project),
    bidders: str = Query(..., description="两个投标人 id，逗号分隔"),
    limit: int = Query(40, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    project_id = project.id
    ids = [item.strip() for item in bidders.split(",") if item.strip()]
    if len(ids) != 2 or ids[0] == ids[1]:
        raise invalid("投标文件比对需要选择两家不同的投标人")

    rows = list((await session.execute(select(Bidder).where(Bidder.id.in_(ids)))).scalars())
    if len(rows) != 2:
        raise not_found("投标人", ",".join(ids))
    names = {row.id: row.name for row in rows}

    documents = list(
        (
            await session.execute(select(Document).where(Document.project_id == project_id, Document.role == "bid"))
        ).scalars()
    )
    settings = get_settings()
    files: dict[str, list[Loaded]] = {bidder_id: [] for bidder_id in ids}
    for document in documents:
        if document.bidder_id in files:
            files[document.bidder_id].append(
                Loaded(
                    document_id=document.id,
                    file_name=document.file_name,
                    title=document.title,
                    role=document.role,
                    path=settings.data_dir / document.storage_path,
                    bidder_id=document.bidder_id,
                    bidder_name=names.get(document.bidder_id or ""),
                )
            )

    # 招标文件里的段落是强制照录内容，不参与比对
    template: set[str] = set()
    tender_docs = list(
        (
            await session.execute(select(Document).where(Document.project_id == project_id, Document.role == "tender"))
        ).scalars()
    )
    for document in tender_docs:
        try:
            template.update(
                mid._norm(unit.text) for unit in split_units(parse(settings.data_dir / document.storage_path))
            )
        except Exception:  # noqa: BLE001 - 模板取不到不影响比对
            continue

    left = _units_of(files[ids[0]], template)
    right = _units_of(files[ids[1]], template)
    rows_out = []
    for unit_a, grams_a, file_a in left:
        best, best_score, file_best = None, 0.0, None
        for unit_b, grams_b, file_b in right:
            if not 0.6 <= len(unit_a.text) / max(1, len(unit_b.text)) <= 1.6:
                continue
            score = mid._jaccard(grams_a, grams_b)
            if score > best_score:
                best, best_score, file_best = unit_b, score, file_b
        if best is None or file_best is None or best_score < PARTIAL:
            continue
        rows_out.append({"a": _side(unit_a, file_a), "b": _side(best, file_best), "similarity": round(best_score, 3)})
    rows_out.sort(key=lambda item: -item["similarity"])
    return {
        "bidders": [{"id": bidder_id, "name": names[bidder_id]} for bidder_id in ids],
        "thresholds": {"high": HIGH, "partial": PARTIAL},
        "rows": rows_out[:limit],
        "total": len(rows_out),
    }
