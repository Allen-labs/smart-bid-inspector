"""响应脱敏中间件：对 /api 的 JSON 响应统一打码。

契约 §1：响应里的手机号、身份证号、邮箱、银行账号按查看者脱敏；领导与访客一律脱敏；导出默认脱敏。
本版的口径更严：除公开接口外，所有角色的 JSON 响应都脱敏——
未脱敏的数据只有一条路出去：带有效一次性下载凭证的导出请求（见 app/auth/approvals.py 的 guard_raw_export）。

用纯 ASGI 中间件实现：只在响应是 JSON 时把响应体攒起来改写，
事件流（SSE）、文件下载、压缩前的原样透传，不影响边产边发。

安装顺序（协调者合入 main.py 时照做）：先 install_redaction(app)，再 install_auth(app)，
这样认证在最外层、request.state.user 已经写好，脱敏才认得出“带凭证的导出请求”。
顺序装反也能工作，只是拿不到用户信息，会一律脱敏——这是安全的一侧。
"""

from __future__ import annotations

import json
import logging
from urllib.parse import parse_qs

from fastapi import FastAPI
from starlette.datastructures import Headers

from app.auth import route_permissions
from app.security.redaction import redact

log = logging.getLogger("inspector")

EXPORT_TOKEN_HEADER = "x-export-token"
EXPORT_TOKEN_QUERY = ("export_token", "raw_token")


def _token_from(scope) -> str:
    headers = Headers(scope=scope)
    token = headers.get(EXPORT_TOKEN_HEADER)
    if token:
        return token
    query = scope.get("query_string") or b""
    if not query:
        return ""
    parsed = parse_qs(query.decode("latin-1"))
    for name in EXPORT_TOKEN_QUERY:
        values = parsed.get(name)
        if values:
            return values[0]
    return ""


async def _raw_export_allowed(scope, token: str) -> bool:
    """这次请求是不是“带有效一次性凭证的导出”：是则不脱敏。凭证只看不消耗，消耗在 guard_raw_export。"""
    from app.auth import approvals  # 局部导入：避免安全模块与认证模块互相依赖
    from app.core import db

    path = scope.get("path", "")
    parts = [part for part in path.split("/") if part]
    # /api/runs/{run_id}/report 之类的导出路径：取 runs 后面那一段作为运行编号
    if "runs" not in parts:
        return False
    run_id = parts[parts.index("runs") + 1] if parts.index("runs") + 1 < len(parts) else ""
    if not run_id:
        return False
    try:
        factory = db.session_factory()
        async with factory() as session:
            return await approvals.peek_export_token(session, run_id, token) is not None
    except Exception as exc:  # noqa: BLE001 - 判断不了就按脱敏处理
        log.warning("校验导出凭证失败，按脱敏处理：%s %s", type(exc).__name__, exc)
        return False


class RedactionMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or not route_permissions.is_api_path(scope.get("path", "")):
            await self.app(scope, receive, send)
            return
        token = _token_from(scope)
        if token and await _raw_export_allowed(scope, token):
            await self.app(scope, receive, send)
            return

        state: dict = {"start": None, "chunks": [], "buffering": False}

        async def send_wrapper(message):
            if message["type"] == "http.response.start":
                headers = Headers(raw=message["headers"])
                content_type = headers.get("content-type", "")
                if "application/json" in content_type.lower():
                    state["buffering"] = True
                    state["start"] = message
                    return  # 先不往下发，等响应体收全
                await send(message)
                return
            if not state["buffering"]:
                await send(message)
                return
            body = message.get("body", b"")
            if body:
                state["chunks"].append(body)
            if message.get("more_body"):
                return
            await _flush(state, send)

        await self.app(scope, receive, send_wrapper)


async def _flush(state: dict, send) -> None:
    start = state["start"]
    raw = b"".join(state["chunks"])
    state["start"], state["chunks"], state["buffering"] = None, [], False
    try:
        payload = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        # 不是标准 JSON（例如 SSE 伪装成 json、或者流式分片）：原样发出，不猜
        await send(start)
        await send({"type": "http.response.body", "body": raw, "more_body": False})
        return
    body = json.dumps(redact(payload), ensure_ascii=False, default=str).encode("utf-8")
    headers = [(k, v) for k, v in start["headers"] if k.lower() != b"content-length"]
    headers.append((b"content-length", str(len(body)).encode("latin-1")))
    await send({**start, "headers": headers})
    await send({"type": "http.response.body", "body": body, "more_body": False})


def install_redaction(app: FastAPI) -> None:
    """把响应脱敏装到应用上。"""
    app.add_middleware(RedactionMiddleware)
