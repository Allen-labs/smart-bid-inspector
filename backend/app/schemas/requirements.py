"""招标要求清单的请求与响应模型（契约 §3.4）。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RequirementConflictOut(BaseModel):
    """一条要求冲突。kind_label 是界面展示的中文说法，来自 conflicts.KIND_LABELS。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    kind_label: str = ""
    requirement_ids: list[str] = Field(default_factory=list)
    detail: str = ""
    status: str  # open | resolved


class RequirementOut(BaseModel):
    """清单里的一条要求，带上它当前涉及的未处理冲突。"""

    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    marker: str | None = None
    text: str
    consequence: str | None = None
    page_no: int
    bbox: list[float] | None = None
    document_id: str
    priority: int | None = None
    source: str  # extracted | manual
    conflicts: list[RequirementConflictOut] = Field(default_factory=list)


class RequirementPatch(BaseModel):
    """人工修订一条要求：改哪几项带哪几项。人工修订后重新抽取时这行保留。"""

    text: str | None = Field(default=None, min_length=1, max_length=2000)
    kind: str | None = Field(default=None, min_length=1, max_length=20)
    marker: str | None = Field(default=None, max_length=10)
    consequence: str | None = Field(default=None, max_length=100)


class RequirementResolve(BaseModel):
    """标记一条冲突已处理：写明怎么处理的，谁处理的由登录用户决定。"""

    conflict_id: str = Field(min_length=1, max_length=32)
    note: str = Field(default="", max_length=2000)
