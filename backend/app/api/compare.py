"""投标文件比对：把两家或三家投标文件的段落对齐，供界面左右（并排）对照。"""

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
MAX_BIDDERS = 3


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


def _best_match(unit, grams, pool: list) -> tuple[object | None, float, Loaded | None]:
    """在一家投标人的段落里找与基准段最相近的一段；没有达到门槛就返回空。"""
    best, best_score, file_best = None, 0.0, None
    for other, other_grams, other_file in pool:
        if not 0.6 <= len(unit.text) / max(1, len(other.text)) <= 1.6:
            continue
        score = mid._jaccard(grams, other_grams)
        if score > best_score:
            best, best_score, file_best = other, score, other_file
    if best is None or file_best is None or best_score < PARTIAL:
        return None, 0.0, None
    return best, best_score, file_best


@router.get("/projects/{project_id}/compare")
async def compare_bidders(
    project: Project = Depends(guard_project),
    bidders: str = Query(..., description="两家或三家投标人 id，逗号分隔"),
    limit: int = Query(40, ge=1, le=200),
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    project_id = project.id
    ids = [item.strip() for item in bidders.split(",") if item.strip()]
    if len(ids) not in (2, MAX_BIDDERS) or len(set(ids)) != len(ids):
        raise invalid("投标文件比对需要选择两家或三家不同的投标人")

    rows = list((await session.execute(select(Bidder).where(Bidder.id.in_(ids)))).scalars())
    if len(rows) != len(ids):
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

    pools = {bidder_id: _units_of(files[bidder_id], template) for bidder_id in ids}
    base = pools[ids[0]]
    others = [(bidder_id, pools[bidder_id]) for bidder_id in ids[1:]]

    rows_out = []
    for unit_a, grams_a, file_a in base:
        matched: dict[str, tuple[object, float, Loaded]] = {}
        for bidder_id, pool in others:
            unit, score, loaded = _best_match(unit_a, grams_a, pool)
            if unit is not None and loaded is not None:
                matched[bidder_id] = (unit, score, loaded)
        if not matched:
            continue

        if len(ids) == 2:
            # 两家：保持原有 a/b/similarity 结构，前端既有页面不用改
            unit_b, score_b, file_b = matched[ids[1]]
            rows_out.append({"a": _side(unit_a, file_a), "b": _side(unit_b, file_b), "similarity": round(score_b, 3)})
            continue

        # 三家：三家并排，每家一列；没匹配上的列留空，逐家相似度单独给出
        row = {
            "a": _side(unit_a, file_a),
            "b": _side(matched[ids[1]][0], matched[ids[1]][2]) if ids[1] in matched else None,
            "c": _side(matched[ids[2]][0], matched[ids[2]][2]) if ids[2] in matched else None,
            "similarities": {bidder_id: round(item[1], 3) for bidder_id, item in matched.items()},
        }
        row["similarity"] = round(sum(item[1] for item in matched.values()) / len(matched), 3)
        rows_out.append(row)

    rows_out.sort(key=lambda item: -item["similarity"])
    return {
        "bidders": [{"id": bidder_id, "name": names[bidder_id]} for bidder_id in ids],
        "thresholds": {"high": HIGH, "partial": PARTIAL},
        "rows": rows_out[:limit],
        "total": len(rows_out),
    }
