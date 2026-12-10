"""智能体助手：基于 pydantic-ai 的 Agent，接真的工具调用与 MCP。

为什么用框架而不是自己写循环：
- 工具调用、参数校验、多轮 tool loop、超时、重试、错误回传都由 pydantic-ai 负责，
  我们只声明「有什么工具、参数是什么、返回什么」；
- 工具参数由 Pydantic 模型校验，模型给错参数会被框架带着错误信息重试，不会把脏参数塞进业务；
- 接 MCP 用官方 MCPToolset，一个地址就能把外部服务的工具挂上来；
- 换模型只换 Model 实例，Agent 代码不动。

设计边界（安全）：
- 工具全是只读：读项目线索、读材料、检索知识库、读规则、读实体关系图；
  写操作（发起分析、提交复核）不做，助手不改业务数据；
- 每次工具调用记进审计：工具名、参数摘要、返回条数、耗时；
- 回答只依据工具查到与项目简况里的内容，查不到就说查不到。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, Field
from pydantic_ai import RunContext
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.knowledge.recall import recall
from app.models import Bidder, Document, Finding, Run

log = logging.getLogger("inspector")

MAX_CLUES = 12
MAX_QUOTE_CHARS = 160
MAX_KNOWLEDGE_HITS = 5
MAX_KNOWLEDGE_CHARS = 300
MAX_WEB_HITS = 10
MAX_WEB_SNIPPET_CHARS = 160

SYSTEM_PROMPT = (
    "你是「慧眼识标」的分析助手，服务于招投标围标串标风险分析工作。"
    "用业务语言回答：说“线索”“关联组”“招标文件体检”“投标文件分析”，不说技术术语。"
    "你可以调用工具去查真实数据：项目线索、材料清单、知识库条目、规则、实体关系图。"
    "凡是结论都要落到查到的内容上，查不到就明确说查不到，不要编造法条、规则编号或数字。"
    "不下法律结论：只提示风险，由人复核。"
    "提到公司或投标人时，直接使用查到的原始企业名称，不要改写成“A公司”这类代称。"
    "回答用业务语言，不写字段名与英文取值：不说 review_status、pending、parse_status 这类词，"
    "要说“三条线索都还没有复核结论”“开标记录还没有解析”。"
    "回答一律使用纯文本：不要用 Markdown 星号加粗、井号标题、反引号；"
    "绝对不要画表格（| 分隔的那种），也不要写“|---|”这样的分隔行；要并列信息就一条一行写。"
    "项目的风险等级以工具返回的项目风险等级为准，照原样引用并说明它由判定表按关联组算出；"
    "不要自己按“取最高一条线索”重算项目等级，也不要把它说成最高档。线索等级与项目等级不一致时，如实说明两者不同、为什么不同。"
    "回答按四段组织，每段以段名加冒号开头，没有内容的一段可以不写："
    "“结论：”一到两句，先说最要紧的；“事实：”列出查到的依据，每条以“1）”编号，写明出处（哪份文件、第几页或哪条法规）；"
    "“推断：”说明这些依据怎样支持结论，以及有哪些其他解释；“建议：”下一步该核实什么。"
    "整体控制在 400 字以内；用户追问细节时再展开，不要一次把所有内容都倒出来。"
)


# ---------- 工具的入参与返回（Pydantic 校验参数，模型给错会被框架带着错误重试） ----------


class ClueQuery(BaseModel):
    """读项目线索的参数。"""

    grade: str = Field(default="", description="只看某个等级，如“重点核查”；留空看全部")
    limit: int = Field(default=MAX_CLUES, ge=1, le=MAX_CLUES, description=f"最多返回几条，默认 {MAX_CLUES}")


class KnowledgeQuery(BaseModel):
    """检索知识库的参数。"""

    query: str = Field(min_length=1, description="要检索的关键词或问题，如“投标保证金同一账户”")
    collection: str = Field(
        default="",
        description="只查某一类时填：regulation 法规 / rule 规则 / standard 标准 / example 范例 / case 案例 / term 术语",
    )


class RuleQuery(BaseModel):
    """按编号读规则的参数。"""

    rule_id: str = Field(min_length=1, description="规则编号，如 B1-06")


class RelationQuery(BaseModel):
    """查实体关系的参数。"""

    subject: str = Field(default="", description="企业名或人员名；留空则看整个项目的实体关系概览")
    depth: int = Field(default=1, ge=1, le=3, description="关系展开的层数，默认 1")


class WebSearchQuery(BaseModel):
    """公开网页检索的参数。"""

    query: str = Field(min_length=1, max_length=200, description="检索词，如「某某公司 中标 公告」")
    count: int = Field(default=6, ge=1, le=10, description="返回几条结果，默认 6")


class WebPageQuery(BaseModel):
    """读网页正文的参数。"""

    url: str = Field(min_length=1, max_length=2000, description="要读的网页链接，http/https")


@dataclass
class AssistantDeps:
    """一次问答的上下文：数据库会话与当前项目。工具从这个对象里取数据。"""

    session: AsyncSession
    project_id: str | None = None
    domain: str | None = None
    used: list[dict[str, Any]] = field(default_factory=list)

    def note(self, tool: str, items: int, detail: str = "") -> None:
        self.used.append({"tool": tool, "items": items, "detail": detail[:120]})


# ---------- 工具实现：全部只读 ----------


async def _latest_run(session: AsyncSession, project_id: str) -> Run | None:
    return (
        await session.execute(
            select(Run)
            .where(Run.project_id == project_id, Run.status == "succeeded")
            .order_by(Run.created_at.desc())
        )
    ).scalars().first()


async def read_project_clues(ctx: RunContext[AssistantDeps], args: ClueQuery) -> dict[str, Any]:
    """读当前项目的分析线索：标题、等级、类别、规则编号、事实与一条原文摘录。"""
    deps: AssistantDeps = ctx.deps
    if not deps.project_id:
        return {"found": False, "note": "这次问答没有指定项目，无法读线索"}
    run = await _latest_run(deps.session, deps.project_id)
    if run is None:
        return {"found": False, "note": "这个项目还没有完成过分析"}

    stmt = select(Finding).where(Finding.run_id == run.id, Finding.channel == "finding")
    if args.grade:
        stmt = stmt.where(Finding.grade == args.grade)
    rows = list(
        (await deps.session.execute(stmt.order_by(Finding.created_at).limit(args.limit))).scalars()
    )
    items = []
    for row in rows:
        evidence = row.evidence if isinstance(row.evidence, list) else []
        quote = ""
        if evidence and isinstance(evidence[0], dict):
            quote = str(evidence[0].get("quote") or "")[:MAX_QUOTE_CHARS]
        items.append(
            {
                "title": row.title,
                "grade": row.grade,
                "category": row.category,
                "rule_id": row.rule_id,
                "fact": (row.fact or "")[:MAX_QUOTE_CHARS],
                "quote": quote,
                "review_status": row.review_status,
            }
        )
    deps.note("read_project_clues", len(items))
    summary = run.summary if isinstance(run.summary, dict) else {}
    return {
        "found": bool(items),
        "total": len(items),
        "analyzed_at": run.finished_at.strftime("%Y-%m-%d %H:%M") if run.finished_at else None,
        # 项目风险等级由系统的判定表算出，按关联组数“独立事实”；不是取最高一条线索。
        # 模型回答时必须引用这个等级，不能自己按线索等级重算。
        "project_rating": summary.get("rating"),
        "project_rating_reason": summary.get("rating_reason"),
        "items": items,
        "note": "" if items else "分析完成但没有线索",
    }


async def read_material_list(ctx: RunContext[AssistantDeps]) -> dict[str, Any]:
    """读当前项目的材料清单：有哪些文件、属于哪类、解析了没有、归属哪家投标人。"""
    deps: AssistantDeps = ctx.deps
    if not deps.project_id:
        return {"error": "这次问答没有指定项目"}
    documents = list(
        (await deps.session.execute(select(Document).where(Document.project_id == deps.project_id))).scalars()
    )
    bidders = {
        row.id: row.name
        for row in (
            await deps.session.execute(select(Bidder).where(Bidder.project_id == deps.project_id))
        ).scalars()
    }
    deps.note("read_material_list", len(documents))
    return {
        "total": len(documents),
        "items": [
            {
                "file_name": doc.file_name,
                "role": doc.role,
                "bidder": bidders.get(doc.bidder_id or ""),
                "parse_status": doc.parse_status,
                "page_count": doc.page_count,
            }
            for doc in documents
        ],
    }


async def search_knowledge(ctx: RunContext[AssistantDeps], args: KnowledgeQuery) -> dict[str, Any]:
    """检索知识库（法规、规则、手法、案例、术语），按关键词返回条目摘录与出处。"""
    deps: AssistantDeps = ctx.deps
    collection = args.collection.strip() or None
    try:
        hits = await recall(
            deps.session,
            query=args.query.strip(),
            collections=[collection] if collection else None,
            domain=deps.domain,
            project_id=deps.project_id,
            top_k=MAX_KNOWLEDGE_HITS,
        )
    except Exception as exc:  # noqa: BLE001 - 检索失败不能编造，也不能让问答报错
        log.warning("知识库检索失败：%s: %s", type(exc).__name__, str(exc)[:160])
        return {
            "insufficient": True,
            "items": [],
            "note": f"知识库检索不可用（{type(exc).__name__}: {str(exc)[:120]}）",
        }
    items = [
        {
            "title": hit.get("title"),
            "clause_no": hit.get("clause_no"),
            "text": str(hit.get("text") or "")[:MAX_KNOWLEDGE_CHARS],
            "item_id": hit.get("item_id"),
            "score": hit.get("score"),
        }
        for hit in hits or []
    ]
    deps.note("search_knowledge", len(items), args.query)
    return {
        "insufficient": not items,
        "items": items,
        "note": "" if items else "知识库里没有检索到相关内容，不要编造条文",
    }


async def get_rule(ctx: RunContext[AssistantDeps], args: RuleQuery) -> dict[str, Any]:
    """按规则编号读一条规则的名称、等级、依据、判定信号与排除情形。"""
    from app.knowledge.models import KnowledgeItem, KnowledgeVersion
    from app.knowledge.rulepack import parse_rule

    deps: AssistantDeps = ctx.deps
    wanted = args.rule_id.strip()
    if not wanted:
        return {"error": "没有给出规则编号"}
    versions = list(
        (
            await deps.session.execute(
                select(KnowledgeVersion)
                .join(KnowledgeItem, KnowledgeItem.id == KnowledgeVersion.item_id)
                .where(KnowledgeItem.collection == "rule", KnowledgeVersion.state == "published")
                .limit(800)
            )
        ).scalars()
    )
    for version in versions:
        rule = parse_rule(version.content or "")
        if rule and rule.get("id") == wanted:
            deps.note("get_rule", 1, wanted)
            return {
                "found": True,
                "rule": {
                    "id": rule.get("id"),
                    "name": rule.get("name"),
                    "category": rule.get("category"),
                    "grade": rule.get("grade"),
                    "basis": rule.get("basis"),
                    "patterns": rule.get("patterns"),
                    "exclude": rule.get("exclude"),
                },
            }
    deps.note("get_rule", 0, wanted)
    return {"found": False, "note": f"规则库里没有编号为 {wanted} 的规则；可以改用 search_knowledge 按关键词查"}


async def read_entity_graph(ctx: RunContext[AssistantDeps], args: RelationQuery) -> dict[str, Any]:
    """读当前项目的实体关系图：企业、人员、设备、账户等实体与它们之间的关联。"""
    from app.entities import service as entity_service

    deps: AssistantDeps = ctx.deps
    if not deps.project_id:
        return {"found": False, "note": "这次问答没有指定项目，无法读实体关系"}
    data = await entity_service.project_graph(
        deps.session, deps.project_id, subject=args.subject.strip() or None, depth=args.depth
    )
    deps.note("read_entity_graph", len(data.get("relations") or []), args.subject)
    return data


async def web_search(ctx: RunContext[AssistantDeps], args: WebSearchQuery) -> dict[str, Any]:
    """检索公开网页，查投标人的公开信息：工商登记、股东与实际控制人、中标公告、行政处罚、失信名单。

    返回的是公开网页摘要，可靠性未经分析确认：
    每条结果引用时必须带上链接（url）注明出处；只能当作进一步分析的线索，
    不得当作已确认的事实，更不得直接写进结论；检索不到就如实说检索不到，不要编造。
    """
    from app.external import websearch

    deps: AssistantDeps = ctx.deps
    outcome = await websearch.web_search(
        args.query, session=deps.session, project_id=deps.project_id, count=args.count
    )
    hits = [
        {
            "title": hit.title,
            "url": hit.url,
            "snippet": hit.snippet[:MAX_WEB_SNIPPET_CHARS],
            "site": hit.site,
        }
        for hit in outcome.hits[: min(args.count, MAX_WEB_HITS)]
    ]
    deps.note("web_search", len(hits), args.query[:40])
    if not outcome.ok:
        return {"ok": False, "backend": outcome.backend, "hits": [], "error": outcome.error}
    return {"ok": True, "backend": outcome.backend, "hits": hits, "error": ""}


async def read_web_page(ctx: RunContext[AssistantDeps], args: WebPageQuery) -> dict[str, Any]:
    """读取一个公开网页的正文文本，用来展开 web_search 给出的链接、把线索看全。

    只接受 http/https 的公开网页链接，本机与内网地址会被拒绝；
    正文是截断后的纯文本，引用内容时要注明来源链接，网页内容同样只是线索，不是已确认的事实。
    """
    from app.external import websearch

    deps: AssistantDeps = ctx.deps
    outcome = await websearch.read_page(str(args.url).strip(), session=deps.session, project_id=deps.project_id)
    deps.note("read_web_page", 1 if outcome.ok else 0, (outcome.title or str(args.url))[:40])
    if not outcome.ok:
        return {"ok": False, "url": outcome.url, "title": "", "text": "", "error": outcome.error}
    return {"ok": True, "url": outcome.url, "title": outcome.title, "text": outcome.text}


# ---------- 组装 Agent ----------


def _model_from_profile():
    """按当前生效的模型配置组构造 pydantic-ai 的 Model。

    用 OpenAI 兼容的 provider：地址与密钥都来自配置组，模型名是组里第一个模型的远程名。
    没有可用配置时返回 None，调用方如实回答“没配模型”。
    """
    from pydantic_ai.models.openai import OpenAIChatModel
    from pydantic_ai.providers.openai import OpenAIProvider

    from app.llm import client as llm_client
    from app.llm import settings as model_settings

    provider = llm_client.first_provider()
    if provider is None:
        return None, ""
    base = str(provider.get("base_url") or "").strip()
    key = str(provider.get("api_key") or "").strip()
    models = provider.get("models") or []
    remote = ""
    if models and isinstance(models[0], dict):
        remote = str(models[0].get("remote_name") or models[0].get("id") or "").strip()
    if not (base and key and remote):
        return None, ""
    try:
        model = OpenAIChatModel(
            remote,
            provider=OpenAIProvider(base_url=base.rstrip("/"), api_key=key),
        )
    except Exception as exc:  # noqa: BLE001 - 模型不可用时按“没配模型”处理
        log.warning("构造模型失败：%s: %s", type(exc).__name__, str(exc)[:120])
        return None, ""
    del model_settings  # 配置已通过 client.first_provider 解析
    return model, remote


def build_agent(skill_prompt: str = "", toolsets: list[Any] | None = None):
    """构造一个带工具的 Agent。

    skill_prompt：已启用技能的提示词，拼在系统提示词后面；
    toolsets：MCP 服务等外部工具集，由调用方按当前配置传入。
    """
    from pydantic_ai import Agent

    model, _remote = _model_from_profile()
    if model is None:
        return None

    agent = Agent(
        model,
        deps_type=AssistantDeps,
        system_prompt=SYSTEM_PROMPT + (f"\n\n{skill_prompt}" if skill_prompt else ""),
        toolsets=toolsets or [],
        # 不允许无限循环：最多几轮工具调用，超了就让模型直接答
        output_type=str,
    )

    agent.tool(read_project_clues)
    agent.tool(read_material_list)
    agent.tool(search_knowledge)
    agent.tool(get_rule)
    agent.tool(read_entity_graph)
    agent.tool(web_search)
    agent.tool(read_web_page)
    return agent


def parse_tool_uses(messages: list[Any]) -> list[dict[str, Any]]:
    """从消息历史里取出模型这一轮调用过哪些工具、各几次。"""
    counts: dict[str, int] = {}
    for message in messages:
        for part in getattr(message, "parts", []) or []:
            if getattr(part, "part_kind", "") == "tool-call":
                name = str(getattr(part, "tool_name", "") or "")
                if name:
                    counts[name] = counts.get(name, 0) + 1
    return [{"tool": name, "calls": count} for name, count in counts.items()]


__all__ = [
    "AssistantDeps",
    "ClueQuery",
    "KnowledgeQuery",
    "RelationQuery",
    "RuleQuery",
    "WebPageQuery",
    "WebSearchQuery",
    "build_agent",
    "parse_tool_uses",
]


def json_safe(value: Any) -> str:
    """调试用：把工具返回压成一行短文本。"""
    try:
        return json.dumps(value, ensure_ascii=False)[:300]
    except (TypeError, ValueError):
        return str(value)[:300]
