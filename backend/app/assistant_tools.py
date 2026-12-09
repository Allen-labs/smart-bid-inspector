"""智能体助手的只读工具。

助手在回答时可以调用这四个工具去“查”，查完再回答：
- read_project_clues：读当前项目的线索（标题、等级、规则编号、一条关键摘录）；
- read_material_list：读当前项目的材料清单（有哪些文件、解析了没有）；
- search_knowledge：检索已发布的知识库条目（法规、规则、手法、案例）；
- get_rule：按规则编号读一条规则的等级、依据与判定信号。

四个都是只读：不改业务数据、不改结论。查询结果原样回给模型，模型只能依据查到的内容说话。
每次调用都写进审计日志（tool 名、入参、耗时、返回条数），路由 /api/assistant/chat 的答复里
会带上本轮用了哪些工具，界面可以显示“查了知识库 3 条”这类痕迹。

没有工具时助手只能靠提示词里的项目简况作答；有工具时它能就地核对，回答里的事实有来源。
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.knowledge.recall import recall
from app.models import Bidder, Document, Finding, Run

log = logging.getLogger("inspector")

MAX_CLUES = 12
MAX_QUOTE_CHARS = 160
MAX_KNOWLEDGE_HITS = 5
MAX_KNOWLEDGE_CHARS = 300


@dataclass
class AssistantTools:
    """一次问答里的工具执行器。session 是这次请求的数据库会话，只读使用。"""

    session: AsyncSession
    project_id: str | None = None
    domain: str | None = None
    rounds: int = 0
    used: list[dict[str, Any]] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.used is None:
            self.used = []

    def schemas(self) -> list[dict]:
        tools: list[dict] = [
            {
                "type": "function",
                "function": {
                    "name": "search_knowledge",
                    "description": "检索知识库（法规、规则、手法、案例、术语），按关键词返回条目摘录与出处。检索不到就说没有，不要编造。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "要检索的关键词或问题，如“投标保证金同一账户”"},
                            "collection": {
                                "type": "string",
                                "enum": ["regulation", "rule", "standard", "example", "case", "term"],
                                "description": "只查某一类时填；不填则查全部已发布内容",
                            },
                        },
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "get_rule",
                    "description": "按规则编号（如 B1-06）读一条规则的名称、等级、依据与判定信号。",
                    "parameters": {
                        "type": "object",
                        "properties": {"rule_id": {"type": "string", "description": "规则编号，如 B1-06"}},
                        "required": ["rule_id"],
                    },
                },
            },
        ]
        if self.project_id:
            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": "read_project_clues",
                        "description": "读当前项目的分析线索：每条线索的标题、等级、类别、规则编号、事实与一条原文摘录。",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "grade": {"type": "string", "description": "只看某个等级，如“重点核查”；不填则全部"},
                                "limit": {"type": "integer", "description": f"最多返回几条，默认 {MAX_CLUES}"},
                            },
                        },
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "read_material_list",
                        "description": "读当前项目的材料清单：有哪些文件、属于哪类、解析了没有、归属哪家投标人。",
                        "parameters": {"type": "object", "properties": {}},
                    },
                },
                *tools,
            ]
        return tools

    # ---------- 工具实现 ----------

    async def read_project_clues(self, grade: str | None = None, limit: int = MAX_CLUES) -> dict:
        if not self.project_id:
            return {"error": "这次问答没有指定项目"}
        run = (
            await self.session.execute(
                select(Run)
                .where(Run.project_id == self.project_id, Run.status == "succeeded")
                .order_by(Run.created_at.desc())
            )
        ).scalars().first()
        if run is None:
            return {"found": False, "note": "这个项目还没有完成过分析，没有线索可读"}
        stmt = select(Finding).where(Finding.run_id == run.id, Finding.channel == "finding")
        if grade:
            stmt = stmt.where(Finding.grade == grade)
        rows = list((await self.session.execute(stmt.order_by(Finding.created_at).limit(max(1, min(limit, MAX_CLUES))))).scalars())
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
        return {
            "found": bool(items),
            "total": len(items),
            "analyzed_at": run.finished_at.strftime("%Y-%m-%d %H:%M") if run.finished_at else None,
            "items": items,
            "note": "" if items else "分析完成但没有线索",
        }

    async def read_material_list(self) -> dict:
        if not self.project_id:
            return {"error": "这次问答没有指定项目"}
        documents = list(
            (await self.session.execute(select(Document).where(Document.project_id == self.project_id))).scalars()
        )
        bidders = {
            row.id: row.name
            for row in (await self.session.execute(select(Bidder).where(Bidder.project_id == self.project_id))).scalars()
        }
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

    async def search_knowledge(self, query: str, collection: str | None = None) -> dict:
        text = (query or "").strip()
        if not text:
            return {"error": "没有给出检索词"}
        try:
            hits = await recall(
                self.session,
                query=text,
                collections=[collection] if collection else None,
                domain=self.domain,
                project_id=self.project_id,
                top_k=MAX_KNOWLEDGE_HITS,
            )
        except Exception as exc:  # noqa: BLE001 - 检索失败不能编造，也不能让问答报错
            # 记下类型与消息前 160 字：排查时不用猜，界面上只说“不可用”由调用方决定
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
        return {
            "insufficient": not items,
            "items": items,
            "note": "" if items else "知识库里没有检索到相关内容，不要编造条文",
        }

    async def get_rule(self, rule_id: str) -> dict:
        from app.knowledge.models import KnowledgeItem, KnowledgeVersion
        from app.knowledge.rulepack import parse_rule

        wanted = (rule_id or "").strip()
        if not wanted:
            return {"error": "没有给出规则编号"}
        # 规则条目的可执行属性在已发布版本的正文里；按编号扫一遍规则类条目
        rows = list(
            (
                await self.session.execute(
                    select(KnowledgeVersion)
                    .join(KnowledgeItem, KnowledgeItem.id == KnowledgeVersion.item_id)
                    .where(KnowledgeItem.collection == "rule", KnowledgeVersion.state == "published")
                    .limit(800)
                )
            ).scalars()
        )
        for version in rows:
            rule = parse_rule(version.content or "")
            if rule and rule.get("id") == wanted:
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
        return {"found": False, "note": f"规则库里没有编号为 {wanted} 的规则；可以改用 search_knowledge 按关键词查"}

    async def call(self, name: str, args: dict) -> dict:
        if name == "read_project_clues":
            return await self.read_project_clues(str(args.get("grade") or "") or None, int(args.get("limit") or MAX_CLUES))
        if name == "read_material_list":
            return await self.read_material_list()
        if name == "search_knowledge":
            return await self.search_knowledge(str(args.get("query") or ""), args.get("collection") or None)
        if name == "get_rule":
            return await self.get_rule(str(args.get("rule_id") or ""))
        return {"error": "没有这个工具"}

    async def run(self, conversation: list[dict], tool_calls: list[dict], emit=None) -> list[dict]:
        """执行模型这一轮要的工具，把结果接回对话；每次调用都记进 used（由路由写审计）。"""
        self.rounds += 1
        messages = [*conversation, {"role": "assistant", "content": None, "tool_calls": tool_calls}]
        for call in tool_calls:
            function = call.get("function") or {}
            name = str(function.get("name") or "")
            try:
                args = json.loads(function.get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            started = time.perf_counter()
            result = await self.call(name, args if isinstance(args, dict) else {})
            duration = int((time.perf_counter() - started) * 1000)
            count = 0
            if isinstance(result.get("items"), list):
                count = len(result["items"])
            elif result.get("found") is True:
                count = 1
            self.used.append({"tool": name, "arguments": args, "duration_ms": duration, "items": count})
            if emit is not None:
                await emit(
                    "tool_call",
                    TOOL_LABEL.get(name, name),
                    json.dumps({"入参": args, "返回条数": count}, ensure_ascii=False)[:200],
                    duration_ms=duration,
                    payload={"tool": name, "arguments": args, "items": count},
                    status="ok" if not result.get("error") else "failed",
                )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False)[:2000],
                }
            )
        return messages


TOOL_LABEL = {
    "read_project_clues": "读项目线索",
    "read_material_list": "读材料清单",
    "search_knowledge": "检索知识库",
    "get_rule": "读规则",
}
