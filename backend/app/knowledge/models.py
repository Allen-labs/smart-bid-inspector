"""知识库分级的四张表：条目、版本、审核记录、沉淀候选。

表名与列名和《接口与数据契约》4.2 一致；契约只列了主要字段，这里补了运行上必需的几列：
- published_version_id  已发布生效的版本。检索只认它，改内容生成新版本时不影响正在生效的那一版。
- state / scope         版本的状态与提交范围。scope=global 的发布、修改、废止要双人复核。
- strength / enabled / hit_count  规则管理的三项：强度、启停、命中次数。
- project_kind / origin  项目知识四类的分类；条目的来源标识（种子幂等、沉淀来源可追溯）。
- needs_recheck / recheck_reason  法规失效后关联规则要复核的标记与原因。
"""

from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, new_id, utcnow


class KnowledgeItem(Base):
    """一个知识条目：一条法规、一条规则、一项标准、一个范例、一个案例或一个术语。

    条目是“这件事”，版本是“这件事的某一版内容”。已发布的版本不修改，改动发新版本；
    只废止不删除，历史结论才能追溯当时依据的是哪一版。
    """

    __tablename__ = "knowledge_items"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    collection: Mapped[str] = mapped_column(String(20), index=True)  # regulation | rule | standard | example | case | term
    layer: Mapped[str] = mapped_column(String(20), index=True)  # shared | domain | project
    domain: Mapped[str | None] = mapped_column(String(60), index=True)  # 领域标识，对应 packs/<领域>/
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(300))
    source: Mapped[str | None] = mapped_column(String(300))  # 来源：发布机关与文号、文件路径、采集方式
    source_url: Mapped[str | None] = mapped_column(String(500))  # 来源网址
    legal_level: Mapped[str | None] = mapped_column(String(50))  # 法律、行政法规、部门规章、规范性文件、地方规定
    effective_from: Mapped[date | None] = mapped_column(Date)  # 生效时间：检索按“行为发生时有效”过滤
    effective_to: Mapped[date | None] = mapped_column(Date)  # 失效时间；只废止不删除
    wording: Mapped[str | None] = mapped_column(String(20))  # 措辞强度：prohibitive | determinative | presumptive | procedural
    credibility: Mapped[str | None] = mapped_column(String(20))  # 可信度：official | reprint | secondary | inferred
    status: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    current_version_id: Mapped[str | None] = mapped_column(String(32))  # 最新一版（含草稿）
    published_version_id: Mapped[str | None] = mapped_column(String(32), index=True)  # 已发布生效的那一版
    replaced_by: Mapped[str | None] = mapped_column(String(32))  # 被哪个条目替代
    created_by: Mapped[str | None] = mapped_column(String(50))
    reviewed_by: Mapped[str | None] = mapped_column(String(50))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    # ---- 知识组补充的列 ----
    strength: Mapped[str] = mapped_column(String(10), default="weak")  # 规则强度：strong | weak
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)  # 规则停用后不再参与审查
    hit_count: Mapped[int] = mapped_column(Integer, default=0)  # 规则命中次数，供规则管理展示
    project_kind: Mapped[str | None] = mapped_column(String(20), index=True)  # 项目知识四类
    origin: Mapped[str | None] = mapped_column(String(160), index=True)  # 来源标识：种子幂等、沉淀来源
    needs_recheck: Mapped[bool] = mapped_column(Boolean, default=False)  # 关联法规失效后要复核
    recheck_reason: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (
        Index("ix_knowledge_items_lookup", "collection", "layer", "status"),
        Index("ix_knowledge_items_project", "project_id", "project_kind"),
    )


class KnowledgeVersion(Base):
    """条目的一个版本。已发布的版本不修改；改内容生成新版本。

    state：draft 草稿、pending 待审、approved 已审核通过、published 已发布、superseded 已被新版本替代。
    规则条目的可执行属性放在 content 里（与规则包同结构的 YAML），规则生效以已发布版本为准。
    """

    __tablename__ = "knowledge_versions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    item_id: Mapped[str] = mapped_column(ForeignKey("knowledge_items.id", ondelete="CASCADE"), index=True)
    version_no: Mapped[int] = mapped_column(Integer, default=1)
    content: Mapped[str] = mapped_column(Text, default="")
    file_id: Mapped[str | None] = mapped_column(String(400))  # 上传原件的存放位置（相对数据目录）
    embedding_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | done | skipped
    created_by: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # ---- 知识组补充的列 ----
    state: Mapped[str] = mapped_column(String(20), default="draft", index=True)
    scope: Mapped[str] = mapped_column(String(20), default="domain")  # 提交范围：domain | global

    __table_args__ = (UniqueConstraint("item_id", "version_no", name="uq_knowledge_versions_item_no"),)


class KnowledgeReview(Base):
    """一次审核：谁、什么时候、对哪一版、什么决定。起草与审核分离，审核人不能是起草人。"""

    __tablename__ = "knowledge_reviews"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    item_id: Mapped[str] = mapped_column(ForeignKey("knowledge_items.id", ondelete="CASCADE"), index=True)
    version_id: Mapped[str] = mapped_column(String(32), index=True)
    decision: Mapped[str] = mapped_column(String(20))  # approve | reject
    note: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str | None] = mapped_column(String(50))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class KnowledgePromotion(Base):
    """沉淀候选：项目里发现的新规则、误报模式、更好的改法，建议沉淀到领域知识或公用知识。

    通过后生成待审条目，条目里记着来源（哪个项目、哪条线索），知识库才能长大。
    """

    __tablename__ = "knowledge_promotions"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    source_type: Mapped[str] = mapped_column(String(40))  # finding | requirement | rule_miss | conflict | spec_override
    source_id: Mapped[str | None] = mapped_column(String(32))
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    proposed_layer: Mapped[str] = mapped_column(String(20), default="domain")
    proposed_collection: Mapped[str] = mapped_column(String(20), default="rule")
    content: Mapped[str] = mapped_column(Text, default="")
    note: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending | approved | rejected
    created_by: Mapped[str | None] = mapped_column(String(50))
    decided_by: Mapped[str | None] = mapped_column(String(50))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # 审核通过后生成的条目编号；生成后就不再重复生成
    item_id: Mapped[str | None] = mapped_column(String(32))
    # 候选的标题与来源，随候选一起提交，审核时不必再问一遍
    title: Mapped[str] = mapped_column(String(300), default="")
    source: Mapped[str | None] = mapped_column(String(300))
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
