"""智能体助手：面向分析人员的问答接口。

只做一件事：把用户的问题（可带当前项目编号）连同项目简况交给模型，把回答带回来。
助手不写业务数据、不改分析结论；它只解释概念、概括情况、提示风险，结论由人复核。

回答有两条通道：
- POST /chat：一次拿整段回答，简单可靠；
- POST /chat/stream：逐字推给浏览器（SSE），长回答不用盯着转圈等。
两条通道共用同一个准备函数，鉴权、项目范围、会话归属、落库与审计完全一致。
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from pydantic_ai.messages import FunctionToolCallEvent, FunctionToolResultEvent
from pydantic_ai.settings import ModelSettings
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import assistant_agent, assistant_settings
from app.api.projects import LEGACY_STAGE, PROJECT_STAGES
from app.api.utils import _current_user
from app.audit.service import record
from app.auth.access import ensure_project_access
from app.core import db
from app.core.errors import AppError, invalid, not_found
from app.inspection import policy as policy_service
from app.models import AnalysisPolicy, AssistantConversation, AssistantMessage, Bidder, Document, Finding, Project, Run
from app.schemas.inspection import STAGE_LABEL
from app.security.secret import decrypt

log = logging.getLogger("inspector")

router = APIRouter(prefix="/assistant", tags=["assistant"])
# 分析策略挂在 /api/analysis/policy：它影响分析引擎，不属于助手问答
policy_router = APIRouter(prefix="/analysis", tags=["analysis"])

MAX_MESSAGE_CHARS = 2000  # 超过就拒绝：一次提问不该是一篇作文
MAX_HISTORY_ENTRIES = 8  # 只带最近几轮，上下文太长既慢又贵
MAX_HISTORY_CHARS = 800  # 单轮历史截断，防止把长报告原样塞回模型
MAX_MEMORY_TURNS = 12  # 从库里补的会话记忆：最近六轮问答，换个页面接着聊也接得上
MAX_FINDINGS_IN_CONTEXT = 12  # 项目简况里最多带多少条线索标题
CHAT_TIMEOUT_S = 60.0
CHAT_MAX_TOKENS = 800

# 流式问答：整段回答没有 60 秒总上限，但两条保底线必须守住——
# 心跳让代理不掐空闲连接；空闲超时让挂住的流最终能以一句能懂的话收场
STREAM_HEARTBEAT_S = 15.0
STREAM_IDLE_TIMEOUT_S = 90.0
STREAM_MAX_TOKENS = 2000

# 流式帧里给工具起的中文名：界面显示「检索知识库」而不是函数名；没登记的（MCP 带来的）原样显示
TOOL_LABELS: dict[str, str] = {
    "read_project_clues": "读项目线索",
    "read_material_list": "读材料清单",
    "search_knowledge": "检索知识库",
    "get_rule": "按编号读规则",
    "read_entity_graph": "读实体关系图",
    "web_search": "全网检索",
    "read_web_page": "读取网页",
}

SYSTEM_PROMPT = (
    "你是「慧眼识标」的分析助手，服务于招投标围标串标风险分析工作。"
    "用业务语言回答：说“线索”“关联组”“招标文件体检”“投标文件分析”，不说技术术语。"
    "可以解释产品功能与九类围标串标特征的含义，也可以概括当前项目的情况。"
    "回答只能依据给出的项目简况，不得编造简况里没有的线索或数字。"
    "不下法律结论：只提示风险，由人复核。"
    "提到公司或投标人时，直接使用项目简况与线索里出现的原始企业名称，不要改写成“A公司”这类代称。"
    "回答一律使用纯文本：不要用 Markdown 星号加粗、井号标题或反引号。"
)


class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = ""


class ChatIn(BaseModel):
    message: str
    history: list[ChatTurn] = Field(default_factory=list)
    project_id: str | None = None
    # 会话编号：带上就续写这段会话，不带就新建一段
    conversation_id: str | None = None


class ChatAction(BaseModel):
    label: str
    to: str


class ToolUse(BaseModel):
    tool: str
    items: int = 0
    duration_ms: int = 0


class ChatOut(BaseModel):
    text: str
    actions: list[ChatAction] = Field(default_factory=list)
    conversation_id: str | None = None
    # 本轮问答里真调用过的只读工具（查了知识库几条、读了项目线索几条），界面据此显示痕迹
    tools: list[ToolUse] = Field(default_factory=list)


def _suggest_actions(message: str) -> list[ChatAction]:
    """按用户问题里的关键词推荐全局页面入口（最多 3 条）。

    只做很朴素的关键词匹配：命中才给，不硬凑。项目相关的跳转需要项目编号，
    由前端自己带当前项目，所以这里只推荐 /new、/projects、/knowledge 三个全局页面。
    """
    actions: list[ChatAction] = []
    if any(word in message for word in ("新建", "发起", "开始", "跑一次", "运行")):
        actions.append(ChatAction(label="新建分析", to="/new"))
    if "项目" in message:
        actions.append(ChatAction(label="我的项目", to="/projects"))
    if any(word in message for word in ("知识", "规则", "特征", "经验")):
        actions.append(ChatAction(label="知识库", to="/knowledge"))
    return actions[:3]


async def _project_context(session: AsyncSession, project: Project) -> str:
    """把项目简况压成几行文字放进系统提示。数字与线索标题都来自库里，不是模型编的。"""
    documents = (
        await session.execute(select(func.count()).select_from(Document).where(Document.project_id == project.id))
    ).scalar_one()
    bidders = (
        await session.execute(select(func.count()).select_from(Bidder).where(Bidder.project_id == project.id))
    ).scalar_one()
    stage = LEGACY_STAGE.get(project.stage, project.stage)
    lines = [
        "当前项目简况（仅供参考，可能不完整）：",
        f"- 项目名称：{project.name}",
        f"- 采购方式：{project.procurement_mode or '未填写'}",
        f"- 项目阶段：{PROJECT_STAGES.get(stage, stage)}",
        f"- 已上传材料 {documents} 份，已登记投标人 {bidders} 家",
    ]
    run = (
        await session.execute(
            select(Run).where(Run.project_id == project.id, Run.status == "succeeded").order_by(Run.created_at.desc())
        )
    ).scalars().first()
    if run is not None:
        summary = run.summary if isinstance(run.summary, dict) else {}
        line = f"- 最近一次分析：{STAGE_LABEL.get(run.stage, run.stage)}"
        if run.finished_at is not None:
            line += f"，完成于 {run.finished_at.strftime('%Y-%m-%d %H:%M')}"
        if summary.get("rating"):
            line += f"，综合风险等级「{summary['rating']}」"
        grades = summary.get("grades")
        if isinstance(grades, dict) and grades:
            line += "；各等级线索：" + "、".join(f"{name} {count} 条" for name, count in grades.items())
        lines.append(line)
        findings = list(
            (
                await session.execute(
                    select(Finding)
                    .where(Finding.run_id == run.id, Finding.channel == "finding")
                    .order_by(Finding.created_at)
                    .limit(MAX_FINDINGS_IN_CONTEXT)
                )
            ).scalars()
        )
        if findings:
            lines.append("- 部分线索：" + "；".join(f"{item.title}（{item.grade}）" for item in findings))
    return "\n".join(lines)


def _history_messages(history: list[ChatTurn]) -> list[Any]:
    """把前端传的历史轮次转成 pydantic-ai 的消息（只带文本，不带工具调用记录）。"""
    from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart

    messages: list[Any] = []
    for turn in history[-MAX_HISTORY_ENTRIES:]:
        text = turn.text.strip()[:MAX_HISTORY_CHARS]
        if not text:
            continue
        if turn.role == "user":
            messages.append(ModelRequest(parts=[UserPromptPart(content=text)]))
        else:
            messages.append(ModelResponse(parts=[TextPart(content=text)]))
    return messages


async def _mcp_toolsets(session: AsyncSession) -> list[Any]:
    """把启用的 MCP 服务挂成 pydantic-ai 的 toolset；连不上就不挂，不拦问答。"""
    from pydantic_ai.mcp import MCPToolset, StreamableHttpTransport

    from app.models import McpServer

    rows = list(
        (
            await session.execute(select(McpServer).where(McpServer.enabled.is_(True)))
        ).scalars()
    )
    toolsets: list[Any] = []
    for row in rows:
        headers: dict[str, str] = {}
        if row.headers_enc:
            try:
                stored = json.loads(decrypt(row.headers_enc))
                if isinstance(stored, dict):
                    headers = {str(k): str(v) for k, v in stored.items()}
            except Exception:  # noqa: BLE001 - 解不开就当没配
                log.warning("MCP 鉴权头解不开：%s", row.id)
        try:
            toolsets.append(
                MCPToolset(StreamableHttpTransport(row.url, headers=headers or None), id=row.name)
            )
        except Exception as exc:  # noqa: BLE001 - 单个服务构造失败不影响其余
            log.warning("MCP 服务 %s 挂载失败：%s", row.name, type(exc).__name__)
    return toolsets


# ---------- 问答：准备、整段回答与流式推送共用 ----------


@dataclass
class _PreparedChat:
    """一次问答共用的准备结果：整段与流式两条通道都从这里出发。"""

    message: str
    current: Any
    project: Project | None
    agent: Any
    deps: assistant_agent.AssistantDeps
    history: list[Any]
    conversation_id: str | None
    ip: str | None = None


async def _prepare_chat(body: ChatIn, request: Request, session: AsyncSession) -> _PreparedChat:
    """两条问答通道共用的准备：校验输入、项目范围与会话归属，再组提示词、挂工具、建 Agent。

    会话归属在这里卡：读与删早已按主人收窄（见 conversation_owner），写也不能例外——
    否则拿到别人的会话编号就能往里追加内容；管理员可以接手任意会话。
    """
    message = body.message.strip()
    if not message:
        raise invalid("请输入要问的问题")
    if len(body.message) > MAX_MESSAGE_CHARS:
        raise AppError("MESSAGE_TOO_LONG", "问题太长了，请精简后再问", status=413)

    current = _current_user(request)
    if body.conversation_id:
        owner = await assistant_settings.conversation_owner(session, body.conversation_id)
        if owner is None or (
            current is not None
            and owner != getattr(current, "id", None)
            and getattr(current, "role", None) != "admin"
        ):
            # 与读、删同一口径：不是你的会话一律按「没有这段会话」回答，不用状态码区分存在与否
            raise not_found("会话", body.conversation_id)

    project = None
    if body.project_id:
        project = await ensure_project_access(session, current, body.project_id)
        if project is None:
            raise not_found("项目", body.project_id)
    elif body.conversation_id:
        # 续写一段已有会话且这次没带项目：按会话记住的项目继续，不必让前端每次都传
        stored = await session.get(AssistantConversation, body.conversation_id)
        stored_project = getattr(stored, "project_id", None) if stored is not None else None
        if stored_project:
            project = await ensure_project_access(session, current, stored_project)
            if project is None:
                raise not_found("项目", stored_project)

    # 项目简况：进系统提示词，模型不必每条事实都查一次
    context = ""
    if project is not None:
        context = await _project_context(session, project)
    skill_prompt = await assistant_settings.enabled_prompt(session)
    if context:
        skill_prompt = f"{context}\n\n{skill_prompt}" if skill_prompt else context

    # 会话记忆：前端这次只带最近几轮；更早的都从库里补，换了页面、刷新、重新登录也接得上。
    # 与前端带来的历史按时间接在一起：库里的是已经落盘的，前端的是这一屏里还没落盘的（几乎没有）
    memory = await _conversation_memory(session, body.conversation_id, exclude=body.history)
    history = memory + _history_messages(body.history)

    # MCP 服务：把启用的服务挂成 toolset，助手就能调用它们提供的工具
    toolsets = await _mcp_toolsets(session)
    agent = assistant_agent.build_agent(skill_prompt, toolsets)
    if agent is None:
        raise AppError(
            "ASSISTANT_UNAVAILABLE",
            "还没有可用的模型配置",
            status=503,
            detail="在「模型服务」里配好提供方、模型名与密钥后再试",
        )

    deps = assistant_agent.AssistantDeps(session=session, project_id=project.id if project else None)
    return _PreparedChat(
        message=message,
        current=current,
        project=project,
        agent=agent,
        deps=deps,
        history=history,
        conversation_id=body.conversation_id,
        ip=request.client.host if request.client else None,
    )


async def _conversation_memory(
    session: AsyncSession,
    conversation_id: str | None,
    *,
    exclude: list[ChatTurn],
    limit: int = MAX_MEMORY_TURNS,
) -> list[Any]:
    """会话的长期记忆：这一会话前几轮已经落盘的问答，按时间正序取最近 limit 条。

    以前只把前端递过来的最近 8 轮交给模型，换页面、刷新之后上下文就断了。
    这里从库里补：同一段会话不管从哪个页面接着聊，模型都知道前面说过什么。
    exclude 里是前端这一屏里还没落盘的那几轮，避免重复。
    """
    if not conversation_id:
        return []
    rows = list(
        (
            await session.execute(
                select(AssistantMessage)
                .where(AssistantMessage.conversation_id == conversation_id)
                .order_by(AssistantMessage.id.desc())
                .limit(limit * 2)
            )
        ).scalars()
    )
    rows.reverse()
    stored = [{"role": row.role, "text": _clip(row.text, MAX_HISTORY_CHARS)} for row in rows if row.text.strip()]
    # 去掉尾部与前端带来的一样的几条（同一轮还没提交时可能出现）
    tail = [(item.role, item.text.strip()) for item in exclude if item.text.strip()]
    while stored and tail and (stored[-1]["role"], stored[-1]["text"].strip()) == tail[-1]:
        stored.pop()
        tail.pop()
    return _history_messages([ChatTurn(**item) for item in stored[-limit * 2 :]])


def _clip(text: str, limit: int) -> str:
    text = (text or "").strip()
    return text if len(text) <= limit else f"{text[:limit]}…"


async def _persist_turn(
    session: AsyncSession,
    prep: _PreparedChat,
    *,
    answer: str,
    used: list[dict[str, int]],
) -> tuple[Any, Any]:
    """一轮问答落库：用户消息与助手消息追加进会话，工具痕迹与审计一起记。

    answer 为空时不写助手消息——空回合只会让人以为回答丢了。
    不 commit：提交时机由调用方定（整段与流式不一样）。
    """
    conversation = await assistant_settings.ensure_conversation(
        session,
        conversation_id=prep.conversation_id,
        user_id=getattr(prep.current, "id", None),
        project_id=prep.project.id if prep.project else None,
        first_message=prep.message,
    )
    await assistant_settings.append_message(session, conversation, role="user", text=prep.message)
    assistant_message = None
    if answer:
        assistant_message = await assistant_settings.append_message(
            session,
            conversation,
            role="assistant",
            text=answer,
            tools=[{"tool": item["tool"], "items": item["count"]} for item in used],
        )
    await record(
        session,
        prep.current,
        "assistant.chat",
        "project",
        prep.project.id if prep.project else None,
        after={"chars": len(prep.message), "tools": [item["tool"] for item in used]},
        ip=prep.ip,
    )
    return conversation, assistant_message


def _tool_label(name: str) -> str:
    return TOOL_LABELS.get(name, name)


def _sse(event: str, data: dict) -> str:
    """一帧 SSE 报文：event 行 + data 行 + 空行。data 里的换行交给 JSON 转义，不拆多行。"""
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def _args_detail(args: Any) -> str:
    """工具入参压成一小段：界面显示查了什么，不展开完整参数。"""
    if isinstance(args, dict):
        try:
            args = json.dumps(args, ensure_ascii=False)
        except (TypeError, ValueError):
            args = str(args)
    return str(args or "").strip()[:60]


def _result_detail(content: Any) -> str:
    """工具返回压成一小段：优先报条数（查到几条），报不出就留空。"""
    if isinstance(content, dict):
        total = content.get("total")
        if isinstance(total, int):
            return f"{total} 条"
        items = content.get("items")
        if isinstance(items, list):
            return f"{len(items)} 条"
    if isinstance(content, list):
        return f"{len(content)} 条"
    return ""


async def _agent_events(
    agent: Any,
    message: str,
    deps: assistant_agent.AssistantDeps,
    history: list[Any],
) -> AsyncIterator[tuple[str, dict]]:
    """把 pydantic-ai 的一次运行转成流式事件：文字增量与工具的开始/结束。

    只依赖官方流式路径 Agent.iter → 节点迭代 → node.stream：
    - 模型请求节点的流带 stream_text：用 delta=True 逐字取；
    - 工具执行节点的流是事件序列：FunctionToolCallEvent（开始）、FunctionToolResultEvent（结束）。
    按流上有没有 stream_text 区分两种节点，不绑定节点类型，
    换 pydantic-ai 版本（或测试里换假实现）时这里都不用动。
    运行失败转成 error 事件：细节进日志，浏览器只拿到一句能懂的话，不带地址与密钥。
    """
    try:
        async with agent.iter(
            message,
            deps=deps,
            message_history=history,
            model_settings=ModelSettings(temperature=0.3, max_tokens=STREAM_MAX_TOKENS),
        ) as run:
            async for node in run:
                # 一次运行先过用户输入节点，最后过收尾节点，这两种节点没有流可读：直接走过去。
                # 只有模型请求节点与工具执行节点带 stream；在每种节点上都调 stream 会让整次问答报错收场。
                enter_stream = getattr(node, "stream", None)
                if enter_stream is None:
                    continue
                async with enter_stream(run.ctx) as node_stream:
                    stream_text = getattr(node_stream, "stream_text", None)
                    if stream_text is not None:
                        async for chunk in stream_text(delta=True, debounce_by=None):
                            if chunk:
                                yield "delta", {"text": chunk}
                    else:
                        async for event in node_stream:
                            if isinstance(event, FunctionToolCallEvent):
                                name = str(event.part.tool_name or "")
                                yield "tool", {
                                    "name": name,
                                    "label": _tool_label(name),
                                    "status": "start",
                                    "detail": _args_detail(getattr(event.part, "args", None)),
                                }
                            elif isinstance(event, FunctionToolResultEvent):
                                name = str(event.part.tool_name or "")
                                yield "tool", {
                                    "name": name,
                                    "label": _tool_label(name),
                                    "status": "end",
                                    "detail": _result_detail(event.part.content),
                                }
    except Exception as exc:  # noqa: BLE001 - 模型或工具失败都要给用户一句能懂的话
        log.warning("助手流式问答失败：%s: %s", type(exc).__name__, str(exc)[:200])
        yield "error", {"code": "ASSISTANT_UNAVAILABLE", "message": "助手服务暂时不可用，请稍后再试"}


async def _chat_stream_events(prep: _PreparedChat, request: Request, session: AsyncSession) -> AsyncIterator[str]:
    """SSE 帧生成器：事件帧之间插心跳注释，空闲太久就以 error 帧收场。

    pydantic-ai 的事件迭代跑在独立任务里往队列搬；主循环只等队列。
    心跳的 wait_for 超时只会取消一次 queue.get（安全），不会把模型流的等待拦腰砍断——
    直接对模型流的 __anext__ 设超时会把生成器停在半截，没法继续。
    """
    frames: asyncio.Queue = asyncio.Queue()

    async def produce() -> None:
        try:
            async for kind, payload in _agent_events(prep.agent, prep.message, prep.deps, prep.history):
                frames.put_nowait((kind, payload))
        except Exception as exc:  # noqa: BLE001 - 队列里只放能给人看的错误
            log.warning("助手流式问答中断：%s: %s", type(exc).__name__, str(exc)[:200])
            frames.put_nowait(("error", {"code": "ASSISTANT_UNAVAILABLE", "message": "助手服务暂时不可用，请稍后再试"}))
        frames.put_nowait((None, None))  # 结束哨兵

    producer = asyncio.create_task(produce())
    chunks: list[str] = []
    tool_counts: dict[str, int] = {}
    failure: dict | None = None
    disconnected = False
    last_event_at = time.monotonic()
    try:
        while True:
            if await request.is_disconnected():
                # 用户关了页面就别再烧模型了；已收到的半截话照常落库
                disconnected = True
                break
            try:
                kind, payload = await asyncio.wait_for(frames.get(), timeout=STREAM_HEARTBEAT_S)
            except TimeoutError:
                if time.monotonic() - last_event_at >= STREAM_IDLE_TIMEOUT_S:
                    log.warning("助手流式问答空闲超时：%ss 没有任何事件", STREAM_IDLE_TIMEOUT_S)
                    failure = {"code": "ASSISTANT_STREAM_TIMEOUT", "message": "助手回答等了太久没有消息，请稍后再试"}
                    break
                yield ": ping\n\n"  # 注释帧：浏览器会忽略，只为让中间代理别掐空闲连接
                continue
            if kind is None:
                break
            last_event_at = time.monotonic()
            if kind == "delta":
                chunks.append(str(payload.get("text") or ""))
                yield _sse("delta", payload)
            elif kind == "tool":
                name = str(payload.get("name") or "")
                if payload.get("status") == "start" and name:
                    tool_counts[name] = tool_counts.get(name, 0) + 1
                yield _sse("tool", payload)
            elif kind == "error":
                failure = payload
                break
    finally:
        producer.cancel()
        await asyncio.gather(producer, return_exceptions=True)

    answer = "".join(chunks).strip()
    used = [{"tool": name, "count": count} for name, count in tool_counts.items()]
    # 落库口径：正常答完（问与答都记，哪怕答的是空话）与失败/断线但已有半截话，都落库；
    # 一个字都没吐就失败或断线，什么都不写——只有问题没有回答的半轮不值得建会话。
    # 先提交再发 error/done 帧：客户端收到帧时数据必须已经在库里。
    conversation: Any = None
    assistant_message: Any = None
    if answer or (failure is None and not disconnected):
        try:
            conversation, assistant_message = await _persist_turn(session, prep, answer=answer, used=used)
            await session.commit()
        except Exception as exc:  # noqa: BLE001 - 保存失败也只说结果，不透库结构
            log.warning("助手流式问答落库失败：%s: %s", type(exc).__name__, str(exc)[:200])
            conversation, assistant_message = None, None
            if failure is None:
                failure = {"code": "ASSISTANT_SAVE_FAILED", "message": "回答没能保存下来，请稍后再试"}
    tools_used = [
        {"name": item["tool"], "label": _tool_label(item["tool"]), "count": item["count"]} for item in used
    ]
    if failure is not None:
        yield _sse("error", failure)
        return
    if disconnected:
        return
    yield _sse(
        "done",
        {
            "conversation_id": conversation.id if conversation is not None else None,
            "message_id": assistant_message.id if assistant_message is not None else None,
            "tools_used": tools_used,
        },
    )


@router.post("/chat", response_model=ChatOut)
async def chat(
    body: ChatIn,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> ChatOut:
    """回答分析人员的提问（整段返回）。

    走 pydantic-ai 的 Agent：模型可以自己调用只读工具（项目线索、材料、知识库、规则、实体图），
    工具参数由 Pydantic 校验，工具调用与重试由框架负责。带项目编号时把项目简况一起交给模型。
    """
    prep = await _prepare_chat(body, request, session)
    try:
        result = await prep.agent.run(
            prep.message,
            deps=prep.deps,
            message_history=prep.history,
            model_settings=ModelSettings(temperature=0.3, max_tokens=CHAT_MAX_TOKENS),
        )
    except Exception as exc:  # noqa: BLE001 - 模型或工具失败都要给用户一句能懂的话
        log.warning("助手问答失败：%s: %s", type(exc).__name__, str(exc)[:200])
        raise AppError(
            "ASSISTANT_UNAVAILABLE",
            "助手服务暂时不可用，请稍后再试",
            status=503,
            detail=f"{type(exc).__name__}: {str(exc)[:120]}",
        ) from None

    answer = (result.output or "").strip()
    # 工具痕迹：框架的消息里记着这一次调了哪些工具
    used = [
        {"tool": item["tool"], "count": item["calls"]}
        for item in assistant_agent.parse_tool_uses(result.all_messages())
    ]
    conversation, _assistant_message = await _persist_turn(session, prep, answer=answer, used=used)
    await session.commit()
    return ChatOut(
        text=answer,
        actions=_suggest_actions(prep.message),
        tools=[ToolUse(tool=item["tool"], items=item["count"], duration_ms=0) for item in used],
        conversation_id=conversation.id,
    )


@router.post("/chat/stream")
async def chat_stream(
    body: ChatIn,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> StreamingResponse:
    """回答分析人员的提问（SSE 流式推送）。

    帧协议（event 行 + 一行 JSON data）：
    - delta：{"text": 递增的文字}；
    - tool：{"name","label","status":"start"|"end","detail"} 工具调用的开始与结束；
    - done：{"conversation_id","message_id","tools_used":[{"name","label","count"}]}；
    - error：{"code","message"}，message 是能直接给人看的一句话。
    准备与落库和 /chat 完全共用：同样的鉴权、项目范围、会话归属、审计与工具痕迹；
    不带 conversation_id 时新建一段会话，done 帧把编号带回去。
    """
    prep = await _prepare_chat(body, request, session)
    return StreamingResponse(
        _chat_stream_events(prep, request, session),
        media_type="text/event-stream",  # Starlette 会补上 charset=utf-8
        # X-Accel-Buffering 让 nginx 这类反代不攒缓冲；每帧自带空行结尾，逐帧即发即写
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


# ---------- 分析策略 ----------


class PolicyIn(BaseModel):
    low_confidence_only: bool = True
    statutory_always: bool = True
    max_per_run: int = Field(default=12, ge=1, le=200)
    temperature: float = Field(default=0.1, ge=0, le=2)


class PolicyOut(PolicyIn):
    updated_by: str | None = None
    updated_at: str | None = None


@policy_router.get("/policy", response_model=PolicyOut)
async def get_analysis_policy(session: AsyncSession = Depends(db.get_session)) -> PolicyOut:
    """当前生效的分析策略。没配置过时返回默认值，和接入前完全一致。"""
    current = await policy_service.load(session)
    row = await session.get(AnalysisPolicy, "global")
    return PolicyOut(
        low_confidence_only=current.low_confidence_only,
        statutory_always=current.statutory_always,
        max_per_run=current.max_per_run,
        temperature=current.temperature,
        updated_by=row.updated_by if row is not None else None,
        updated_at=row.updated_at.isoformat() if row is not None and row.updated_at else None,
    )


@policy_router.put("/policy", response_model=PolicyOut)
async def update_analysis_policy(
    body: PolicyIn,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> PolicyOut:
    """保存分析策略：下一次分析即按新策略执行，历史结论不变。"""
    user = _current_user(request)
    saved = await policy_service.save(
        session,
        policy_service.Policy(
            low_confidence_only=body.low_confidence_only,
            statutory_always=body.statutory_always,
            max_per_run=body.max_per_run,
            temperature=body.temperature,
        ),
        user=getattr(user, "display_name", None) or getattr(user, "username", None),
    )
    await record(
        session,
        user,
        "analysis.policy_update",
        "policy",
        "global",
        None,
        {"low_confidence_only": saved.low_confidence_only, "statutory_always": saved.statutory_always, "max_per_run": saved.max_per_run, "temperature": saved.temperature},
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return PolicyOut(
        low_confidence_only=saved.low_confidence_only,
        statutory_always=saved.statutory_always,
        max_per_run=saved.max_per_run,
        temperature=saved.temperature,
        updated_by=getattr(user, "display_name", None) or getattr(user, "username", None),
        updated_at=None,
    )


# ---------- 会话、技能与 MCP 服务 ----------


class SkillUpdate(BaseModel):
    enabled: bool | None = None
    name: str | None = Field(default=None, max_length=80)
    description: str | None = Field(default=None, max_length=300)
    prompt: str | None = Field(default=None, max_length=8000)


class SkillIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=300)
    prompt: str = Field(min_length=1, max_length=8000)
    enabled: bool = True


class McpIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    enabled: bool = True
    # 鉴权头（如 Bearer xxx）；提交后只存密文，响应只回掩码
    auth_header: str | None = Field(default=None, max_length=2000)


@router.get("/conversations")
async def list_conversations(
    request: Request,
    page: int = 1,
    page_size: int = 20,
    session: AsyncSession = Depends(db.get_session),
) -> dict:
    """当前用户的助手会话列表，按最近一次更新倒序；分页，会话多了页面也不会被拖长。"""
    user = _current_user(request)
    user_id = getattr(user, "id", None)
    size = max(1, min(100, page_size))
    rows = await assistant_settings.list_conversations(session, user_id, limit=size, offset=(max(1, page) - 1) * size)
    total = (
        await session.execute(
            select(func.count()).select_from(AssistantConversation).where(
                *(AssistantConversation.user_id == user_id,) if user_id else ()
            )
        )
    ).scalar_one()
    return {"items": rows, "total": int(total), "page": max(1, page), "page_size": size}


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str, request: Request, session: AsyncSession = Depends(db.get_session)
) -> dict:
    """读一段会话。只能读自己的；拿别人的编号一律按「没有这段会话」处理。"""
    user = _current_user(request)
    owner = await assistant_settings.conversation_owner(session, conversation_id)
    if owner is None or (user is not None and owner != getattr(user, "id", None) and user.role != "admin"):
        raise not_found("会话", conversation_id)
    messages = await assistant_settings.conversation_messages(session, conversation_id)
    return {"id": conversation_id, "messages": messages}


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str, request: Request, session: AsyncSession = Depends(db.get_session)
) -> None:
    """删一段会话。只能删自己的；管理员可删任意会话。"""
    user = _current_user(request)
    actor_id = getattr(user, "id", None)
    is_admin = bool(user is not None and user.role == "admin")
    deleted = await assistant_settings.delete_conversation(
        session, conversation_id, user_id=None if is_admin else actor_id
    )
    if not deleted:
        raise not_found("会话", conversation_id)
    await session.commit()


@router.get("/skills")
async def list_skills(session: AsyncSession = Depends(db.get_session)) -> dict:
    """技能清单：内置四项，能开关、能改说明与提示词。"""
    rows = await assistant_settings.list_skills(session)
    await session.commit()  # 首次访问会补建内置技能
    return {
        "items": [
            {
                "key": row.key,
                "name": row.name,
                "description": row.description,
                "prompt": row.prompt,
                "enabled": row.enabled,
                "builtin": row.builtin,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
            for row in rows
        ]
    }


@router.post("/skills", status_code=201)
async def create_skill(body: SkillIn, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """新增自定义技能（或从文件导入技能）：保存后即可在对话中生效。"""
    try:
        row = await assistant_settings.create_skill(
            session,
            name=body.name,
            description=body.description,
            prompt=body.prompt,
            enabled=body.enabled,
        )
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _current_user(request),
        "assistant.skill_create",
        "assistant_skill",
        row.key,
        None,
        {"name": row.name, "prompt_chars": len(row.prompt)},
    )
    await session.commit()
    return {
        "key": row.key,
        "name": row.name,
        "description": row.description,
        "prompt": row.prompt,
        "enabled": row.enabled,
        "builtin": row.builtin,
        "updated_at": row.updated_at.isoformat() if row.updated_at else None,
    }


@router.put("/skills/{key}")
async def update_skill(
    key: str, body: SkillUpdate, request: Request, session: AsyncSession = Depends(db.get_session)
) -> dict:
    row = await assistant_settings.update_skill(
        session, key, enabled=body.enabled, name=body.name, description=body.description, prompt=body.prompt
    )
    if row is None:
        raise not_found("技能", key)
    await record(
        session,
        _current_user(request),
        "assistant.skill_update",
        "assistant_skill",
        key,
        None,
        {"enabled": row.enabled, "prompt_chars": len(row.prompt)},
    )
    await session.commit()
    return {
        "key": row.key,
        "name": row.name,
        "description": row.description,
        "prompt": row.prompt,
        "enabled": row.enabled,
        "builtin": row.builtin,
    }


@router.get("/mcp")
async def list_mcp(session: AsyncSession = Depends(db.get_session)) -> dict:
    """MCP 服务清单与各自的工具。"""
    return {"items": await assistant_settings.list_servers(session)}


@router.post("/mcp", status_code=201)
async def save_mcp(body: McpIn, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """新增或修改一个 MCP 服务；鉴权头只存密文。"""
    try:
        row = await assistant_settings.save_server(
            session,
            server_id=body.id,
            name=body.name,
            url=body.url,
            enabled=body.enabled,
            auth_header=body.auth_header,
            created_by=getattr(_current_user(request), "display_name", None),
        )
    except ValueError as exc:
        raise invalid(str(exc)) from None
    await record(
        session,
        _current_user(request),
        "assistant.mcp_save",
        "mcp_server",
        row.id,
        None,
        {"name": row.name, "url": row.url, "auth_changed": body.auth_header is not None},
    )
    await session.commit()
    items = await assistant_settings.list_servers(session)
    return next(item for item in items if item["id"] == row.id)


@router.delete("/mcp/{server_id}", status_code=204)
async def delete_mcp(server_id: str, session: AsyncSession = Depends(db.get_session)) -> None:
    await assistant_settings.delete_server(session, server_id)
    await session.commit()


@router.post("/mcp/{server_id}/probe")
async def probe_mcp(server_id: str, request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """探一次连通并列出工具：initialize → tools/list。"""
    from app.models import McpServer

    row = await session.get(McpServer, server_id)
    if row is None:
        raise not_found("MCP 服务", server_id)
    result = await asyncio.to_thread(assistant_settings.probe_server, row)
    await assistant_settings.apply_probe(session, row, result)
    await record(
        session,
        _current_user(request),
        "assistant.mcp_probe",
        "mcp_server",
        server_id,
        None,
        {"ok": result.ok, "tools": len(result.tools)},
    )
    await session.commit()
    return {"ok": result.ok, "message": result.message, "tools": result.tools, "latency_ms": result.latency_ms}
