"""项目、投标人、材料的请求与响应模型。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Jurisdiction(StrEnum):
    gov = "gov"  # 政府采购
    construction = "construction"  # 建设工程
    common = "common"  # 通用


class DocumentRole(StrEnum):
    tender = "tender"
    bid = "bid"
    platform = "platform"
    evaluation = "evaluation"


class Page[T](BaseModel):
    """列表接口统一返回 {items, total}。"""

    items: list[T]
    total: int


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    procurement_mode: str | None = Field(default=None, max_length=50)
    jurisdiction: Jurisdiction = Jurisdiction.gov
    # 业务属性：行业与归口分组，列表按它们展示；不填时列表显示“未填写”
    industry: str | None = Field(default=None, max_length=30)
    group_name: str | None = Field(default=None, max_length=50)
    # 下一次分析的规则、模型与知识召回开关；不填就是开
    rule_analysis_enabled: bool = True
    model_judgement_enabled: bool = True
    knowledge_recall_enabled: bool = True
    rule_template_id: str | None = None


class ProjectOut(BaseModel):
    id: str
    name: str
    procurement_mode: str | None
    jurisdiction: str
    industry: str | None = None
    industry_name: str | None = None
    group_name: str | None = None
    stage: str
    created_at: datetime
    document_count: int = 0
    bidder_count: int = 0
    # 负责人与复核人：审查意见书封面要签字，缺了就只能写“未填写”
    owner_id: str | None = None
    reviewer_id: str | None = None
    is_sample: bool = False
    rule_analysis_enabled: bool = True
    model_judgement_enabled: bool = True
    knowledge_recall_enabled: bool = True
    rule_template_id: str | None = None
    archived_at: datetime | None = None


class ProjectUpdate(BaseModel):
    """PATCH /projects/{id} 的请求体：全部可省，只改带来的字段。

    stage 推进项目阶段（含归档与取消归档）；archived 是归档/取消归档的直白写法，二者等价。
    """

    name: str | None = Field(default=None, min_length=1, max_length=200)
    procurement_mode: str | None = Field(default=None, max_length=50)
    jurisdiction: Jurisdiction | None = None
    industry: str | None = Field(default=None, max_length=30)
    group_name: str | None = Field(default=None, max_length=50)
    stage: str | None = Field(default=None, max_length=20)
    reviewer_id: str | None = Field(default=None, max_length=32)
    rule_analysis_enabled: bool | None = None
    model_judgement_enabled: bool | None = None
    knowledge_recall_enabled: bool | None = None
    rule_template_id: str | None = None
    archived: bool | None = None


class BidderCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    credit_code: str | None = Field(default=None, max_length=18)
    package_no: str | None = Field(default=None, max_length=50)
    note: str | None = Field(default=None, max_length=2000)


class BidderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    name: str
    credit_code: str | None
    package_no: str | None
    note: str | None
    created_at: datetime
    document_count: int = 0


class DocumentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    project_id: str
    bidder_id: str | None
    bidder_name: str | None = None
    role: str
    title: str
    file_name: str
    mime: str
    size: int
    page_count: int
    version: int = 1
    parse_status: str
    created_at: datetime
