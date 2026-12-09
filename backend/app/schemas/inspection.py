"""审查运行的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Stage = Literal["pre", "mid"]
STAGE_LABEL = {"pre": "招标文件审查", "mid": "投标文件审查"}
# 改判时只能落在该阶段自己的等级体系里：标前看排他性，标中看围标串标
STAGE_GRADES: dict[str, tuple[str, ...]] = {
    "pre": ("重点关注", "疑似风险"),
    "mid": ("重点核查", "疑似异常", "一般关注"),
}
REVIEW_ACTION_LABEL = {"accept": "采纳", "reject": "驳回", "regrade": "改判"}


class RunCreate(BaseModel):
    stage: Stage


class StepOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    seq: int
    key: str
    name: str
    status: str
    detail: dict = Field(default_factory=dict)
    started_at: datetime
    finished_at: datetime | None = None


class ReviewOut(BaseModel):
    """一条复核历史：谁、什么时候、做了什么、为什么。"""

    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    old_grade: str | None = None
    new_grade: str | None = None
    note: str
    reviewer: str
    created_at: datetime


class FindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    run_id: str
    stage: str
    rule_id: str
    category: str
    category_name: str
    title: str
    grade: str
    confidence: float
    fact: str = ""
    reason: str
    other_explanations: str
    suggestion: str
    basis: str
    judged_by: str
    evidence: list[dict] = Field(default_factory=list)
    document_id: str | None = None
    bidder_id: str | None = None
    review_status: str
    review_note: str
    reviewer: str | None = None
    reviewer_name: str | None = None
    reviewed_at: datetime | None = None
    created_at: datetime
    # 等级是怎么来的：规则强度、模型结论、引文校验、融合决策
    rule_strength: str = "weak"
    model_grade: str | None = None
    model_confidence: float | None = None
    model_reason: str | None = None
    citation_passed: bool | None = None
    citation_note: str | None = None
    fusion_decision: str | None = None
    channel: str = "finding"
    # 复核历史按时间倒序：最近一次在前，更早的复核都在，不会被覆盖
    review_history: list[ReviewOut] = Field(default_factory=list)


class RunBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    stage: str
    status: str
    mode: str
    mode_reason: str | None = None
    summary: dict = Field(default_factory=dict)
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    finding_count: int = 0


class RunOut(RunBrief):
    steps: list[StepOut] = Field(default_factory=list)
    findings: list[FindingOut] = Field(default_factory=list)
    # 待处理事项：材料缺失、需外部核验、扫描件、解析失败、模型研判、只有一家投标
    issues: list[dict] = Field(default_factory=list)


class ReviewCreate(BaseModel):
    """复核动作：采纳、驳回、改判（改判要给出新的等级，且只能是该阶段的合法等级）。"""

    action: Literal["accept", "reject", "regrade"]
    new_grade: str | None = Field(default=None, max_length=20)
    note: str = Field(default="", max_length=2000)
    reviewer: str = Field(default="登录用户的姓名", max_length=50)
