"""数据库表（第一版）。表名与列名和《技术架构》13 章一致。

材料按角色分四类，招标资料与投标文件分开存放：
- tender     招标资料：招标文件、附件、更正文件
- bid        投标文件：必须归属某一家投标人（bidders 表）
- platform   平台数据：交易平台导出表
- evaluation 评标资料：打分表等
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def new_id() -> str:
    return uuid.uuid4().hex


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(200))
    procurement_mode: Mapped[str | None] = mapped_column(String(50))
    jurisdiction: Mapped[str] = mapped_column(String(20), default="gov")  # gov | construction | common
    # 业务属性：行业与归口分组。列表按它们展示与筛选。
    # 以前只有内置项目有这两项，真实项目一律显示“通用/未分组”，这一列等于没有信息
    industry: Mapped[str | None] = mapped_column(String(30))
    group_name: Mapped[str | None] = mapped_column(String(50))
    stage: Mapped[str] = mapped_column(String(20), default="draft")
    # 负责人与指定的复核人（users.id）；归档后只读。示例项目由“载入示例”生成，访客只能看它
    owner_id: Mapped[str | None] = mapped_column(String(32), index=True)
    reviewer_id: Mapped[str | None] = mapped_column(String(32))
    is_sample: Mapped[bool] = mapped_column(default=False)
    # 下一次项目分析的独立开关：默认全开；只影响新运行，不改历史结论。
    # 规则是模型研判的输入底座，因此“规则关 + 模型开”会在 API 与运行入口明确拒绝。
    rule_analysis_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    model_judgement_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    knowledge_recall_enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    # 本项目加载的规则模板（rule_templates.id）；为空时按标准规则库状态执行
    rule_template_id: Mapped[str | None] = mapped_column(String(32))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Bidder(Base):
    """投标人档案：一个项目下每家投标人一条，名下挂该家的全部投标文件。"""

    __tablename__ = "bidders"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    credit_code: Mapped[str | None] = mapped_column(String(18))
    package_no: Mapped[str | None] = mapped_column(String(50))
    note: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    # 不设 RESTRICT：删除项目时投标人与材料在同一条语句里级联删除，RESTRICT 会让它们互相阻塞
    bidder_id: Mapped[str | None] = mapped_column(ForeignKey("bidders.id"), index=True)
    role: Mapped[str] = mapped_column(String(20))  # tender | bid | platform | evaluation
    title: Mapped[str] = mapped_column(String(200))  # 文件类别，如 招标文件、技术标、商务标
    file_name: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(400))  # 相对 data 目录
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(BigInteger, default=0)
    page_count: Mapped[int] = mapped_column(default=0)
    version: Mapped[int] = mapped_column(default=1)  # 同一份材料的第几版（答疑、更正后重新上传）
    parse_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | parsed | failed
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Run(Base):
    """一次审查运行。stage：pre 标前排他性审查；mid 标中围标串标分析。"""

    __tablename__ = "runs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(10))  # pre | mid
    status: Mapped[str] = mapped_column(String(20), default="queued")  # queued | running | succeeded | failed
    mode: Mapped[str] = mapped_column(String(20), default="rule")  # rule | rule+model
    mode_reason: Mapped[str | None] = mapped_column(String(200))  # 为什么是这种审查方式（未配置、未参与、调用失败、超出上限）
    summary: Mapped[dict] = mapped_column(JSON, default=dict)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RunStep(Base):
    """运行中的一个步骤：过程证据。detail 存输入输出摘要，不存原文与密钥。"""

    __tablename__ = "run_steps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    seq: Mapped[int] = mapped_column(Integer)
    key: Mapped[str] = mapped_column(String(30))
    name: Mapped[str] = mapped_column(String(60))
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | done | failed | skipped
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Finding(Base):
    """一条线索：结论、证据、复核状态。evidence 里的页码与坐标来自解析层，不由模型填写。"""

    __tablename__ = "findings"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    run_id: Mapped[str] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(10))
    rule_id: Mapped[str] = mapped_column(String(20), index=True)
    category: Mapped[str] = mapped_column(String(10))
    category_name: Mapped[str] = mapped_column(String(50))
    title: Mapped[str] = mapped_column(String(200))
    grade: Mapped[str] = mapped_column(String(20), index=True)
    confidence: Mapped[float] = mapped_column(Float, default=0.6)
    fact: Mapped[str] = mapped_column(Text, default="")  # 条款规定的客观事实
    reason: Mapped[str] = mapped_column(Text)
    other_explanations: Mapped[str] = mapped_column(Text, default="")
    suggestion: Mapped[str] = mapped_column(Text, default="")
    basis: Mapped[str] = mapped_column(String(200), default="")
    judged_by: Mapped[str] = mapped_column(String(20), default="rule")  # rule | rule+model
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    document_id: Mapped[str | None] = mapped_column(String(32))
    bidder_id: Mapped[str | None] = mapped_column(String(32))
    review_status: Mapped[str] = mapped_column(String(20), default="pending")  # pending | accepted | rejected
    review_note: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str | None] = mapped_column(String(50))
    reviewer_name: Mapped[str | None] = mapped_column(String(50))  # 复核人姓名（登录用户的显示名）
    # 规则强度、模型结论、引文校验、融合决策：让“等级是怎么来的”可以逐条看到
    rule_strength: Mapped[str] = mapped_column(String(10), default="weak")  # strong | weak
    model_grade: Mapped[str | None] = mapped_column(String(20))
    model_confidence: Mapped[float | None] = mapped_column(Float)
    model_reason: Mapped[str | None] = mapped_column(Text)
    citation_passed: Mapped[bool | None] = mapped_column()
    citation_note: Mapped[str | None] = mapped_column(String(200))
    fusion_decision: Mapped[str | None] = mapped_column(String(100))
    channel: Mapped[str] = mapped_column(String(20), default="finding")  # finding | excluded | needs_human
    excluded_reason: Mapped[str | None] = mapped_column(String(200))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Requirement(Base):
    """招标要求清单里的一条要求：从招标资料里抽取，或由人工登记。

    source 记录真实来源（extracted 抽取 / manual 人工登记），人工修订不改变它；
    edited 表示人工改过内容：重新抽取时，改过的行保留，没改过的抽取行整行替换。
    page_no 与 bbox 来自解析层，供前端定位原文；bbox 是 [x0, y0, x1, y1]。
    """

    __tablename__ = "requirements"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    document_id: Mapped[str] = mapped_column(String(32), index=True)  # 要求出自哪份招标资料
    kind: Mapped[str] = mapped_column(String(20), index=True)  # 类别：资格条件、评分标准等（来自领域包）
    marker: Mapped[str | None] = mapped_column(String(10))  # 条款标记符号，如 ★
    text: Mapped[str] = mapped_column(Text)
    consequence: Mapped[str | None] = mapped_column(String(100))  # 违反后果的归一化说法
    page_no: Mapped[int] = mapped_column(default=1)
    bbox: Mapped[list | None] = mapped_column(JSON)
    priority: Mapped[int | None] = mapped_column(Integer)  # 排序权重：实质性、带后果的排前面
    source: Mapped[str] = mapped_column(String(10), default="extracted")  # extracted | manual
    edited: Mapped[bool] = mapped_column(default=False)  # 人工改过：重新抽取时保留
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RequirementConflict(Base):
    """招标要求之间的冲突：确定性规则查出，是否真的要改由人判断。

    五类（kind 与 app/inspection/conflicts.py 里的 KIND_LABELS 一一对应）：
    score_sum 分值合计、value_inconsistent 数值不一致、no_consequence 未写明后果、
    qualification_overlap 资格与评分重叠、unmeasurable 评分不可量化。
    处理时追加 resolved_by / note / resolved_at，不删除记录。
    """

    __tablename__ = "requirement_conflicts"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    project_id: Mapped[str] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(30), index=True)  # score_sum 等五类之一
    requirement_ids: Mapped[list] = mapped_column(JSON, default=list)  # 涉及的要求
    detail: Mapped[str] = mapped_column(Text, default="")  # 一句话说明冲突在哪
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)  # open | resolved
    note: Mapped[str] = mapped_column(Text, default="")  # 处理说明
    resolved_by: Mapped[str | None] = mapped_column(String(50))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class FindingReview(Base):
    """复核历史：每次复核追加一条，不覆盖，第二次复核不会抹掉第一次。

    findings 表上的 review_status / review_note / reviewer / reviewed_at 只是“最近一次”的快照，
    完整过程（谁、什么时候、为什么、改判前后的等级）都在这张表里，可追溯。
    """

    __tablename__ = "finding_reviews"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    finding_id: Mapped[str] = mapped_column(ForeignKey("findings.id", ondelete="CASCADE"), index=True)
    action: Mapped[str] = mapped_column(String(20))  # accept | reject | regrade
    old_grade: Mapped[str | None] = mapped_column(String(20))  # 复核前的等级
    new_grade: Mapped[str | None] = mapped_column(String(20))  # 只有改判才有值
    note: Mapped[str] = mapped_column(Text, default="")
    reviewer: Mapped[str] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AnalysisPolicy(Base):
    """分析策略：影响下一次分析怎么把线索交给模型。

    只有一行（id=global）。字段与配置界的“分析策略”一一对应：
    - low_confidence_only：规则已能定、证据充分的线索不重复送模型；
    - statutory_always：法定“视为串通”的强规则一律让模型再判一次；
    - max_per_run：单次分析最多研判几条线索；
    - temperature：研判的稳定程度。
    没配置过时按默认值执行，行为与接入前一致。
    """

    __tablename__ = "analysis_policy"

    id: Mapped[str] = mapped_column(String(20), primary_key=True, default="global")
    low_confidence_only: Mapped[bool] = mapped_column(Boolean, default=True)
    statutory_always: Mapped[bool] = mapped_column(Boolean, default=True)
    max_per_run: Mapped[int] = mapped_column(Integer, default=12)
    temperature: Mapped[float] = mapped_column(Float, default=0.1)
    updated_by: Mapped[str | None] = mapped_column(String(50))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AssistantConversation(Base):
    """助手会话：一段连续的问答。持久化，换页面、重进系统都还能接着看。"""

    __tablename__ = "assistant_conversations"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str | None] = mapped_column(String(32), index=True)
    title: Mapped[str] = mapped_column(String(120), default="新的对话")
    project_id: Mapped[str | None] = mapped_column(String(32), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class AssistantMessage(Base):
    """会话里的一条消息。工具调用痕迹也存一份，重开会话还能看到“查了知识库几条”。"""

    __tablename__ = "assistant_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    conversation_id: Mapped[str] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(20))  # user | assistant
    text: Mapped[str] = mapped_column(Text, default="")
    tools: Mapped[list] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RuleTemplate(Base):
    """规则模板：一组规则的启停与强度配置，可按项目加载，避免不同批次互相覆盖。"""

    __tablename__ = "rule_templates"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    rules: Mapped[dict] = mapped_column(JSON, default=dict)
    builtin: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class AssistantSkill(Base):
    """助手技能：一段可开关的提示词扩展。

    技能不是插件代码，而是“这套活怎么干”的说明：打开后拼进系统提示词，
    助手就按这套要求作答。内置四项，管理员可以改说明、开关。
    """

    __tablename__ = "assistant_skills"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    description: Mapped[str] = mapped_column(String(300), default="")
    prompt: Mapped[str] = mapped_column(Text, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    builtin: Mapped[bool] = mapped_column(Boolean, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class McpServer(Base):
    """MCP 服务：外部工具的接入点。

    transport 目前只支持 streamable_http（MCP 规范里的 HTTP 传输）：POST JSON-RPC。
    headers 里放鉴权头（如 Authorization），以密文保存、响应只回掩码。
    """

    __tablename__ = "mcp_servers"

    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80))
    url: Mapped[str] = mapped_column(String(500))
    transport: Mapped[str] = mapped_column(String(20), default="streamable_http")
    headers_enc: Mapped[str | None] = mapped_column(Text)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    status: Mapped[str] = mapped_column(String(20), default="unchecked")  # unchecked | ok | failed
    status_detail: Mapped[str | None] = mapped_column(String(300))
    tools: Mapped[list] = mapped_column(JSON, default=list)
    created_by: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
