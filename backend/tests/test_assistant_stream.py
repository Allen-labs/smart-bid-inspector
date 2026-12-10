"""智能体助手流式问答：权限登记、帧顺序、工具事件、失败落库、会话归属与心跳。

不碰真模型：把 assistant_agent.build_agent 换成假实现，只复刻
api/assistant.py 里 _agent_events 依赖的官方流式路径——
Agent.iter（异步上下文）→ 逐节点迭代 → node.stream：
- 模型请求节点的流带 stream_text(delta=True)，逐字吐文字；
- 工具执行节点的流是事件序列，吐 FunctionToolCallEvent / FunctionToolResultEvent。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

from conftest import TEST_ADMIN, _login
from httpx import ASGITransport, AsyncClient
from pydantic_ai.messages import FunctionToolCallEvent, FunctionToolResultEvent, ToolCallPart, ToolReturnPart
from sqlalchemy import select

from app import assistant_agent, assistant_settings
from app.audit.models import AuditLog
from app.auth import route_permissions
from app.auth.permissions import FINDING_VIEW
from app.core import db
from app.main import app
from app.models import AssistantConversation, AssistantMessage

# ---------- 假 Agent：复刻 _agent_events 用到的最小流式表面 ----------


@dataclass
class TextStep:
    """模型请求节点：这些字逐字吐；stall_s 在最后一片之前停住，用于心跳与空闲超时用例。"""

    chunks: list[str]
    stall_s: float = 0.0

    async def stream_text(self, *, delta: bool = False, debounce_by: float | None = 0.1) -> AsyncIterator[str]:
        for index, chunk in enumerate(self.chunks):
            if self.stall_s and index == len(self.chunks) - 1:
                await asyncio.sleep(self.stall_s)
            yield chunk


@dataclass
class BrokenTextStep:
    """模型请求节点：先吐几片字，然后断掉——模拟流中途失败。"""

    chunks: list[str]

    async def stream_text(self, *, delta: bool = False, debounce_by: float | None = 0.1) -> AsyncIterator[str]:
        for chunk in self.chunks:
            yield chunk
        raise RuntimeError("网关断了")


@dataclass
class ToolStep:
    """工具执行节点：这些事件逐个吐（真实的 pydantic-ai 事件对象）。"""

    events: list[Any] = field(default_factory=list)


class _Stream:
    """把一组条目包成异步迭代器。"""

    def __init__(self, items: list[Any]) -> None:
        self._items = items
        self._index = 0

    def __aiter__(self) -> _Stream:
        self._index = 0
        return self

    async def __anext__(self) -> Any:
        if self._index >= len(self._items):
            raise StopAsyncIteration
        item = self._items[self._index]
        self._index += 1
        return item


class _Node:
    """假节点：只带 node.stream 这个入口，吐出对应的流。"""

    def __init__(self, stream_obj: Any) -> None:
        self._stream_obj = stream_obj

    @asynccontextmanager
    async def stream(self, ctx: Any):
        yield self._stream_obj


class _PlainNode:
    """没有流的节点：真实的 pydantic-ai 每次运行都会先过一个用户输入节点，它上面没有 stream。"""


class _Run:
    """假 AgentRun：按顺序吐节点，带一个占位 ctx。"""

    def __init__(self, nodes: list[_Node]) -> None:
        self.ctx = object()
        self._stream = _Stream(nodes)

    def __aiter__(self) -> _Stream:
        return self._stream


class _FakeWholeResult:
    """假运行结果：整段接口只用到 output 与 all_messages 两个口。"""

    def __init__(self, output: str) -> None:
        self.output = output

    def all_messages(self) -> list:
        return []


class _FakeStreamAgent:
    """假 Agent：流式走 iter(...)+节点流，整段走 run(...)；两条路径都把参数记下来。

    steps 依次是 TextStep / BrokenTextStep / ToolStep / Exception（运行一启动就失败）。
    """

    def __init__(self, steps: list[Any], captured: dict) -> None:
        self._steps = steps
        self._captured = captured

    def _record(self, prompt, *, deps, message_history, model_settings) -> None:
        self._captured["prompt"] = prompt
        self._captured["kwargs"] = {
            "deps": deps,
            "message_history": message_history,
            "model_settings": model_settings,
        }

    @asynccontextmanager
    async def iter(self, prompt, *, deps=None, message_history=None, model_settings=None):
        self._record(prompt, deps=deps, message_history=message_history, model_settings=model_settings)
        nodes = []
        for step in self._steps:
            if isinstance(step, (TextStep, BrokenTextStep)):
                nodes.append(_Node(step))
            elif isinstance(step, ToolStep):
                nodes.append(_Node(_Stream(step.events)))
            else:
                raise step
        # 与真实运行一致：第一个节点是没有流的用户输入节点，接口必须跳过它而不是报错
        yield _Run([_PlainNode(), *nodes])

    async def run(self, prompt, *, deps=None, message_history=None, model_settings=None):
        self._record(prompt, deps=deps, message_history=message_history, model_settings=model_settings)
        return _FakeWholeResult("好的，接着说。")


def _install_fake(monkeypatch, steps: list[Any]) -> dict:
    """把 build_agent 换成假实现（api/assistant.py 按模块属性在调用时取），返回捕获参数的字典。"""
    captured: dict = {}

    def fake_build(skill_prompt="", toolsets=None):
        captured["skill_prompt"] = skill_prompt
        captured["toolsets"] = toolsets
        return _FakeStreamAgent(steps, captured)

    monkeypatch.setattr(assistant_agent, "build_agent", fake_build)
    return captured


def _call_event(name: str, args: dict | None = None) -> FunctionToolCallEvent:
    part = ToolCallPart(tool_name=name, args=json.dumps(args or {}, ensure_ascii=False), tool_call_id="call-1")
    return FunctionToolCallEvent(part=part)


def _result_event(name: str, content: Any) -> FunctionToolResultEvent:
    part = ToolReturnPart(tool_name=name, content=content, tool_call_id="call-1")
    return FunctionToolResultEvent(part=part)


# ---------- SSE 解析与查库小工具 ----------


def _parse_sse(text: str) -> list[tuple[str, dict]]:
    """把 SSE 文本拆成 (event, data) 列表；心跳注释帧（: 开头）不进列表。"""
    events: list[tuple[str, dict]] = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        name = ""
        data_lines: list[str] = []
        for line in block.split("\n"):
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                name = line[len("event:"):].strip()
            elif line.startswith("data:"):
                data_lines.append(line[len("data:"):].strip())
        if name:
            events.append((name, json.loads("\n".join(data_lines)) if data_lines else {}))
    return events


def _pings(text: str) -> int:
    return sum(1 for block in text.split("\n\n") if block.strip().startswith(":"))


async def _messages_of(conversation_id: str) -> list[AssistantMessage]:
    factory = db.session_factory()
    async with factory() as session:
        return list(
            (
                await session.execute(
                    select(AssistantMessage)
                    .where(AssistantMessage.conversation_id == conversation_id)
                    .order_by(AssistantMessage.id)
                )
            ).scalars()
        )


# ---------- 用例 ----------


async def test_stream_route_is_registered_like_chat():
    """POST /api/assistant/chat/stream 必须与 /chat 同一权限点：中间件 fail-closed，漏登记全被拒。"""
    assert route_permissions.is_registered("POST", "/api/assistant/chat/stream")
    assert route_permissions.required_permissions("POST", "/api/assistant/chat/stream") == (FINDING_VIEW,)


async def test_stream_requires_login():
    """没登录就被中间件拦下：流式与整段一样要能对应到人，审计才有意义。"""
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as anon:
        response = await anon.post("/api/assistant/chat/stream", json={"message": "你好"})
    assert response.status_code == 401
    assert response.json()["code"] == "AUTH_REQUIRED"


async def test_stream_rejects_an_oversized_message_before_streaming(client):
    """超长提问在准备阶段就被拒：错误要按统一结构回 JSON，而不是开一条流再断。"""
    response = await client.post("/api/assistant/chat/stream", json={"message": "长" * 2001})
    assert response.status_code == 413
    assert response.json()["code"] == "MESSAGE_TOO_LONG"


async def test_stream_frames_order_and_persistence(client, monkeypatch):
    """delta 帧按序到、done 收尾；回答全文与提问都落库，审计里记下问了几个字。"""
    captured = _install_fake(monkeypatch, [TextStep(["你好，", "先说结论。"])])
    response = await client.post("/api/assistant/chat/stream", json={"message": "这个项目要注意什么？  "})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-cache"
    assert response.headers["x-accel-buffering"] == "no"

    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["delta", "delta", "done"]
    assert events[0][1] == {"text": "你好，"}
    assert events[1][1] == {"text": "先说结论。"}
    done = events[2][1]
    assert done["tools_used"] == []
    assert done["conversation_id"] and done["message_id"]

    # 提问去掉首尾空白才交给模型与落库
    assert captured["prompt"] == "这个项目要注意什么？"
    # 流式放开输出预算：2000 tokens，温度仍取 0.3（ModelSettings 是 TypedDict，按字典取）
    settings = captured["kwargs"]["model_settings"]
    assert settings["max_tokens"] == 2000
    assert settings["temperature"] == 0.3

    rows = await _messages_of(done["conversation_id"])
    assert [(row.role, row.text) for row in rows] == [
        ("user", "这个项目要注意什么？"),
        ("assistant", "你好，先说结论。"),
    ]
    assert rows[1].tools == []

    factory = db.session_factory()
    async with factory() as session:
        audits = list(
            (await session.execute(select(AuditLog).where(AuditLog.action == "assistant.chat"))).scalars()
        )
    assert audits[-1].after["chars"] == len("这个项目要注意什么？")
    assert audits[-1].after["tools"] == []

    # 整段接口在同一会话上续问：两条通道共用会话与落库
    follow = await client.post(
        "/api/assistant/chat",
        json={"message": "继续", "conversation_id": done["conversation_id"]},
    )
    assert follow.status_code == 200
    assert follow.json()["conversation_id"] == done["conversation_id"]
    rows = await _messages_of(done["conversation_id"])
    assert len(rows) == 4  # 流式一轮 + 整段一轮


async def test_stream_tool_events_carry_chinese_labels(client, monkeypatch):
    """工具帧带中文名与条数；done 里汇总调用次数，落库的工具痕迹与整段接口同构。"""
    steps = [
        ToolStep(
            [
                _call_event("search_knowledge", {"query": "保证金"}),
                _result_event("search_knowledge", {"total": 3, "items": [1, 2, 3]}),
                _call_event("read_project_clues"),
                _result_event("read_project_clues", {"items": [1, 2]}),
                _call_event("mcp_unknown_tool"),
                _result_event("mcp_unknown_tool", "ok"),
            ]
        ),
        TextStep(["查到了。"]),
    ]
    _install_fake(monkeypatch, steps)
    response = await client.post("/api/assistant/chat/stream", json={"message": "保证金有什么要求？"})
    assert response.status_code == 200
    events = _parse_sse(response.text)
    tools = [data for name, data in events if name == "tool"]
    assert tools == [
        {"name": "search_knowledge", "label": "检索知识库", "status": "start", "detail": '{"query": "保证金"}'},
        {"name": "search_knowledge", "label": "检索知识库", "status": "end", "detail": "3 条"},
        {"name": "read_project_clues", "label": "读项目线索", "status": "start", "detail": "{}"},
        {"name": "read_project_clues", "label": "读项目线索", "status": "end", "detail": "2 条"},
        # 没登记过的工具名原样显示，不硬造一个中文名
        {"name": "mcp_unknown_tool", "label": "mcp_unknown_tool", "status": "start", "detail": "{}"},
        {"name": "mcp_unknown_tool", "label": "mcp_unknown_tool", "status": "end", "detail": ""},
    ]
    # 帧顺序：工具事件夹在文字增量之前，done 收尾
    assert [name for name, _ in events] == ["tool", "tool", "tool", "tool", "tool", "tool", "delta", "done"]
    done = events[-1][1]
    assert done["tools_used"] == [
        {"name": "search_knowledge", "label": "检索知识库", "count": 1},
        {"name": "read_project_clues", "label": "读项目线索", "count": 1},
        {"name": "mcp_unknown_tool", "label": "mcp_unknown_tool", "count": 1},
    ]

    rows = await _messages_of(done["conversation_id"])
    assert rows[1].tools == [
        {"tool": "search_knowledge", "items": 1},
        {"tool": "read_project_clues", "items": 1},
        {"tool": "mcp_unknown_tool", "items": 1},
    ]


async def test_stream_midway_failure_keeps_partial_answer(client, monkeypatch):
    """流到一半断掉：error 帧收尾说人话，半截回答照常落库，不丢用户的问题。"""
    _install_fake(monkeypatch, [BrokenTextStep(["部分", "回答"])])
    response = await client.post("/api/assistant/chat/stream", json={"message": "讲讲风险"})
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["delta", "delta", "error"]
    failure = events[-1][1]
    assert failure["code"] == "ASSISTANT_UNAVAILABLE"
    assert failure["message"] == "助手服务暂时不可用，请稍后再试"
    # 不许把异常原文（地址、密钥这类）透给浏览器
    assert "网关断了" not in response.text

    factory = db.session_factory()
    async with factory() as session:
        conversations = list(
            (
                await session.execute(
                    select(AssistantConversation).where(AssistantConversation.title == "讲讲风险")
                )
            ).scalars()
        )
    assert len(conversations) == 1
    rows = await _messages_of(conversations[0].id)
    assert [(row.role, row.text) for row in rows] == [("user", "讲讲风险"), ("assistant", "部分回答")]


async def test_stream_failure_with_no_text_persists_nothing(client, monkeypatch):
    """一个字都没吐就失败：不建会话、不写空回合，只给一句能懂的错误。"""
    _install_fake(monkeypatch, [RuntimeError("网关没有配置")])
    response = await client.post("/api/assistant/chat/stream", json={"message": "这次不会有回答"})
    assert response.status_code == 200
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["error"]
    assert events[0][1]["message"] == "助手服务暂时不可用，请稍后再试"

    factory = db.session_factory()
    async with factory() as session:
        rows = list(
            (await session.execute(select(AssistantMessage).where(AssistantMessage.text == "这次不会有回答"))).scalars()
        )
    assert rows == []


async def test_stream_sends_heartbeat_and_gives_up_when_idle(client, monkeypatch):
    """模型迟迟不吐字：心跳注释帧让代理别掐线，空闲超时后以 error 帧收场，半截话落库。"""
    from app.api import assistant as assistant_api

    monkeypatch.setattr(assistant_api, "STREAM_HEARTBEAT_S", 0.01)
    monkeypatch.setattr(assistant_api, "STREAM_IDLE_TIMEOUT_S", 0.05)
    # 第一片字立刻到；第二片之前停住 30 秒——空闲计时从上一片字算起，停住的是两片之间
    _install_fake(monkeypatch, [TextStep(["先说这半句。"]), TextStep(["后期才到"], stall_s=30.0)])
    response = await client.post("/api/assistant/chat/stream", json={"message": "慢慢答"})
    assert response.status_code == 200
    assert _pings(response.text) >= 2, "空闲期间应有心跳注释帧"
    events = _parse_sse(response.text)
    assert [name for name, _ in events] == ["delta", "error"]
    assert events[-1][1]["code"] == "ASSISTANT_STREAM_TIMEOUT"
    assert events[-1][1]["message"] == "助手回答等了太久没有消息，请稍后再试"

    factory = db.session_factory()
    async with factory() as session:
        conversations = list(
            (
                await session.execute(select(AssistantConversation).where(AssistantConversation.title == "慢慢答"))
            ).scalars()
        )
    assert len(conversations) == 1
    rows = await _messages_of(conversations[0].id)
    assert [(row.role, row.text) for row in rows] == [("user", "慢慢答"), ("assistant", "先说这半句。")]


async def test_stream_and_chat_reject_foreign_conversation(client, login_as, monkeypatch):
    """别人的会话编号：流式与整段一律按「没有这段会话」拒掉；管理员可以接手。"""
    factory = db.session_factory()
    async with factory() as session:
        conversation = await assistant_settings.ensure_conversation(
            session, conversation_id=None, user_id="owner-user", project_id=None, first_message="别人的会话"
        )
        await assistant_settings.append_message(session, conversation, role="user", text="主人才能续写")
        await session.commit()
        conversation_id = conversation.id

    _install_fake(monkeypatch, [TextStep(["好的。"])])
    await login_as("reviewer")
    streaming = await client.post(
        "/api/assistant/chat/stream", json={"message": "我能续写吗", "conversation_id": conversation_id}
    )
    assert streaming.status_code == 404, streaming.text
    whole = await client.post(
        "/api/assistant/chat", json={"message": "我能续写吗", "conversation_id": conversation_id}
    )
    assert whole.status_code == 404, whole.text

    # 管理员接手：允许续写，回答写进同一段会话
    await _login(client, TEST_ADMIN)
    allowed = await client.post(
        "/api/assistant/chat/stream", json={"message": "管理员看看", "conversation_id": conversation_id}
    )
    assert allowed.status_code == 200, allowed.text
    done = _parse_sse(allowed.text)[-1][1]
    assert done["conversation_id"] == conversation_id
    rows = await _messages_of(conversation_id)
    assert rows[-1].role == "assistant" and rows[-1].text == "好的。"
