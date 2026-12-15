"""OpenAI 兼容模型客户端（httpx 直连，不依赖 SDK）。

密钥只从环境变量来；错误信息里只放状态码与响应片段，不会有密钥。

config/llm.yaml 里的超时、重试、按任务路由、暂停调用、限流、预算、缓存都在这里生效：
- 路由：每个任务按 routing 里的顺序挑模型，前一个不可用（未配置、暂停调用）就换下一个；
- 重试：可重试的失败（连不上、5xx、限流）按退避再试，输出不合规不重试；
- 暂停调用：连续失败到次数后自动暂停，冷却时间内不再发请求，冷却结束后自动恢复；
- 限流：每分钟请求数上限，超出的请求排队等待；
- 预算：单次运行的调用次数与 token 上限，超出后不再调用，如实退回规则结论；
- 缓存：相同输入的结果复用，命中会在事件里写明；演示默认关闭（见设计文档 04 第 6 章）。

一次运行一个上下文（run_context）：预算、缓存、事件记录、只读工具都挂在上下文里，
没有上下文时（探测、脚本）各项按默认配置执行，不会报错。
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from collections import deque
from collections.abc import Awaitable, Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import httpx
import yaml

from app.core.config import CONFIG_DIR, get_settings, resolve_env
from app.llm.settings import resolve_env_from_secrets

_ENV = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")

CONFIG_PATH = CONFIG_DIR / "llm.yaml"

# 配置缺项时的默认值：宁可保守（不重试太多、不缓存），也不要让一次审查卡死在模型上
DEFAULT_TIMEOUT_S = 60.0
DEFAULT_MAX_RETRIES = 2
DEFAULT_RETRY_BACKOFF_S = 0.5
DEFAULT_RATE_LIMIT_RPM = 120
DEFAULT_CIRCUIT_FAILURES = 3
DEFAULT_CIRCUIT_COOLDOWN_S = 60.0
DEFAULT_BUDGET_CALLS = 150
DEFAULT_BUDGET_PROMPT_TOKENS = 600_000
DEFAULT_BUDGET_COMPLETION_TOKENS = 60_000
DEFAULT_CACHE_TTL_S = 86_400
DEFAULT_CACHE_MAX_ENTRIES = 500
DEFAULT_TOOL_ROUNDS = 2
PROMPT_VERSION = "2026-12-08"  # 提示词改版后缓存自然失效

# 响应里可能带密钥的字段名：记进事件报文前一律去掉
_SECRET_KEYS = {"api_key", "authorization", "secret", "token", "password", "api-key"}
_MASK_PATTERNS = (
    re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)"),
    re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)"),
    re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}"),
    re.compile(r"sk-[A-Za-z0-9_\-]{8,}"),
)


def _mask(text: str) -> str:
    """脱敏：优先用平台组的实现，对方还没交付时用本地正则兜底。"""
    try:
        from app.security.redaction import mask_text  # type: ignore[import-not-found]
    except Exception:  # noqa: BLE001 - 平台组未交付时走本地兜底
        pass
    else:
        try:
            return str(mask_text(text))
        except Exception:  # noqa: BLE001 - 脱敏失败不能影响调用
            pass
    for pattern in _MASK_PATTERNS:
        text = pattern.sub(lambda m: m.group(0)[:3] + "*" * max(4, len(m.group(0)) - 3), text)
    return text


def sanitize(value: Any, limit: int = 800) -> Any:
    """把报文变成可以落库的样子：去掉密钥字段、敏感原文打码、超长截断。"""
    if isinstance(value, dict):
        return {
            str(key): sanitize(item, limit)
            for key, item in value.items()
            if str(key).lower() not in _SECRET_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [sanitize(item, limit) for item in value][:20]
    if isinstance(value, str):
        text = _mask(value)
        return text if len(text) <= limit else text[:limit] + "…"
    return value


@dataclass
class ChatResult:
    ok: bool
    status: int | None = None
    content: str | None = None
    tool_calls: list[dict] = field(default_factory=list)
    usage: dict = field(default_factory=dict)
    latency_ms: int = 0
    error: str | None = None  # 不含密钥
    raw: dict | None = None  # 原始响应，供审查过程使用
    finish_reason: str | None = None  # stop | length | tool_calls
    reasoning: str | None = None  # 模型的思考过程（网关上的模型默认带，可选保存到审查过程）
    cache_hit: bool = False  # 这次结果来自缓存；界面与事件里必须能看到
    attempts: int = 1  # 实际发了几次请求（含重试）
    model: str | None = None  # 实际使用的模型
    paused: bool = False  # 因为连续失败被暂停调用而没有发出请求

    @property
    def truncated(self) -> bool:
        """输出被 token 上限截断；此时的正文不可用。"""
        return self.finish_reason == "length" and not (self.content or "").strip() and not self.tool_calls

    @property
    def reasoning_model(self) -> bool:
        """这次响应带思考过程：说明该模型会先想再答，max_tokens 要给思考留出空间。"""
        return bool((self.reasoning or "").strip())

    @property
    def prompt_tokens(self) -> int:
        return int(self.usage.get("prompt_tokens") or 0)

    @property
    def completion_tokens(self) -> int:
        return int(self.usage.get("completion_tokens") or 0)


@dataclass(frozen=True)
class LLMSettings:
    """config/llm.yaml 的可用部分。缺项一律用默认值，不因为少写一项就让审查跑不起来。"""

    timeout_s: float = DEFAULT_TIMEOUT_S
    max_retries: int = DEFAULT_MAX_RETRIES
    retry_backoff_s: float = DEFAULT_RETRY_BACKOFF_S
    rate_limit_rpm: int = DEFAULT_RATE_LIMIT_RPM
    circuit_failures: int = DEFAULT_CIRCUIT_FAILURES
    circuit_cooldown_s: float = DEFAULT_CIRCUIT_COOLDOWN_S
    budget_calls: int = DEFAULT_BUDGET_CALLS
    budget_prompt_tokens: int = DEFAULT_BUDGET_PROMPT_TOKENS
    budget_completion_tokens: int = DEFAULT_BUDGET_COMPLETION_TOKENS
    cache_enabled: bool = False
    cache_ttl_s: int = DEFAULT_CACHE_TTL_S
    cache_max_entries: int = DEFAULT_CACHE_MAX_ENTRIES
    tools_enabled: bool = True
    tools_max_rounds: int = DEFAULT_TOOL_ROUNDS
    routing: dict = field(default_factory=dict)
    limits: dict = field(default_factory=dict)  # 审查侧的候选上限、并发等
    raw: dict = field(default_factory=dict)


def load_llm_config(path: str | Path | None = None) -> dict:
    """读 config/llm.yaml，把 ${环境变量名} 替换成环境变量的值。"""
    file = Path(path) if path else CONFIG_PATH
    if not file.exists():
        return {"providers": [], "routing": {}}
    # 环境变量优先，其次本机密钥文件（界面录入的密钥存在那里，不进 YAML）
    text = _ENV.sub(lambda m: resolve_env(m.group(1)) or resolve_env_from_secrets(m.group(1)), file.read_text(encoding="utf-8"))
    return yaml.safe_load(text) or {}


# ---------- 配置组（profile） ----------
#
# 配置有两种写法，运行时统一成“当前生效的一组”：
#   新版：active: <组名> + profiles: { <组名>: { providers, routing, calls, ... } }
#   旧版：顶层直接写 providers / routing / calls（没有 profiles 时，整份配置当成一组）
# 这样老部署的配置文件不用改也能跑。

_PROFILE_ENV = "INSPECTOR_LLM_PROFILE"


def active_profile_name(data: dict | None = None) -> str:
    """当前生效的组名：环境变量优先，其次 active，最后 default。"""
    source = data if data is not None else load_llm_config()
    wanted = (os.environ.get(_PROFILE_ENV) or "").strip()
    if wanted:
        return wanted
    name = str(source.get("active") or "").strip()
    if name:
        return name
    return "default" if source.get("profiles") else ""


def profile_of(data: dict | None = None, name: str | None = None) -> dict:
    """取一组的配置（已把 ${} 换成实际值）。

    旧版扁平配置没有 profiles，整份就是一组，用空名字表示。
    """
    source = data if data is not None else load_llm_config()
    profiles = source.get("profiles")
    if not isinstance(profiles, dict) or not profiles:
        # 旧版：顶层就是一组
        return {
            "providers": source.get("providers") or [],
            "routing": source.get("routing") or {},
            "calls": source.get("calls") or {},
            "rate_limit": source.get("rate_limit") or {},
            "circuit_breaker": source.get("circuit_breaker") or {},
            "cache": source.get("cache") or {},
            "budget": source.get("budget") or {},
            "tools": source.get("tools") or {},
            "limits": source.get("limits") or {},
            "fallback": source.get("fallback") or {},
        }
    wanted = name if name is not None else active_profile_name(source)
    chosen = profiles.get(wanted) if wanted else None
    if not isinstance(chosen, dict):
        # 指定的组不存在时退回第一组，不让调用直接失败
        first_key = next(iter(profiles), "")
        chosen = profiles.get(first_key) or {}
    merged = dict(source)  # 组里没写的键（如 fallback）继承顶层
    merged.update(chosen)
    return merged


def list_profiles(data: dict | None = None) -> list[dict]:
    """所有配置组：名字、显示名、说明、是否生效、提供方与模型数量。给界面用。"""
    source = data if data is not None else load_llm_config()
    profiles = source.get("profiles")
    active = active_profile_name(source)
    if not isinstance(profiles, dict) or not profiles:
        group = profile_of(source)
        providers = [p for p in group.get("providers") or [] if isinstance(p, dict)]
        return [
            {
                "name": "",
                "label": "当前配置",
                "description": "旧版单组配置",
                "active": True,
                "provider_count": len(providers),
                "model_count": sum(len(p.get("models") or []) for p in providers),
            }
        ]
    out: list[dict] = []
    for name, group in profiles.items():
        if not isinstance(group, dict):
            continue
        providers = [p for p in group.get("providers") or [] if isinstance(p, dict)]
        out.append(
            {
                "name": str(name),
                "label": str(group.get("label") or name),
                "description": str(group.get("description") or ""),
                "active": str(name) == active,
                "provider_count": len(providers),
                "model_count": sum(len(p.get("models") or []) for p in providers if isinstance(p, dict)),
            }
        )
    return out


def set_active_profile(name: str) -> None:
    """切换当前生效的组：写回配置文件的 active 字段。"""
    raw = CONFIG_PATH.read_text(encoding="utf-8") if CONFIG_PATH.exists() else ""
    if not raw:
        return
    # 用 textwrap 级别的替换，保住注释与顺序：只改 active: 那一行
    updated = re.sub(r"(?m)^active:[ 	]*.*$", f"active: {name}", raw, count=1)
    if updated == raw and not re.search(r"(?m)^active:", raw):
        updated = "active: " + name + "\n" + raw
    CONFIG_PATH.write_text(updated, encoding="utf-8")


def _number(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def llm_settings(path: str | Path | None = None) -> LLMSettings:
    """把配置文件整理成运行时设置。提供方里的超时与重试作为整体默认值，任务级配置优先。"""
    # 旧版扁平配置与新版 profile 都归一成“当前生效的一组”
    source = load_llm_config(path)
    data = profile_of(source)
    providers = [p for p in data.get("providers", []) if isinstance(p, dict)]
    first = next((p for p in providers if p.get("enabled", True)), {})
    breaker = data.get("circuit_breaker") or {}
    budget = data.get("budget") or {}
    cache = data.get("cache") or {}
    tools = data.get("tools") or {}
    calls = data.get("calls") or {}
    return LLMSettings(
        timeout_s=_number(calls.get("timeout_s", first.get("timeout_s")), DEFAULT_TIMEOUT_S),
        max_retries=int(_number(calls.get("max_retries", first.get("max_retries")), DEFAULT_MAX_RETRIES)),
        retry_backoff_s=_number(calls.get("retry_backoff_s", first.get("retry_backoff_s")), DEFAULT_RETRY_BACKOFF_S),
        rate_limit_rpm=int(_number(data.get("rate_limit", {}).get("rpm", first.get("rate_limit_rpm")), DEFAULT_RATE_LIMIT_RPM)),
        circuit_failures=int(_number(breaker.get("failures"), DEFAULT_CIRCUIT_FAILURES)),
        circuit_cooldown_s=_number(breaker.get("cooldown_seconds"), DEFAULT_CIRCUIT_COOLDOWN_S),
        budget_calls=int(_number(budget.get("max_calls_per_run"), DEFAULT_BUDGET_CALLS)),
        budget_prompt_tokens=int(_number(budget.get("max_prompt_tokens"), DEFAULT_BUDGET_PROMPT_TOKENS)),
        budget_completion_tokens=int(_number(budget.get("max_completion_tokens"), DEFAULT_BUDGET_COMPLETION_TOKENS)),
        cache_enabled=bool(cache.get("enabled", False)),
        cache_ttl_s=int(_number(cache.get("ttl_seconds"), DEFAULT_CACHE_TTL_S)),
        cache_max_entries=int(_number(cache.get("max_entries"), DEFAULT_CACHE_MAX_ENTRIES)),
        tools_enabled=bool(tools.get("enabled", True)),
        tools_max_rounds=int(_number(tools.get("max_rounds"), DEFAULT_TOOL_ROUNDS)),
        routing=data.get("routing") or {},
        limits=data.get("limits") or {},
        raw=data,
    )


def limit(name: str, default: int, path: str | Path | None = None) -> int:
    """审查侧的上限（候选数、并发、留痕条数）从配置读，配置没写就用默认值。"""
    return int(_number(llm_settings(path).limits.get(name), default))


# ---------- 提供方与就绪判定 ----------


def _provider_models(provider: dict) -> list[dict]:
    return [m for m in (provider.get("models") or []) if isinstance(m, dict)]


def _model_name(model: dict) -> str | None:
    return (model.get("remote_name") or model.get("id") or "").strip() or None


def provider_ready(provider: dict | None) -> bool:
    """地址、密钥、模型名三样齐全才算已配置；缺一样都调不通，不能算就绪。"""
    if not provider or not provider.get("enabled", True):
        return False
    if not (provider.get("base_url") or "").strip() or not (provider.get("api_key") or "").strip():
        return False
    return any(_model_name(model) for model in _provider_models(provider))


def ready_providers(path: str | Path | None = None) -> list[dict]:
    """当前生效组里就绪的提供方，按 priority 升序。"""
    group = profile_of(load_llm_config(path))
    providers = [p for p in group.get("providers", []) if isinstance(p, dict) and provider_ready(p)]
    return sorted(providers, key=lambda p: _number(p.get("priority"), 99))


def _env_provider() -> dict | None:
    settings = get_settings()
    if settings.llm_base_url and settings.llm_api_key and settings.llm_model:
        return {
            "name": "env",
            "base_url": settings.llm_base_url,
            "api_key": settings.llm_api_key,
            "models": [{"id": settings.llm_model, "remote_name": settings.llm_model}],
        }
    return None


def first_provider() -> dict | None:
    """第一个就绪的提供方；配置文件里没有就退回环境变量（三样齐全才用）。"""
    ready = ready_providers()
    return ready[0] if ready else _env_provider()


def is_configured() -> bool:
    """只判断是否配置了模型，不发起调用。地址、密钥、模型名齐全才算已配置。"""
    return first_provider() is not None


def _resolve_model(provider: dict, model_id: str | None) -> str | None:
    """把路由里的模型 id 换成网关上的真实模型名；没写路由就用提供方的第一个模型。"""
    models = _provider_models(provider)
    if model_id:
        for model in models:
            if model.get("id") == model_id:
                return _model_name(model)
    return _model_name(models[0]) if models else None


def resolve_chain(task: str, provider: dict | None = None) -> list[tuple[dict, str]]:
    """按任务路由出“提供方 + 模型名”的候选链，前面的不可用就试后面的。"""
    settings = llm_settings()
    wanted = settings.routing.get(task) or []
    pool = [provider] if provider else [*ready_providers(), *([p] if (p := _env_provider()) else [])]
    chain: list[tuple[dict, str]] = []
    for candidate in pool:
        if candidate is None or not provider_ready(candidate):
            continue
        if wanted:
            for model_id in wanted:
                name = _resolve_model(candidate, model_id)
                if name and (candidate, name) not in chain:
                    chain.append((candidate, name))
        else:
            name = _resolve_model(candidate, None)
            if name:
                chain.append((candidate, name))
    return chain


# ---------- 暂停调用、限流、预算、缓存 ----------


class CircuitBreaker:
    """连续失败到次数后暂停调用，冷却时间内不再发请求。冷却结束自动恢复。"""

    def __init__(self, failures: int, cooldown_s: float, clock: Callable[[], float] = time.monotonic) -> None:
        self._failures_needed = max(1, failures)
        self._cooldown_s = max(0.0, cooldown_s)
        self._clock = clock
        self._failures = 0
        self._opened_at: float | None = None

    def allow(self) -> bool:
        if self._opened_at is None:
            return True
        if self._clock() - self._opened_at >= self._cooldown_s:
            self._opened_at = None  # 冷却结束：放一次请求试探，成功就彻底恢复
            self._failures = 0
            return True
        return False

    def record(self, ok: bool) -> None:
        if ok:
            self._failures = 0
            self._opened_at = None
            return
        self._failures += 1
        if self._failures >= self._failures_needed:
            self._opened_at = self._clock()

    def state(self) -> dict:
        remaining = 0.0
        if self._opened_at is not None:
            remaining = max(0.0, self._cooldown_s - (self._clock() - self._opened_at))
        return {
            "open": self._opened_at is not None,
            "failures": self._failures,
            "cooldown_remaining_s": round(remaining, 1),
        }


class RateLimiter:
    """每分钟请求数上限：滑动窗口，超出的请求排队等待。"""

    def __init__(self, rpm: int, clock: Callable[[], float] = time.monotonic) -> None:
        self._rpm = max(1, rpm)
        self._clock = clock
        self._stamps: deque[float] = deque()

    async def acquire(self, sleep: Callable[[float], Awaitable[None]] = asyncio.sleep) -> None:
        now = self._clock()
        while self._stamps and now - self._stamps[0] >= 60.0:
            self._stamps.popleft()
        if len(self._stamps) >= self._rpm:
            wait = 60.0 - (now - self._stamps[0])
            if wait > 0:
                await sleep(wait)
            self._stamps.popleft()
        self._stamps.append(self._clock())


@dataclass
class Budget:
    """单次运行的调用预算。超出后不再调用模型，如实退回规则结论。"""

    max_calls: int = DEFAULT_BUDGET_CALLS
    max_prompt_tokens: int = DEFAULT_BUDGET_PROMPT_TOKENS
    max_completion_tokens: int = DEFAULT_BUDGET_COMPLETION_TOKENS
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0

    def allows(self) -> bool:
        return (
            self.calls < self.max_calls
            and self.prompt_tokens < self.max_prompt_tokens
            and self.completion_tokens < self.max_completion_tokens
        )

    def record(self, result: ChatResult) -> None:
        self.calls += 1
        self.prompt_tokens += result.prompt_tokens
        self.completion_tokens += result.completion_tokens

    def state(self) -> dict:
        return {
            "calls": self.calls,
            "max_calls": self.max_calls,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "exhausted": not self.allows(),
        }


class ResultCache:
    """相同输入的研判结果复用。键 = 任务 + 模型 + 报文 + 提示词版本。"""

    def __init__(
        self,
        enabled: bool = False,
        ttl_s: int = DEFAULT_CACHE_TTL_S,
        max_entries: int = DEFAULT_CACHE_MAX_ENTRIES,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.enabled = enabled
        self._ttl_s = max(0, ttl_s)
        self._max_entries = max(1, max_entries)
        self._clock = clock
        self._items: dict[str, tuple[float, ChatResult]] = {}
        self.hits = 0

    @staticmethod
    def key(task: str, model: str | None, messages: list[dict], extra: dict | None = None) -> str:
        blob = json.dumps(
            {"task": task, "model": model, "messages": messages, "extra": extra or {}, "v": PROMPT_VERSION},
            ensure_ascii=False,
            sort_keys=True,
            default=str,
        )
        return hashlib.sha256(blob.encode("utf-8")).hexdigest()

    def get(self, key: str) -> ChatResult | None:
        item = self._items.get(key)
        if item is None:
            return None
        stamp, result = item
        if self._clock() - stamp > self._ttl_s:
            self._items.pop(key, None)
            return None
        self.hits += 1
        return replace(result, cache_hit=True)

    def put(self, key: str, result: ChatResult) -> None:
        if not self.enabled or not result.ok:
            return
        if len(self._items) >= self._max_entries:
            oldest = min(self._items, key=lambda k: self._items[k][0])
            self._items.pop(oldest, None)
        self._items[key] = (self._clock(), result)


# ---------- 一次运行的上下文 ----------


@dataclass
class RunContext:
    budget: Budget
    cache: ResultCache
    events: Callable[[dict], Awaitable[None]] | None = None
    tools: Any | None = None  # 只读工具执行器（见 app/inspection/tools.py）
    max_tool_rounds: int = DEFAULT_TOOL_ROUNDS
    circuit: dict[str, CircuitBreaker] = field(default_factory=dict)


_CTX: ContextVar[RunContext | None] = ContextVar("inspector_llm_run", default=None)
_CIRCUITS: dict[str, CircuitBreaker] = {}
_LAST_ERROR: str | None = None
_LIMITERS: dict[int, RateLimiter] = {}


def current_context() -> RunContext | None:
    return _CTX.get()


# 同一进程内、同一套配置（开关 / TTL / 容量）共用一份结果缓存：
# 以前每次运行都新建空缓存，跨运行永远命中不了；现在相同输入的研判在 TTL 内可直接复用。
_SHARED_CACHES: dict[tuple[bool, int, int], ResultCache] = {}


def _shared_cache(cfg: "LLMSettings") -> ResultCache:
    key = (cfg.cache_enabled, cfg.cache_ttl_s, cfg.cache_max_entries)
    cache = _SHARED_CACHES.get(key)
    if cache is None:
        cache = ResultCache(cfg.cache_enabled, cfg.cache_ttl_s, cfg.cache_max_entries)
        _SHARED_CACHES[key] = cache
    return cache


@contextmanager
def run_context(
    *,
    events: Callable[[dict], Awaitable[None]] | None = None,
    tools: Any | None = None,
    budget: Budget | None = None,
    cache: ResultCache | None = None,
    max_tool_rounds: int | None = None,
    settings: LLMSettings | None = None,
):
    """进入一次运行的上下文：预算、缓存、事件记录与只读工具在上下文里生效。"""
    cfg = settings or llm_settings()
    ctx = RunContext(
        budget=budget or Budget(cfg.budget_calls, cfg.budget_prompt_tokens, cfg.budget_completion_tokens),
        cache=cache or _shared_cache(cfg),
        events=events,
        tools=tools,
        max_tool_rounds=cfg.tools_max_rounds if max_tool_rounds is None else max_tool_rounds,
    )
    token = _CTX.set(ctx)
    try:
        yield ctx
    finally:
        _CTX.reset(token)


def circuit_for(provider: dict, settings: LLMSettings | None = None) -> CircuitBreaker:
    """按提供方记暂停调用状态。进程内共享：一次运行里连续失败后，后面的线索不再重复撞墙。"""
    cfg = settings or llm_settings()
    key = str(provider.get("name") or provider.get("base_url") or "default")
    breaker = _CIRCUITS.get(key)
    if breaker is None:
        breaker = _CIRCUITS[key] = CircuitBreaker(cfg.circuit_failures, cfg.circuit_cooldown_s)
    return breaker


def limiter_for(settings: LLMSettings | None = None) -> RateLimiter:
    cfg = settings or llm_settings()
    limiter = _LIMITERS.get(cfg.rate_limit_rpm)
    if limiter is None:
        limiter = _LIMITERS[cfg.rate_limit_rpm] = RateLimiter(cfg.rate_limit_rpm)
    return limiter


def reset_state() -> None:
    """清掉进程内的暂停调用、限流与最近错误。测试与“重新探测”用。"""
    _CIRCUITS.clear()
    _LIMITERS.clear()
    global _LAST_ERROR
    _LAST_ERROR = None


def any_circuit_open() -> bool:
    return any(breaker.state()["open"] for breaker in _CIRCUITS.values())


def circuit_state() -> dict:
    return {name: breaker.state() for name, breaker in _CIRCUITS.items()}


def last_error() -> str | None:
    return _LAST_ERROR


def status() -> dict:
    """模型配置状态，给 GET /api/admin/llm 用。密钥永不返回。"""
    settings = llm_settings()
    providers = [p for p in load_llm_config().get("providers", []) if isinstance(p, dict)]
    ready = ready_providers()
    return {
        "configured": is_configured(),
        "model": _model_name(_provider_models(ready[0])[0]) if ready else None,
        "providers": [
            {
                "name": p.get("name"),
                "enabled": bool(p.get("enabled", True)),
                "ready": provider_ready(p),
                "models": [m.get("id") for m in _provider_models(p)],
            }
            for p in providers
        ],
        "routing": settings.routing,
        "circuit": circuit_state(),
        "circuit_paused": any_circuit_open(),
        "last_error": _LAST_ERROR,
        "cache": {"enabled": settings.cache_enabled, "ttl_seconds": settings.cache_ttl_s},
        "budget": {
            "max_calls_per_run": settings.budget_calls,
            "max_prompt_tokens": settings.budget_prompt_tokens,
            "max_completion_tokens": settings.budget_completion_tokens,
        },
        "tools": {"enabled": settings.tools_enabled, "max_rounds": settings.tools_max_rounds},
    }


async def _emit(kind: str, title: str, summary: str = "", **fields: Any) -> None:
    """把一次调用写进 run_events；没有上下文（探测、脚本）时什么都不做。"""
    ctx = current_context()
    if ctx is None or ctx.events is None:
        return
    payload = {"kind": kind, "title": title, "summary": summary, **fields}
    try:
        await ctx.events(payload)
    except Exception:  # noqa: BLE001 - 留痕失败不能影响审查本身
        pass


def _retryable(result: ChatResult) -> bool:
    """连不上、限流、服务端错误可以再试；参数错、输出不合规重试也没用。"""
    if result.ok:
        return False
    if result.status is None:
        return True
    return result.status in {408, 429, 500, 502, 503, 504}


async def list_models(base_url: str, api_key: str | None, timeout: float = 15.0) -> ChatResult:
    url = base_url.rstrip("/") + "/models"
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout, **_client_options()) as client:
            resp = await client.get(url, headers=_headers(api_key))
    except httpx.HTTPError as exc:
        return ChatResult(ok=False, error=type(exc).__name__, latency_ms=_ms(started))
    if resp.status_code != 200:
        return ChatResult(ok=False, status=resp.status_code, error=resp.text[:300], latency_ms=_ms(started))
    data = resp.json()
    return ChatResult(ok=True, status=200, raw=data, latency_ms=_ms(started))


async def chat(
    messages: list[dict],
    *,
    base_url: str,
    api_key: str | None,
    model: str,
    timeout: float = 60.0,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    response_format: dict | None = None,
    tools: list[dict] | None = None,
    reasoning_effort: str | None = None,
) -> ChatResult:
    """一次对话补全。失败不抛异常，统一用 ChatResult.ok 表达。

    reasoning_effort：网关上的模型默认带思考过程。抽取类任务传 "none" 关掉思考
    （实测思考 token 归零、延迟约 1.5 到 2 秒）；研判类任务可以保留思考，但要给够 max_tokens，
    否则思考会把额度用完、正文为空（ChatResult.truncated）。
    """
    payload: dict[str, Any] = {"model": model, "messages": messages, "temperature": temperature}
    if max_tokens:
        payload["max_tokens"] = max_tokens
    if response_format:
        payload["response_format"] = response_format
    if tools:
        payload["tools"] = tools
    if reasoning_effort:
        payload["reasoning_effort"] = reasoning_effort
    started = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=timeout, **_client_options()) as client:
            resp = await client.post(
                base_url.rstrip("/") + "/chat/completions",
                headers=_headers(api_key),
                json=payload,
            )
    except httpx.HTTPError as exc:
        return ChatResult(ok=False, error=type(exc).__name__, latency_ms=_ms(started))
    latency = _ms(started)
    if resp.status_code != 200:
        return ChatResult(ok=False, status=resp.status_code, error=resp.text[:300], latency_ms=latency)
    data = resp.json()
    message = ((data.get("choices") or [{}])[0].get("message")) or {}
    finish = (data.get("choices") or [{}])[0].get("finish_reason")
    return ChatResult(
        ok=True,
        status=200,
        content=message.get("content"),
        tool_calls=message.get("tool_calls") or [],
        usage=data.get("usage") or {},
        latency_ms=latency,
        raw=data,
        finish_reason=finish,
        reasoning=message.get("reasoning_content"),
        model=model,
    )


async def _call_with_retries(
    messages: list[dict], provider: dict, model: str, settings: LLMSettings, **kwargs: Any
) -> ChatResult:
    """按配置重试。每次尝试的耗时都记进事件，退避按配置来。"""
    timeout = kwargs.pop("timeout", None) or settings.timeout_s
    attempts = 0
    result = ChatResult(ok=False, error="没有发起调用")
    for attempt in range(settings.max_retries + 1):
        attempts += 1
        result = await chat(
            messages,
            base_url=provider["base_url"],
            api_key=provider.get("api_key"),
            model=model,
            timeout=timeout,
            **kwargs,
        )
        result.model = model
        if result.ok or not _retryable(result):
            break
        if attempt < settings.max_retries:
            await _emit(
                "fallback",
                "模型调用重试",
                f"第 {attempt + 1} 次失败：{result.error or result.status}",
                duration_ms=result.latency_ms,
                model=model,
                status="retry",
            )
            await asyncio.sleep(settings.retry_backoff_s * (attempt + 1))
    result.attempts = attempts
    return result


async def complete(
    task: str,
    messages: list[dict],
    *,
    provider: dict | None = None,
    model: str | None = None,
    timeout: float | None = None,
    temperature: float = 0.1,
    max_tokens: int | None = None,
    response_format: dict | None = None,
    tools: list[dict] | None = None,
    reasoning_effort: str | None = "none",
) -> ChatResult:
    """带路由、重试、暂停调用、限流、预算、缓存与只读工具的一次调用。

    失败不抛异常：统一用 ChatResult.ok 表达，调用方据此如实退回规则结论。
    """
    global _LAST_ERROR
    settings = llm_settings()
    ctx = current_context()
    chain = resolve_chain(task, provider)
    if model and chain:
        chain = [(p, model) for p, _ in chain[:1]] or chain
    if not chain:
        return ChatResult(ok=False, error="未配置模型网关")

    if ctx is not None and not ctx.budget.allows():
        await _emit("fallback", "超出本次调用的预算上限", "不再调用模型，相关线索只给规则结论", status="skipped")
        return ChatResult(ok=False, error="超出本次调用的预算上限")

    cache_key = ResultCache.key(task, chain[0][1], messages, {"format": response_format, "tokens": max_tokens})
    if ctx is not None and ctx.cache.enabled and not tools:
        cached = ctx.cache.get(cache_key)
        if cached is not None:
            await _emit(
                "llm_call",
                "模型研判（缓存命中）",
                "相同输入的结果直接复用",
                duration_ms=0,
                prompt_tokens=cached.prompt_tokens,
                completion_tokens=cached.completion_tokens,
                model=cached.model,
                payload={"cache_hit": True},
                status="ok",
            )
            return cached

    tools_enabled = bool(tools) and ctx is not None and ctx.tools is not None and settings.tools_enabled
    rounds_left = ctx.max_tool_rounds if ctx is not None else 0
    conversation = list(messages)
    result = ChatResult(ok=False, error="没有发起调用")
    started = time.perf_counter()
    for candidate, model_name in chain:
        breaker = circuit_for(candidate, settings)
        if not breaker.allow():
            result = ChatResult(ok=False, error="模型连续失败后暂停调用", paused=True, model=model_name)
            await _emit("fallback", "改用备用模型", "当前模型暂停调用中", model=model_name, status="skipped")
            continue
        await limiter_for(settings).acquire()
        result = await _call_with_retries(
            conversation,
            candidate,
            model_name,
            settings,
            timeout=timeout,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
            tools=tools if tools_enabled else None,
            reasoning_effort=reasoning_effort,
        )
        breaker.record(result.ok)
        if result.ok and result.truncated:
            # 思考把额度用光了、正文为空：当成这次调用失败，换下一个候选。
            # 否则空正文会一路被当成“模型没意见”，还会被写进结果缓存，之后相同输入全部命中空答案
            breaker.record(False)
            await _emit("fallback", "改用备用模型", "上一个模型输出被截断", model=result.model, status="skipped")
            result = ChatResult(
                ok=False,
                status=result.status,
                error="输出被截断（思考用完了额度）",
                latency_ms=result.latency_ms,
                model=result.model,
                reasoning=result.reasoning,
                finish_reason=result.finish_reason,
            )
            continue
        if result.ok:
            break

    # 只读工具：模型要工具时最多再走两轮，每轮都留痕
    while result.ok and result.tool_calls and tools_enabled and rounds_left > 0:
        rounds_left -= 1
        conversation = await ctx.tools.run(conversation, result.tool_calls, emit=_emit)  # type: ignore[union-attr]
        candidate, model_name = chain[0]
        await limiter_for(settings).acquire()
        result = await _call_with_retries(
            conversation,
            candidate,
            model_name,
            settings,
            timeout=timeout,
            temperature=temperature,
            max_tokens=max_tokens,
            response_format=response_format,
            tools=tools,
            reasoning_effort=reasoning_effort,
        )
        circuit_for(candidate, settings).record(result.ok)

    if not result.ok:
        _LAST_ERROR = result.error or (f"HTTP {result.status}" if result.status else None)
        await _emit(
            "fallback",
            "模型调用失败",
            f"{result.error or result.status}；相关线索只给规则结论",
            duration_ms=result.latency_ms,
            model=result.model,
            status="failed",
        )
        return result

    if ctx is not None:
        ctx.budget.record(result)
        # 只缓存有正文、又没被截断的结果：空答案一旦进缓存，之后相同输入永远拿到空
        usable = bool((result.content or "").strip()) or bool(result.tool_calls)
        if not tools and usable and not result.truncated:
            ctx.cache.put(cache_key, result)
    await _emit(
        "llm_call",
        "模型研判",
        f"模型 {result.model}，尝试 {result.attempts} 次",
        duration_ms=int((time.perf_counter() - started) * 1000) or result.latency_ms,
        prompt_tokens=result.prompt_tokens,
        completion_tokens=result.completion_tokens,
        model=result.model,
        payload={
            "request": {"messages": conversation, "model": result.model, "response_format": response_format},
            "response": {"content": result.content, "finish_reason": result.finish_reason, "usage": result.usage},
            "cache_hit": result.cache_hit,
        },
        status="ok",
    )
    return result


async def probe_once() -> ChatResult:
    """健康检查用的最小调用：一句话，关掉思考。被截断也算失败。"""
    provider = first_provider()
    if provider is None:
        return ChatResult(ok=False, error="未配置模型网关")
    model = _resolve_model(provider, None)
    if not model:
        return ChatResult(ok=False, error="未配置模型名")
    result = await chat(
        [{"role": "user", "content": "只回复：正常"}],
        base_url=provider["base_url"],
        api_key=provider.get("api_key"),
        model=model,
        timeout=min(20.0, llm_settings().timeout_s),
        max_tokens=64,
        reasoning_effort="none",
    )
    if result.ok and result.truncated:
        return ChatResult(ok=False, error="输出被截断（思考用完了额度）", latency_ms=result.latency_ms)
    return result


def _client_options() -> dict:
    """默认不读系统代理：内网模型网关与本机的假网关都必须直连。需要代理时用 INSPECTOR_HTTP_PROXY 显式指定。"""
    options: dict = {"trust_env": False}
    proxy = get_settings().http_proxy
    if proxy:
        options["proxy"] = proxy
    return options


def _headers(api_key: str | None) -> dict:
    return {"Authorization": f"Bearer {api_key}"} if api_key else {}


def _ms(started: float) -> int:
    return int((time.perf_counter() - started) * 1000)
