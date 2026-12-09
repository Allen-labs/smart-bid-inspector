"""本地假模型网关：不连外网也能把探测脚本和 harness 跑一遍。

启动：python tests/mock_gateway.py      （默认 http://127.0.0.1:9099/v1）
行为：按请求特征返回固定内容。它只用来验证我方代码的调用链，
不代表任何真实模型的能力，结果不进评测。
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

import uvicorn
from fastapi import FastAPI, Request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

app = FastAPI(title="mock gateway")


def _text(messages: list[dict]) -> str:
    parts: list[str] = []
    for message in messages:
        content = message.get("content")
        if isinstance(content, list):
            parts += [item.get("text", "") for item in content if item.get("type") == "text"]
        elif isinstance(content, str):
            parts.append(content)
    return "\n".join(parts)


def _has_image(messages: list[dict]) -> bool:
    return any(
        isinstance(m.get("content"), list) and any(item.get("type") == "image_url" for item in m["content"])
        for m in messages
    )


@app.get("/v1/models")
async def models() -> dict:
    return {"object": "list", "data": [{"id": "mock", "object": "model"}]}


@app.post("/v1/chat/completions")
async def chat(request: Request) -> dict:
    body = await request.json()
    messages = body.get("messages", [])
    text = _text(messages)
    message: dict = {"role": "assistant", "content": None}
    finish = "stop"
    if body.get("tools"):
        message["tool_calls"] = [
            {"id": "call_1", "type": "function", "function": {"name": "get_weather", "arguments": '{"city": "上海"}'}}
        ]
        finish = "tool_calls"
    elif (body.get("response_format") or {}).get("type"):
        message["content"] = '{"ok": true, "items": ["a"]}'
    elif _has_image(messages):
        message["content"] = "红色"
    else:
        found = re.search(r"校验码是 ([A-Z0-9]+)", text)
        message["content"] = found.group(1) if found else "探测成功"

    await asyncio.sleep(0.05)  # 模拟一点网络延迟，让耗时统计有意义
    return {
        "id": "chatcmpl-mock",
        "object": "chat.completion",
        "model": body.get("model", "mock"),
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {
            "prompt_tokens": len(text) // 2,
            "completion_tokens": len(message["content"] or "") // 2 + 8,
            "total_tokens": len(text) // 2 + 8,
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9099)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
