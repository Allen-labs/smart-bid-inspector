"""助手的会话、技能与 MCP 服务。

三件事：
- 会话：问答落库，换页面、重进系统都还在；可以继续问、可以删。
- 技能：一段可开关的提示词扩展。打开后拼进系统提示词，助手就按这套要求作答。
  内置四项，说明与提示词都能改——「能不能配 skill」的答案是：能配，而且是真生效。
- MCP 服务：外部工具的接入点。按 MCP 规范的 streamable_http 传输（POST JSON-RPC）
  对接：能配地址、鉴权头、探连通、列工具；工具列出来后可以逐个开关。

凭据与鉴权头只存密文，响应只回掩码。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AssistantConversation, AssistantMessage, AssistantSkill, McpServer
from app.security.secret import decrypt, encrypt, mask

log = logging.getLogger("inspector")

MCP_TIMEOUT_S = 15.0

# 内置技能：提示词就是“这套活怎么干”。默认关闭，管理员按需打开。
BUILTIN_SKILLS: list[dict[str, Any]] = [
    {
        "key": "clue-walkthrough",
        "name": "逐条线索讲证据",
        "description": "把一条线索的原文、规则判定与下一步核实串起来讲，适合复核前逐条过。",
        "prompt": (
            "用户会让你讲解某条线索时，按这个顺序讲：1）线索讲的是什么事实，用一句话；2）原文在哪里，"
            "引用证据编号与摘录；3）规则为什么这么判，命中哪条规则、判定信号是什么；4）模型意见与规则等级是否一致，"
            "不一致时以哪个为准；5）下一步核实什么，给出可执行的动作。不要下法律结论。"
        ),
    },
    {
        "key": "group-briefing",
        "name": "关联组口头汇报",
        "description": "按关联组生成一段可以直接念的汇报稿，适合会上讲。",
        "prompt": (
            "用户要汇报某个关联组时，输出一段可以直接念的稿子：先说结论（哪几家、什么等级），"
            "再说依据（几类特征、几条线索、最硬的一条是什么），最后说下一步要谁做什么。"
            "口语化、短句、不用 Markdown；控制在 200 字以内。"
        ),
    },
    {
        "key": "gap-advice",
        "name": "缺件补证建议",
        "description": "按未分析的类别列出要补哪些材料、补了能多分析什么。",
        "prompt": (
            "用户问还缺什么时，先查项目材料清单与线索，再按“缺什么 → 补了能多分析哪几类 → 去哪补”列出来。"
            "只列真的缺的，不要泛泛而谈；补不了的要如实说补不了。"
        ),
    },
    {
        "key": "qa-structured",
        "name": "四段式作答",
        "description": "回答统一按“结论、事实、推断、建议”四段；默认开启。",
        "prompt": (
            "回答一律分四段：结论（一句话）、事实（可核对的原文与数字）、推断（意味着什么、有哪些合理解释）、"
            "建议（下一步做什么）。没有把握的部分写明“没有把握”，不要编。"
        ),
    },
]


# ---------- 技能 ----------


async def ensure_skills(session: AsyncSession) -> None:
    """内置技能缺哪条补哪条；已有的不覆盖（管理员可能改过说明）。"""
    existing = {row.key for row in (await session.execute(select(AssistantSkill))).scalars()}
    for item in BUILTIN_SKILLS:
        if item["key"] in existing:
            continue
        session.add(
            AssistantSkill(
                key=item["key"],
                name=item["name"],
                description=item["description"],
                prompt=item["prompt"],
                enabled=item["key"] == "qa-structured",
                builtin=True,
            )
        )
    await session.flush()


async def list_skills(session: AsyncSession) -> list[AssistantSkill]:
    await ensure_skills(session)
    return list((await session.execute(select(AssistantSkill).order_by(AssistantSkill.key))).scalars())


async def create_skill(
    session: AsyncSession,
    *,
    name: str,
    description: str = "",
    prompt: str,
    enabled: bool = False,
) -> AssistantSkill:
    """新增一条自定义技能（非内置）：生成稳定 key，打开后拼进系统提示词。"""
    import uuid

    clean_name = (name or "").strip()[:80]
    if not clean_name or not (prompt or "").strip():
        raise ValueError("技能名称与提示词不能为空")
    key = f"custom-{uuid.uuid4().hex[:10]}"
    row = AssistantSkill(
        key=key,
        name=clean_name,
        description=(description or "").strip()[:300],
        prompt=prompt.strip()[:8000],
        enabled=bool(enabled),
        builtin=False,
    )
    session.add(row)
    await session.flush()
    return row


async def update_skill(
    session: AsyncSession,
    key: str,
    *,
    enabled: bool | None = None,
    name: str | None = None,
    description: str | None = None,
    prompt: str | None = None,
) -> AssistantSkill | None:
    row = await session.get(AssistantSkill, key)
    if row is None:
        return None
    if enabled is not None:
        row.enabled = bool(enabled)
    if name is not None and name.strip():
        row.name = name.strip()[:80]
    if description is not None:
        row.description = description.strip()[:300]
    if prompt is not None and prompt.strip():
        row.prompt = prompt.strip()[:8000]
    await session.flush()
    return row


async def enabled_prompt(session: AsyncSession) -> str:
    """已启用技能的提示词拼起来，放在系统提示词后面。"""
    rows = [row for row in await list_skills(session) if row.enabled]
    if not rows:
        return ""
    return "\n\n以下是已启用的技能要求，回答时一并遵守：\n" + "\n".join(f"- {row.name}：{row.prompt}" for row in rows)


# ---------- 会话 ----------


async def ensure_conversation(
    session: AsyncSession,
    *,
    conversation_id: str | None,
    user_id: str | None,
    project_id: str | None,
    first_message: str,
) -> AssistantConversation:
    if conversation_id:
        row = await session.get(AssistantConversation, conversation_id)
        if row is not None:
            return row
    row = AssistantConversation(
        user_id=user_id,
        project_id=project_id,
        title=(first_message.strip()[:40] or "新的对话"),
    )
    session.add(row)
    await session.flush()
    return row


async def append_message(
    session: AsyncSession,
    conversation: AssistantConversation,
    *,
    role: str,
    text: str,
    tools: list[dict] | None = None,
) -> AssistantMessage:
    row = AssistantMessage(conversation_id=conversation.id, role=role, text=text, tools=tools or [])
    session.add(row)
    conversation.updated_at = datetime.now(UTC)
    await session.flush()
    return row


async def list_conversations(
    session: AsyncSession, user_id: str | None, limit: int = 30, offset: int = 0
) -> list[dict]:
    stmt = (
        select(AssistantConversation)
        .order_by(AssistantConversation.updated_at.desc())
        .offset(max(0, offset))
        .limit(limit)
    )
    if user_id:
        stmt = stmt.where(AssistantConversation.user_id == user_id)
    rows = list((await session.execute(stmt)).scalars())
    out: list[dict] = []
    for row in rows:
        count = len(
            (
                await session.execute(
                    select(AssistantMessage.id).where(AssistantMessage.conversation_id == row.id).limit(200)
                )
            )
            .scalars()
            .all()
        )
        out.append(
            {
                "id": row.id,
                "title": row.title,
                "project_id": row.project_id,
                "message_count": count,
                "updated_at": row.updated_at.isoformat() if row.updated_at else None,
            }
        )
    return out


async def conversation_owner(session: AsyncSession, conversation_id: str) -> str | None:
    """会话归属的用户编号；会话不存在时返回 None。

    读和删都必须先过这一关。以前只按会话编号查，任何登录用户拿到别人的编号
    就能读到或删掉对方的助手对话（IDOR）；编号不好猜不等于授权没问题。
    """
    row = await session.get(AssistantConversation, conversation_id)
    return row.user_id if row is not None else None


async def conversation_messages(session: AsyncSession, conversation_id: str) -> list[dict]:
    rows = list(
        (
            await session.execute(
                select(AssistantMessage)
                .where(AssistantMessage.conversation_id == conversation_id)
                .order_by(AssistantMessage.id)
            )
        ).scalars()
    )
    return [
        {
            "role": row.role,
            "text": row.text,
            "tools": row.tools or [],
            "at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


async def delete_conversation(session: AsyncSession, conversation_id: str, *, user_id: str | None = None) -> bool:
    row = await session.get(AssistantConversation, conversation_id)
    if row is None:
        return False
    # 传了 user_id 就只允许删自己的；不传表示管理员/内部调用
    if user_id is not None and row.user_id != user_id:
        return False
    await session.execute(
        AssistantMessage.__table__.delete().where(AssistantMessage.conversation_id == conversation_id)
    )
    await session.delete(row)
    await session.flush()
    return True


# ---------- MCP 服务 ----------


@dataclass
class McpResult:
    ok: bool
    message: str
    tools: list[dict[str, Any]]
    latency_ms: int = 0


def _mcp_headers(server: McpServer) -> dict[str, str]:
    headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
    if server.headers_enc:
        try:
            stored = json.loads(decrypt(server.headers_enc))
            if isinstance(stored, dict):
                headers.update({str(k): str(v) for k, v in stored.items()})
        except Exception:  # noqa: BLE001 - 解不开就当没配，不抛给界面
            log.warning("MCP 鉴权头解不开：%s", server.id)
    return headers


def _rpc(url: str, headers: dict[str, str], method: str, params: dict | None = None) -> dict:
    """发一条 JSON-RPC。MCP 的 HTTP 传输可能回 application/json，也可能回 SSE 流，两种都认。"""
    payload = {"jsonrpc": "2.0", "id": 1, "method": method}
    if params is not None:
        payload["params"] = params
    response = httpx.post(url, headers=headers, json=payload, timeout=MCP_TIMEOUT_S)
    response.raise_for_status()
    text = response.text.strip()
    if text.startswith("event:") or "data:" in text[:200]:
        # SSE：取最后一条 data 行
        lines = [line[5:].strip() for line in text.splitlines() if line.startswith("data:")]
        text = lines[-1] if lines else "{}"
    return json.loads(text)


def probe_server(server: McpServer) -> McpResult:
    """探连通并列出工具：initialize → tools/list。同步实现，调用方放进线程。"""
    import time

    started = time.perf_counter()
    headers = _mcp_headers(server)
    try:
        init = _rpc(
            server.url,
            headers,
            "initialize",
            {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "smart-bid-inspector", "version": "1.0"},
            },
        )
        if "error" in init:
            return McpResult(False, f"初始化被拒：{init['error'].get('message', '未知原因')}", [], _ms(started))
        listing = _rpc(server.url, headers, "tools/list", {})
        if "error" in listing:
            return McpResult(False, f"列工具失败：{listing['error'].get('message', '未知原因')}", [], _ms(started))
        tools = [
            {
                "name": str(item.get("name") or ""),
                "description": str(item.get("description") or "")[:200],
                "enabled": True,
            }
            for item in (listing.get("result") or {}).get("tools") or []
            if isinstance(item, dict) and item.get("name")
        ]
        return McpResult(True, f"连通正常，列出 {len(tools)} 个工具", tools, _ms(started))
    except httpx.HTTPStatusError as exc:
        return McpResult(False, f"HTTP {exc.response.status_code}：{exc.response.text[:160]}", [], _ms(started))
    except httpx.HTTPError as exc:
        return McpResult(False, f"连不上：{type(exc).__name__}", [], _ms(started))
    except json.JSONDecodeError:
        return McpResult(False, "返回的不是 JSON-RPC 报文", [], _ms(started))


def _ms(started: float) -> int:
    import time

    return int((time.perf_counter() - started) * 1000)


async def list_servers(session: AsyncSession) -> list[dict]:
    rows = list((await session.execute(select(McpServer).order_by(McpServer.created_at))).scalars())
    return [
        {
            "id": row.id,
            "name": row.name,
            "url": row.url,
            "transport": row.transport,
            "enabled": row.enabled,
            "status": row.status,
            "status_detail": row.status_detail,
            "tools": row.tools or [],
            "has_auth": bool(row.headers_enc),
            "auth_masked": _safe_mask(row) if row.headers_enc else "",
            "created_by": row.created_by,
            "created_at": row.created_at.isoformat() if row.created_at else None,
        }
        for row in rows
    ]


def _safe_mask(server: McpServer) -> str:
    """鉴权头不回显：只给“已配置”与打码。"""
    return mask(_masked_auth(server) or "configured")


def _masked_auth(server: McpServer) -> str:
    try:
        stored = json.loads(decrypt(server.headers_enc))
        if isinstance(stored, dict) and stored:
            return " / ".join(f"{key}: {value}" for key, value in stored.items())
    except Exception:  # noqa: BLE001
        return ""
    return ""


async def save_server(
    session: AsyncSession,
    *,
    server_id: str | None,
    name: str,
    url: str,
    enabled: bool,
    auth_header: str | None,
    created_by: str | None,
) -> McpServer:
    cleaned_url = (url or "").strip()
    if not cleaned_url.startswith(("http://", "https://")):
        raise ValueError("MCP 服务地址要以 http:// 或 https:// 开头")
    row = await session.get(McpServer, server_id) if server_id else None
    if row is None:
        row = McpServer(id=None, name=name.strip()[:80], url=cleaned_url, created_by=created_by)  # type: ignore[arg-type]
        session.add(row)
    row.name = name.strip()[:80] or "未命名服务"
    row.url = cleaned_url[:500]
    row.enabled = bool(enabled)
    if auth_header is not None:
        header_text = auth_header.strip()
        row.headers_enc = encrypt(json.dumps({"Authorization": header_text}, ensure_ascii=False)) if header_text else None
    await session.flush()
    return row


async def delete_server(session: AsyncSession, server_id: str) -> bool:
    row = await session.get(McpServer, server_id)
    if row is None:
        return False
    await session.delete(row)
    await session.flush()
    return True


async def apply_probe(session: AsyncSession, row: McpServer, result: McpResult) -> McpServer:
    row.status = "ok" if result.ok else "failed"
    row.status_detail = result.message[:300]
    if result.ok:
        existing = {item.get("name"): item for item in (row.tools or []) if isinstance(item, dict)}
        row.tools = [
            {**tool, "enabled": bool(existing.get(tool["name"], {}).get("enabled", True))} for tool in result.tools
        ]
    await session.flush()
    return row
