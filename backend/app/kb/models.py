"""知识库表：kb_documents 与 kb_chunks。

分段保留页码与坐标，条款号在入库时用条款号正则抽取，检索结果可以直接回到原文。
tokens 是 jieba 预分词后的空格分隔文本，检索走 to_tsvector('simple', tokens) 的 GIN 索引。
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, BigInteger, Date, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy import text as sa_text  # 列名 text 会遮住同名函数，索引表达式里用别名
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, new_id, utcnow

# 集合：key 与界面上的名字。检索按集合过滤；冷启动只有规则库有种子数据。
COLLECTIONS: dict[str, str] = {
    "regulation": "法规库",
    "rule": "规则库",
    "standard": "标准库",
    "example": "范例库",
}

# 条目状态：草稿、已发布、已废止。检索只返回已发布的。
STATUSES = ("draft", "published", "deprecated")


class KBDocument(Base):
    """一条知识：一份法规、一个规则、一项标准或一个范例。"""

    __tablename__ = "kb_documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    collection: Mapped[str] = mapped_column(String(20), index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(300))
    legal_level: Mapped[str | None] = mapped_column(String(50))  # 法律、行政法规、部门规章、地方性法规…
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="published")
    chunk_count: Mapped[int] = mapped_column(Integer, default=0)
    # 以下是入库留痕，不出现在接口返回里
    file_name: Mapped[str | None] = mapped_column(String(255))
    storage_path: Mapped[str | None] = mapped_column(String(400))  # 相对 data 目录
    sha256: Mapped[str | None] = mapped_column(String(64))
    mime: Mapped[str | None] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KBChunk(Base):
    """知识的一个分段：条款号、页码、坐标、原文、分词结果。

    分段可以挂在旧的知识文档上（document_id），也可以挂在新的知识条目版本上（item_id + version_id）：
    旧的 /api/kb/* 接口按 document_id 检索，新的知识库按条目与版本检索，两者共用这一张表。
    """

    __tablename__ = "kb_chunks"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    # 新条目不再建 kb_documents 行，所以这一列要能为空；旧数据仍然填着
    document_id: Mapped[str | None] = mapped_column(ForeignKey("kb_documents.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str | None] = mapped_column(String(32), index=True)
    version_id: Mapped[str | None] = mapped_column(String(32), index=True)
    # 层级与领域跟着条目走，写在分段上是为了检索时不必再连一层表
    layer: Mapped[str | None] = mapped_column(String(20), index=True)
    domain: Mapped[str | None] = mapped_column(String(60))
    clause_no: Mapped[str | None] = mapped_column(String(60))
    page_no: Mapped[int] = mapped_column(Integer, default=0)  # 规则库种子没有页码，记 0
    bbox: Mapped[list | None] = mapped_column(JSON)  # PDF 有坐标；Word、Excel、规则种子为 null
    text: Mapped[str] = mapped_column(Text)
    tokens: Mapped[str] = mapped_column(Text)  # jieba 预分词，空格分隔
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    __table_args__ = (
        # 表达式索引：查询里的写法必须与这里一致，否则优化器用不上。
        # 显式写 'simple'::regconfig —— 不带配置的 to_tsvector 依赖 default_text_search_config，不可建索引。
        Index(
            "kb_chunks_tokens_gin",
            sa_text("to_tsvector('simple'::regconfig, tokens)"),
            postgresql_using="gin",
        ),
    )
