"""审查引擎的公共类型：加载后的文件、证据、线索草稿。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from app.models import new_id
from app.schemas.document import ParsedDocument


@dataclass
class Loaded:
    """一份待检材料：数据库记录 + 磁盘路径 + 解析结果。"""

    document_id: str
    file_name: str
    title: str
    role: str
    path: Path
    bidder_id: str | None = None
    bidder_name: str | None = None
    parsed: ParsedDocument | None = None
    error: str | None = None

    def evidence(
        self, page_no: int, bbox, quote: str, bidder_name: str | None = None, para_no: int | None = None
    ) -> Evidence:
        return Evidence(
            self.document_id,
            self.file_name,
            self.bidder_id,
            bidder_name or self.bidder_name,
            page_no,
            bbox,
            quote,
            para_no,
        )


@dataclass
class Evidence:
    document_id: str
    file_name: str
    bidder_id: str | None
    bidder_name: str | None
    page_no: int  # 0 表示不是页面内容（例如文档属性、平台数据）
    bbox: tuple[float, float, float, float] | None
    quote: str
    # Word 没有页码：位置记成第几段，报告里写“第 N 段”而不是假页码
    para_no: int | None = None

    def as_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "file_name": self.file_name,
            "bidder_id": self.bidder_id,
            "bidder_name": self.bidder_name,
            "page_no": self.page_no,
            "bbox": list(self.bbox) if self.bbox else None,
            "quote": self.quote,
            "para_no": self.para_no,
        }


@dataclass
class Draft:
    """一条线索，入库前的样子。"""

    rule_id: str
    category: str
    category_name: str
    title: str
    grade: str
    basis: str
    reason: str
    fact: str = ""  # 条款规定的客观事实
    evidence: list[Evidence] = field(default_factory=list)
    other_explanations: str = ""
    suggestion: str = ""
    confidence: float = 0.6
    judged_by: str = "rule"  # rule | rule+model
    document_id: str | None = None
    bidder_id: str | None = None
    # 规则强度：强规则单独即可定级，弱规则需要模型或证据支持
    rule_strength: str = "weak"  # strong | weak
    # 模型结论：等级（投标文件审查里是“支持 / 削弱 / 不足以判断”）、置信度、理由
    model_grade: str | None = None
    model_confidence: float | None = None
    model_reason: str | None = None
    # 摘录逐字校验（招标文件审查用）与融合决策的说明
    citation_passed: bool | None = None
    citation_note: str | None = None
    fusion_decision: str | None = None
    # 事实细类：同一条规则下不同的关联事实（如同一股东、同一电话、同一地址）各算一项，
    # 留空时按规则编号算。评级用它区分“同一事实的多处副本”和“多项独立事实”。
    fact_key: str = ""
    # 线索从哪来：document（投标文件比对）、external（企业登记与历史投标等外部事实）。
    # 外部事实的“合理解释”是固定的，不送模型逐条研判，只参与项目级研判。
    origin: str = "document"
    # 放在末尾以保持既有位置参数兼容。最终 Finding 原样使用，报告映射不依赖列表位置或标题。
    finding_id: str = field(default_factory=new_id)
