"""统一文档模型。

所有解析器的输出都收敛到这里。前端高亮、引文校验、要求抽取都依赖它。
页码一律用物理页序；坐标用 PDF 原始坐标（左下原点）。
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

BlockKind = Literal["title", "paragraph", "table", "image", "header", "footer"]


class Block(BaseModel):
    page_no: int
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    kind: BlockKind = "paragraph"
    text: str = ""
    table: list[list[str]] | None = None
    clause_no: str | None = None
    confidence: float = 1.0


class Page(BaseModel):
    page_no: int
    width: float = 0.0
    height: float = 0.0
    has_text_layer: bool = True
    ocr_used: bool = False
    block_count: int = 0


class DocMetadata(BaseModel):
    author: str | None = None
    last_modified_by: str | None = None
    company: str | None = None
    created: str | None = None
    modified: str | None = None
    application: str | None = None
    app_version: str | None = None
    producer: str | None = None
    title: str | None = None
    rsid_count: int = 0
    rsid_set: list[str] = Field(default_factory=list)  # Word 编辑会话标识，投标文件审查比对用
    custom_props: dict[str, str] = Field(default_factory=dict)


class ParsedDocument(BaseModel):
    path: str
    mime: str
    page_count: int
    has_coordinates: bool = True
    pages: list[Page] = Field(default_factory=list)
    blocks: list[Block] = Field(default_factory=list)
    metadata: DocMetadata = Field(default_factory=DocMetadata)
