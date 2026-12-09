"""知识库的请求与响应模型。字段与前端约定一致，不多不少。"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict

CollectionKey = Literal["regulation", "rule", "standard", "example"]


class CollectionOut(BaseModel):
    """一个集合与其中的知识条数。"""

    key: str
    label: str
    count: int


class KnowledgeDocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    collection: str
    title: str
    source: str | None
    legal_level: str | None
    effective_from: date | None
    effective_to: date | None
    status: str
    chunk_count: int
    created_at: datetime


class DocumentPage(BaseModel):
    """列表接口统一返回 {items, total}。"""

    items: list[KnowledgeDocumentOut]
    total: int


class SearchHit(BaseModel):
    """一条检索结果：带条款号、页码、坐标，前端可以直接回到原文高亮。"""

    chunk_id: str
    document_id: str
    document_title: str
    collection: str
    clause_no: str | None
    page_no: int
    bbox: list[float] | None
    text: str
    score: float
    source: str | None
