"""模型网关能力探测。开发第一天要跑的第一件事。

探测八项：可达性、思考模式、结构化输出、工具调用、图片输入、上下文长度、延迟、并发与速度。
结论决定 harness 怎么配：怎么关思考、用 JSON Schema 还是提示词加校验、要不要开工具循环、
证照走不走视觉模型、上下文预算多大、并发上限多少。

用法（先在 .env 里配好模型网关）：
    python backend/scripts/probe_model.py                 # 探测 config/llm.yaml 里第一个启用的提供方和模型
    python backend/scripts/probe_model.py --all           # 逐个提供方、逐个模型探测
    python backend/scripts/probe_model.py --base-url http://127.0.0.1:9099/v1 --model mock   # 指定地址
输出：屏幕上一张表，并写入 config/llm.probe.json（不含密钥）。
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import statistics
import struct
import sys
import time
import zlib
from datetime import datetime
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.core.config import CONFIG_DIR, resolve_env  # noqa: E402
from app.llm import client  # noqa: E402

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}, "items": {"type": "array", "items": {"type": "string"}}},
    "required": ["ok", "items"],
    "additionalProperties": False,
}
TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "description": "查询某个城市的天气",
            "parameters": {"type": "object", "properties": {"city": {"type": "string"}}, "required": ["city"]},
        },
    }
]
MARKER = "HX7Q2K"
QUESTION = [{"role": "user", "content": "请只回复四个字：探测成功"}]
AVAILABLE: list[str] = []  # 网关上可用的模型


def tiny_png() -> str:
    """一张 8×8 的红色图片，用来测图片输入。"""
    size = 8
    raw = b"".join(b"\x00" + bytes((220, 38, 38)) * size for _ in range(size))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(png).decode()


def _row(name: str, ok: bool, detail: str, latency_ms: int | None = None) -> dict:
    row = {"item": name, "ok": ok, "detail": re.sub(r"\s+", " ", detail)[:120]}
    if latency_ms is not None:
        row["latency_ms"] = latency_ms
    return row


def _json(content: str | None):
    if not content:
        return None
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", content.strip())
    try:
        return json.loads(text)
    except ValueError:
        found = re.search(r"\{.*\}", text, flags=re.S)
        return json.loads(found.group(0)) if found else None


def _reasoning_tokens(result: client.ChatResult) -> int:
    return ((result.usage or {}).get("completion_tokens_details") or {}).get("reasoning_tokens") or 0


def _shown(result: client.ChatResult) -> str:
    return (result.content or result.error or "（空）").strip()[:40]


def _usable(result: client.ChatResult) -> bool:
    """拿到了正文，或被截断但已有工具调用，才算可用。"""
    if not result.ok:
        return False
    return not result.truncated


async def probe(base_url: str, api_key: str | None, model: str, burst: int) -> tuple[list[dict], dict]:
    rows: list[dict] = []
    common = {"base_url": base_url, "api_key": api_key, "model": model}

    listed = await client.list_models(base_url, api_key)
    model_ids = [item.get("id") for item in (listed.raw or {}).get("data", [])]
    AVAILABLE.extend(item for item in model_ids if item not in AVAILABLE)
    rows.append(
        _row("可达性（GET /models）", listed.ok, f"{len(model_ids)} 个模型" if listed.ok else listed.error or "")
    )

    # 思考模式：默认带不带思考；reasoning_effort=none 能不能关掉
    think = await client.chat(QUESTION, **common)
    rows.append(
        _row(
            "基本对话（默认）",
            _usable(think),
            f"思考 {_reasoning_tokens(think)} token，正文：{_shown(think)}",
            think.latency_ms,
        )
    )
    plain = await client.chat(QUESTION, max_tokens=64, reasoning_effort="none", **common)
    thinking_off = _usable(plain) and _reasoning_tokens(plain) == 0
    rows.append(
        _row(
            "关掉思考（reasoning_effort=none）",
            thinking_off,
            f"思考 {_reasoning_tokens(plain)} token，正文：{_shown(plain)}",
            plain.latency_ms,
        )
    )

    r = await client.chat(
        [
            {"role": "system", "content": "你只输出 JSON 对象。"},
            {"role": "user", "content": '输出 {"ok": true, "items": ["a"]}'},
        ],
        response_format={"type": "json_object"},
        max_tokens=600,
        **common,
    )
    rows.append(_row("结构化输出（json_object）", isinstance(_json(r.content), dict), _shown(r), r.latency_ms))

    r = await client.chat(
        [{"role": "user", "content": "输出一个对象：ok 为布尔值，items 为字符串数组。"}],
        response_format={"type": "json_schema", "json_schema": {"name": "probe", "strict": True, "schema": SCHEMA}},
        max_tokens=600,
        **common,
    )
    parsed = _json(r.content)
    schema_ok = isinstance(parsed, dict) and set(parsed) == {"ok", "items"} and isinstance(parsed.get("items"), list)
    rows.append(_row("结构化输出（json_schema）", schema_ok, _shown(r), r.latency_ms))

    r = await client.chat([{"role": "user", "content": "查一下上海的天气"}], tools=TOOLS, max_tokens=400, **common)
    rows.append(
        _row(
            "工具调用",
            bool(r.tool_calls),
            json.dumps(r.tool_calls, ensure_ascii=False)[:60] if r.tool_calls else _shown(r),
            r.latency_ms,
        )
    )

    r = await client.chat(
        [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": "这张图是什么颜色？只回答颜色名。"},
                    {"type": "image_url", "image_url": {"url": tiny_png()}},
                ],
            }
        ],
        **common,
    )
    rows.append(_row("图片输入（应为红色）", "红" in (r.content or ""), _shown(r), r.latency_ms))

    context_ok = 0
    for chars in (8000, 32000):
        filler = "招投标文件风险审查能力探测用的填充文本，不含任何有效信息。" * (chars // 26 + 1)
        text = f"校验码是 {MARKER}。以下是填充内容：{filler}"
        r = await client.chat([{"role": "user", "content": f"{text}\n\n只回复最前面提到的校验码。"}], **common)
        ok = MARKER in (r.content or "")
        context_ok = chars if ok else context_ok
        rows.append(
            _row(
                f"上下文（约 {chars // 1000} 千字）",
                ok,
                f"{_shown(r)}，输入 {(r.usage or {}).get('prompt_tokens')} token",
                r.latency_ms,
            )
        )

    latencies = [
        r.latency_ms
        for r in await asyncio.gather(
            *[client.chat(QUESTION, max_tokens=64, reasoning_effort="none", **common) for _ in range(5)]
        )
    ]
    rows.append(
        _row("延迟（关思考，5 次）", True, f"中位 {statistics.median(latencies)} 毫秒，最慢 {max(latencies)} 毫秒")
    )
    none_p50 = statistics.median(latencies)

    latencies = [r.latency_ms for r in await asyncio.gather(*[client.chat(QUESTION, **common) for _ in range(5)])]
    rows.append(
        _row("延迟（带思考，5 次）", True, f"中位 {statistics.median(latencies)} 毫秒，最慢 {max(latencies)} 毫秒")
    )
    think_p50 = statistics.median(latencies)

    started = time.perf_counter()
    results = await asyncio.gather(
        *[client.chat(QUESTION, max_tokens=64, reasoning_effort="none", **common) for _ in range(burst)]
    )
    wall = int((time.perf_counter() - started) * 1000)
    ok_count = sum(_usable(r) for r in results)
    rows.append(_row(f"并发（同时 {burst} 个请求）", ok_count == burst, f"成功 {ok_count}/{burst}，总耗时 {wall} 毫秒"))

    r = await client.chat(
        [{"role": "user", "content": "请写一段 300 字左右的短文，介绍招标文件审查的意义。"}], max_tokens=1200, **common
    )
    out_tokens = (r.usage or {}).get("completion_tokens") or 0
    speed = round(out_tokens / (r.latency_ms / 1000), 1) if r.latency_ms and out_tokens else None
    rows.append(
        _row(
            "生成速度（含思考）",
            _usable(r),
            f"输出 {out_tokens} token，{r.latency_ms} 毫秒，约 {speed} token/秒",
            r.latency_ms,
        )
    )

    conclusion = {
        "thinking_off": "reasoning_effort=none" if thinking_off else "无法关闭",
        "structured_output": "json_schema" if schema_ok else "json_object 或提示词加校验",
        "tools": bool(rows[5]["ok"]),
        "vision": bool(rows[6]["ok"]),
        "context_chars": context_ok,
        "latency_p50_ms": {"thinking_off": none_p50, "thinking_on": think_p50},
        "burst_ok": f"{ok_count}/{burst}",
        "tokens_per_second": speed,
    }
    return rows, conclusion


async def run(base_url: str, api_key: str | None, model: str, burst: int, label: str, keep: list) -> None:
    print(f"\n=== {label}：{model}")
    rows, conclusion = await probe(base_url, api_key, model, burst)
    width = max(len(r["item"]) for r in rows) + 2
    for row in rows:
        mark = "通过" if row["ok"] else "未通过"
        print(f"  {row['item']:<{width}} {mark:<4} {row.get('latency_ms', '')!s:>6}  {row['detail']}")
    print("  结论：" + json.dumps(conclusion, ensure_ascii=False))
    keep.append({"label": label, "model": model, "results": rows, "conclusion": conclusion})


async def main() -> None:
    parser = argparse.ArgumentParser(description="模型网关能力探测")
    parser.add_argument("--all", action="store_true", help="逐个提供方、逐个模型探测")
    parser.add_argument("--base-url", help="指定网关地址（OpenAI 兼容）")
    parser.add_argument("--model", help="指定模型名")
    parser.add_argument("--api-key-env", default="LLM_API_KEY", help="密钥所在的环境变量名（不把密钥写在命令行里）")
    parser.add_argument("--burst", type=int, default=8, help="并发测试的请求数")
    args = parser.parse_args()

    targets: list[tuple[str, str | None, str, str]] = []
    if args.base_url:
        targets.append((args.base_url, resolve_env(args.api_key_env), args.model or "", "指定地址"))
    else:
        for provider in client.load_llm_config().get("providers", []):
            if not provider.get("enabled", True):
                continue
            for item in provider.get("models", []):
                targets.append(
                    (
                        provider["base_url"],
                        provider.get("api_key"),
                        item.get("remote_name") or item["id"],
                        provider["name"],
                    )
                )
                if not args.all:
                    break
            if not args.all:
                break
    if not targets:
        print("没有可探测的模型：请在 .env 里配置 LLM_BASE_URL、LLM_API_KEY，或在 config/llm.yaml 里添加提供方。")
        sys.exit(2)

    keep: list[dict] = []
    for base_url, api_key, model, label in targets:
        await run(base_url, api_key, model, args.burst, label, keep)

    if AVAILABLE:
        print("\n网关上的模型：" + "、".join(AVAILABLE))
    out = CONFIG_DIR / "llm.probe.json"
    out.write_text(
        json.dumps(
            {
                "generated_at": datetime.now().isoformat(timespec="seconds"),
                "available_models": AVAILABLE,
                "probes": keep,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    print(f"\n已写入 {out}（不含密钥）")


if __name__ == "__main__":
    asyncio.run(main())
