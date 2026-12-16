"""只读工具：取条款上下文、检索法规、校验引文。

三个工具都不改任何数据，模型只能“查”，不能“写”。模型最多两轮调用工具（上限在 config/llm.yaml），
每一次调用都记进 run_events：工具名、入参摘要、耗时、结果摘要；法规检索另记一条“知识检索”事件。

法规检索用知识组的 app/knowledge/recall.py；对方还没交付时如实返回“法规库尚未接入”，
不编造法条，也不让审查因此报错。
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from typing import Any

try:  # 知识组交付后自动生效；未交付时按“功能暂不可用”处理
    from app.knowledge.recall import recall  # type: ignore[import-not-found]
except Exception:  # noqa: BLE001 - 对方未交付或依赖缺失
    recall = None  # type: ignore[assignment]

MAX_CONTEXT_CLAUSES = 6
MAX_CONTEXT_CHARS = 300
REGULATION_CHARS = 600  # 法规条文整条给模型，不截后半句
REGULATION_TOP_K = 5
_SQUEEZE = re.compile(r"\s+")


def _squeeze(text: str) -> str:
    return _SQUEEZE.sub("", text or "")


def verify_quote(quote: str, text: str) -> bool:
    """摘录是否逐字来自原文：空白差异不算，别的差异都算。"""
    return bool(quote) and (quote in text or _squeeze(quote) in _squeeze(text))


@dataclass
class Clause:
    """一条可取上下文的条款：来自哪份文件、第几页、原文。"""

    file_name: str
    page_no: int
    text: str


@dataclass
class ToolRunner:
    """一次运行里的工具执行器。clauses 是这次运行解析出来的全部条款。"""

    clauses: list[Clause] = field(default_factory=list)
    session_factory: Any | None = None
    domain: str | None = None
    project_id: str | None = None
    rounds: int = 0  # 实际跑了几轮工具
    knowledge_enabled: bool = True

    def schemas(self) -> list[dict]:
        """给模型的工具清单（OpenAI 函数调用格式）。"""
        return [
            {
                "type": "function",
                "function": {
                    "name": "get_clause_context",
                    "description": "取这条条款在原文件里的前后文，用于判断它是不是被上下文限定、属于中标后才履行的要求。",
                    "parameters": {
                        "type": "object",
                        "properties": {"clause_text": {"type": "string", "description": "条款原文中的任意一段"}},
                        "required": ["clause_text"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "search_regulation",
                    "description": "按关键词检索已发布的法规原文，返回条文与出处。检索不到就说明没有，不要编造。",
                    "parameters": {
                        "type": "object",
                        "properties": {"query": {"type": "string", "description": "要检索的法规关键词或问题"}},
                        "required": ["query"],
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "verify_citation",
                    "description": "校验一段摘录是否逐字出现在条款原文里。",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "quote": {"type": "string", "description": "要校验的摘录"},
                            "clause_text": {"type": "string", "description": "条款原文"},
                        },
                        "required": ["quote", "clause_text"],
                    },
                },
            },
        ]

    # ---------- 三个工具 ----------

    def clause_context(self, clause_text: str) -> dict:
        """同一条款在原文件里的前后条款。找不到就如实说找不到。"""
        needle = _squeeze(clause_text)
        if not needle:
            return {"found": False, "items": [], "note": "没有给出要定位的原文"}
        for index, clause in enumerate(self.clauses):
            if needle in _squeeze(clause.text):
                lo = max(0, index - 2)
                hi = min(len(self.clauses), index + 3)
                return {
                    "found": True,
                    "items": [
                        {"file_name": c.file_name, "page_no": c.page_no, "text": c.text[:MAX_CONTEXT_CHARS]}
                        for c in self.clauses[lo:hi]
                    ][:MAX_CONTEXT_CLAUSES],
                }
        return {"found": False, "items": [], "note": "原文件里没有找到这段文字，请只依据给出的条款判断"}

    async def search_regulation(self, query: str) -> dict:
        """检索已发布的法规。项目关闭知识检索时不创建会话、不执行 SQL。"""
        if not self.knowledge_enabled:
            return {"insufficient": True, "items": [], "note": "项目设置已关闭法规知识检索，本次不提供法规原文"}
        if recall is None:
            return {"insufficient": True, "items": [], "note": "法规库尚未接入，本次不提供法规原文"}
        if not (query or "").strip():
            return {"insufficient": True, "items": [], "note": "没有给出检索词"}
        try:
            if self.session_factory is None:
                from app.core import db

                factory = db.session_factory()
            else:
                factory = self.session_factory
            async with factory() as session:
                rows = await recall(session, query, collections=["regulation"], domain=self.domain, project_id=self.project_id, top_k=REGULATION_TOP_K)
        except Exception as exc:  # noqa: BLE001 - 检索失败不能编造法条，也不能让审查报错
            return {"insufficient": True, "items": [], "note": f"法规检索不可用：{type(exc).__name__}"}
        items = [
            {
                "text": str(row.get("text", ""))[:REGULATION_CHARS],
                "title": row.get("title"),
                "clause_no": row.get("clause_no"),
                "item_id": row.get("item_id"),
                "score": row.get("score"),
            }
            for row in (rows or [])
        ]
        if not items:
            return {"insufficient": True, "items": [], "note": "法规库里没有检索到相关条文，不要编造法条"}
        return {"insufficient": False, "items": items}

    def citation_check(self, quote: str, clause_text: str) -> dict:
        passed = verify_quote(quote, clause_text)
        return {
            "passed": passed,
            "note": "摘录逐字可在原文找到" if passed else "摘录不是原文逐字，不能作为证据",
        }

    async def call(self, name: str, args: dict) -> dict:
        if name == "get_clause_context":
            return self.clause_context(str(args.get("clause_text", "")))
        if name == "search_regulation":
            return await self.search_regulation(str(args.get("query", "")))
        if name == "verify_citation":
            return self.citation_check(str(args.get("quote", "")), str(args.get("clause_text", "")))
        return {"error": "没有这个工具"}

    async def run(self, conversation: list[dict], tool_calls: list[dict], emit=None) -> list[dict]:
        """执行模型这一轮要的工具，把结果接回对话。每次调用都留痕。"""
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
            kind = "retrieve" if name == "search_regulation" else "tool_call"
            if emit is not None:
                await emit(
                    kind,
                    {"get_clause_context": "取条款上下文", "search_regulation": "检索法规", "verify_citation": "校验引文"}.get(
                        name, name
                    ),
                    json.dumps({"入参": args, "结果": result}, ensure_ascii=False)[:300],
                    duration_ms=duration,
                    payload={"tool": name, "arguments": args, "result": result},
                    status="ok" if not result.get("error") else "failed",
                )
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "name": name,
                    "content": json.dumps(result, ensure_ascii=False)[:1200],
                }
            )
        return messages
