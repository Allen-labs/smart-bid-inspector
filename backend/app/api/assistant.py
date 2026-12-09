"""智能体助手：面向审查人员的问答接口。

只做一件事：把用户的问题（可带当前项目编号）连同项目简况交给模型，把回答带回来。
助手不写业务数据、不改审查结论；它只解释概念、概括情况、提示风险，结论由人复核。
"""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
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
from app.models import AnalysisPolicy, Bidder, Document, Finding, Project, Run
from app.schemas.inspection import STAGE_LABEL
from app.security.secret import decrypt

log = logging.getLogger("inspector")

router = APIRouter(prefix="/assistant", tags=["assistant"])
# 分析策略挂在 /api/analysis/policy：它影响分析引擎，不属于助手问答
policy_router = APIRouter(prefix="/analysis", tags=["analysis"])

MAX_MESSAGE_CHARS = 2000  # 超过就拒绝：一次提问不该是一篇作文
MAX_HISTORY_ENTRIES = 8  # 只带最近几轮，上下文太长既慢又贵
MAX_HISTORY_CHARS = 800  # 单轮历史截断，防止把长报告原样塞回模型
MAX_FINDINGS_IN_CONTEXT = 12  # 项目简况里最多带多少条线索标题
CHAT_TIMEOUT_S = 60.0
CHAT_MAX_TOKENS = 800

SYSTEM_PROMPT = (
    "你是「慧眼识标」的审查助手，服务于招投标围标串标风险分析工作。"
    "用业务语言回答：说“审查发现”“线索”“招标文件审查”“投标文件审查”，不说技术术语。"
    "可以解释产品功能与九类围标串标特征的含义，也可以概括当前项目的情况。"
    "回答只能依据给出的项目简况，不得编造简况里没有的审查发现或数字。"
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
        actions.append(ChatAction(label="新建审查", to="/new"))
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
        line = f"- 最近一次审查：{STAGE_LABEL.get(run.stage, run.stage)}"
        if run.finished_at is not None:
            line += f"，完成于 {run.finished_at.strftime('%Y-%m-%d %H:%M')}"
        if summary.get("rating"):
            line += f"，综合评级「{summary['rating']}」"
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
            lines.append("- 部分审查发现：" + "；".join(f"{item.title}（{item.grade}）" for item in findings))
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


@router.post("/chat", response_model=ChatOut)
async def chat(
    body: ChatIn,
    request: Request,
    session: AsyncSession = Depends(db.get_session),
) -> ChatOut:
    """回答审查人员的提问。

    走 pydantic-ai 的 Agent：模型可以自己调用只读工具（项目线索、材料、知识库、规则、实体图），
    工具参数由 Pydantic 校验，工具调用与重试由框架负责。带项目编号时把项目简况一起交给模型。
    """
    message = body.message.strip()
    if not message:
        raise invalid("请输入要问的问题")
    if len(body.message) > MAX_MESSAGE_CHARS:
        raise AppError("MESSAGE_TOO_LONG", "问题太长了，请精简后再问", status=413)

    current = _current_user(request)
    project = None
    if body.project_id:
        project = await ensure_project_access(session, current, body.project_id)
        if project is None:
            raise not_found("项目", body.project_id)

    # 项目简况：进系统提示词，模型不必每条事实都查一次
    context = ""
    if project is not None:
        context = await _project_context(session, project)
    skill_prompt = await assistant_settings.enabled_prompt(session)
    if context:
        skill_prompt = f"{context}\n\n{skill_prompt}" if skill_prompt else context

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

    deps = assistant_agent.AssistantDeps(
        session=session, project_id=project.id if project else None
    )
    history = _history_messages(body.history)
    try:
        result = await agent.run(
            message,
            deps=deps,
            message_history=history,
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
        {"tool": item["tool"], "items": item["calls"], "duration_ms": 0}
        for item in assistant_agent.parse_tool_uses(result.all_messages())
    ]

    conversation = await assistant_settings.ensure_conversation(
        session,
        conversation_id=body.conversation_id,
        user_id=getattr(current, "id", None),
        project_id=project.id if project else None,
        first_message=message,
    )
    await assistant_settings.append_message(session, conversation, role="user", text=message)
    await assistant_settings.append_message(
        session,
        conversation,
        role="assistant",
        text=answer,
        tools=[{"tool": item["tool"], "items": item["items"]} for item in used],
    )
    await record(
        session,
        current,
        "assistant.chat",
        "project",
        project.id if project else None,
        after={"chars": len(message), "tools": [item["tool"] for item in used]},
        ip=request.client.host if request.client else None,
    )
    await session.commit()
    return ChatOut(
        text=answer,
        actions=_suggest_actions(message),
        tools=[ToolUse(tool=item["tool"], items=item["items"], duration_ms=item["duration_ms"]) for item in used],
        conversation_id=conversation.id,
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


class McpIn(BaseModel):
    id: str | None = None
    name: str = Field(min_length=1, max_length=80)
    url: str = Field(min_length=8, max_length=500)
    enabled: bool = True
    # 鉴权头（如 Bearer xxx）；提交后只存密文，响应只回掩码
    auth_header: str | None = Field(default=None, max_length=2000)


@router.get("/conversations")
async def list_conversations(request: Request, session: AsyncSession = Depends(db.get_session)) -> dict:
    """当前用户的助手会话列表，按最近一次更新倒序。"""
    user = _current_user(request)
    rows = await assistant_settings.list_conversations(session, getattr(user, "id", None))
    return {"items": rows}


@router.get("/conversations/{conversation_id}")
async def get_conversation(
    conversation_id: str, request: Request, session: AsyncSession = Depends(db.get_session)
) -> dict:
    """读一段会话。只能读自己的；拿别人的编号一律按“没有这段会话”处理。"""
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
