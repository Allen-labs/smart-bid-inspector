"""模型服务配置：按配置组（profile）读写 config/llm.yaml。

一组就是一套完整接入：多个提供方、每个提供方下多个模型、本组的路由与限流。
密钥不写进 YAML 明文：yaml 里只写 ${LLM_API_KEY} 这种环境变量名，
界面录入的密钥写到数据目录下的 `secrets/llm.yaml`（仅本机），由 resolve_env_from_secrets 读取。
配置文件因此可以进版本库，密钥不进。
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import yaml

from app.core.config import CONFIG_DIR, get_settings

LLM_CONFIG = CONFIG_DIR / "llm.yaml"

_PLACEHOLDER = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")


class ModelConfigError(ValueError):
    """配置不合法：界面上直接显示这句话。"""


# ---------- 密钥 ----------


def _secrets_path() -> Path:
    return Path(get_settings().data_dir) / "secrets" / "llm.yaml"


def _load_secrets() -> dict[str, str]:
    path = _secrets_path()
    if not path.is_file():
        return {}
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return {str(k): str(v) for k, v in data.items() if isinstance(v, (str, int, float))}


def _save_secrets(update: dict[str, str]) -> None:
    current = _load_secrets()
    current.update({k: v for k, v in update.items() if v})
    path = _secrets_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(current, allow_unicode=True, sort_keys=True), encoding="utf-8")
    try:  # 仅本机可读
        os.chmod(path, 0o600)
    except OSError:
        pass


def resolve_env_from_secrets(name: str) -> str:
    """环境变量优先；环境里没有就读工程根目录的 .env（本机形态填密钥的地方），最后才读本机密钥文件。

    分析侧判断“模型配置好了没有”也是按这个顺序找密钥的；这里与它保持一致，
    否则会出现分析能调通、设置页却显示“未配置”的情况。
    """
    from app.core.config import resolve_env

    value = os.environ.get(name)
    if value:
        return value
    return resolve_env(name) or _load_secrets().get(name, "")


def _resolve_placeholders(text: str) -> str:
    """把 ${VAR} 换成环境变量或本机密钥文件里的值；换不到就标明未配置。"""
    from app.core.config import resolve_env

    return _PLACEHOLDER.sub(
        lambda m: resolve_env(m.group(1)) or resolve_env_from_secrets(m.group(1)) or f"({m.group(1)} 未配置)",
        text,
    )


def _env_name(value: Any) -> str | None:
    text = str(value or "").strip()
    if text.startswith("${") and text.endswith("}"):
        return text[2:-1]
    return None


def mask(secret: str) -> str:
    """给界面看的“已配置”标记。

    不揭示密钥的任何真实字符：前后几位都不留。
    形如 sk-9b****c325 的掩码会露出发放方前缀与末四位，足以被人确认密钥来源或拿去试探，
    所以只回固定长度的星号，含义只有“这一项有值”。
    """
    return "********" if (secret or "").strip() else ""


# ---------- 读 ----------


def load_raw() -> dict[str, Any]:
    if not LLM_CONFIG.is_file():
        return {"active": "default", "profiles": {}}
    try:
        return yaml.safe_load(LLM_CONFIG.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {"active": "default", "profiles": {}}


def _profiles(raw: dict[str, Any]) -> dict[str, Any]:
    profiles = raw.get("profiles")
    if isinstance(profiles, dict) and profiles:
        return profiles
    # 旧版扁平配置：整份当成一个 default 组
    return {"default": {key: raw.get(key) for key in ("providers", "routing", "calls", "rate_limit", "tools", "limits")}}


def active_name(raw: dict[str, Any] | None = None) -> str:
    source = raw if raw is not None else load_raw()
    wanted = (os.environ.get("INSPECTOR_LLM_PROFILE") or "").strip()
    if wanted:
        return wanted
    return str(source.get("active") or "").strip() or "default"


def describe(name: str | None = None) -> dict[str, Any]:
    """给界面的一组配置：组信息、提供方、模型、路由与限流。密钥只说配没配与末四位。"""
    raw = load_raw()
    profiles = _profiles(raw)
    active = active_name(raw)
    wanted = name or active
    group = profiles.get(wanted)
    if not isinstance(group, dict):
        raise ModelConfigError(f"没有名为 {wanted} 的配置组")

    providers: list[dict[str, Any]] = []
    for entry in group.get("providers") or []:
        if not isinstance(entry, dict):
            continue
        env = _env_name(entry.get("api_key"))
        resolved = resolve_env_from_secrets(env) if env else ""
        providers.append(
            {
                "name": str(entry.get("name") or ""),
                "type": str(entry.get("type") or "openai_compatible"),
                # 地址里可能写 ${LLM_BASE_URL}：解析成实际值给界面
                "base_url": _resolve_placeholders(str(entry.get("base_url") or "")),
                "enabled": bool(entry.get("enabled", True)),
                "priority": entry.get("priority"),
                "timeout_s": entry.get("timeout_s"),
                "max_retries": entry.get("max_retries"),
                "rate_limit_rpm": entry.get("rate_limit_rpm"),
                "api_key_env": env,
                "api_key_configured": bool(resolved),
                "api_key_masked": mask(resolved) if resolved else "",
                "models": [
                    {
                        "id": str(model.get("id") or ""),
                        # 模型名也可能写 ${LLM_MODEL}：解析成实际值给界面
                        "remote_name": _resolve_placeholders(
                            str(model.get("remote_name") or model.get("id") or "")
                        ),
                        "context_tokens": model.get("context_tokens"),
                        "supports": model.get("supports") or {},
                    }
                    for model in (entry.get("models") or [])
                    if isinstance(model, dict)
                ],
            }
        )
    return {
        "name": wanted,
        "label": str(group.get("label") or wanted),
        "description": str(group.get("description") or ""),
        "active": wanted == active,
        "providers": providers,
        "routing": {str(k): [str(item) for item in (v or [])] for k, v in (group.get("routing") or {}).items()},
        "calls": group.get("calls") or {},
        "rate_limit_rpm": (group.get("rate_limit") or {}).get("rpm"),
        "tools": group.get("tools") or {},
        "config_path": str(LLM_CONFIG),
        "profiles": [
            {
                "name": str(key),
                "label": str((value or {}).get("label") or key),
                "description": str((value or {}).get("description") or ""),
                "active": str(key) == active,
            }
            for key, value in profiles.items()
            if isinstance(value, dict)
        ],
    }


# ---------- 写 ----------


def _write_raw(doc: dict[str, Any]) -> None:
    LLM_CONFIG.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")


def switch_active(name: str) -> dict[str, Any]:
    raw = load_raw()
    if name not in _profiles(raw):
        raise ModelConfigError(f"没有名为 {name} 的配置组")
    raw["active"] = name
    _write_raw(raw)
    return describe(name)


def create_profile(name: str, label: str, description: str = "") -> dict[str, Any]:
    key = re.sub(r"[^a-z0-9-]", "-", (name or "").strip().lower()).strip("-")[:32]
    if not key:
        raise ModelConfigError("配置组名只能用字母、数字和短横线")
    raw = load_raw()
    profiles = raw.setdefault("profiles", {})
    if key in profiles:
        raise ModelConfigError(f"配置组 {key} 已经存在")
    profiles[key] = {
        "label": (label or key).strip()[:60],
        "description": description.strip()[:200],
        "providers": [],
        "routing": {"clause_judge": [], "assistant": []},
    }
    _write_raw(raw)
    return describe(key)


def delete_profile(name: str) -> None:
    raw = load_raw()
    profiles = raw.get("profiles") or {}
    if name not in profiles:
        raise ModelConfigError(f"没有名为 {name} 的配置组")
    if len(profiles) <= 1:
        raise ModelConfigError("至少要保留一个配置组")
    profiles.pop(name)
    if raw.get("active") == name:
        raw["active"] = next(iter(profiles))
    _write_raw(raw)


def _profile_or_raise(raw: dict[str, Any], name: str | None) -> tuple[str, dict[str, Any]]:
    profiles = _profiles(raw)
    key = name or active_name(raw)
    group = profiles.get(key)
    if not isinstance(group, dict):
        raise ModelConfigError(f"没有名为 {key} 的配置组")
    return key, group


def update_provider(
    profile: str | None,
    provider_name: str,
    *,
    base_url: str | None = None,
    enabled: bool | None = None,
    model_remote_name: str | None = None,
    api_key: str | None = None,
    timeout_s: float | None = None,
    max_retries: int | None = None,
) -> dict[str, Any]:
    """改一个提供方。api_key 只写本机密钥文件，不回写 YAML。"""
    raw = load_raw()
    key, group = _profile_or_raise(raw, profile)
    entries = group.get("providers") or []
    entry = next((item for item in entries if isinstance(item, dict) and item.get("name") == provider_name), None)
    if entry is None:
        raise ModelConfigError(f"这一组里没有名为 {provider_name} 的提供方")

    if base_url is not None:
        cleaned = base_url.strip()
        if not cleaned.startswith(("http://", "https://")):
            raise ModelConfigError("接口地址要以 http:// 或 https:// 开头")
        # 界面显示的是解析后的地址；原样保存时不把 ${VAR} 的写法覆盖掉
        if cleaned != _resolve_placeholders(str(entry.get("base_url") or "")):
            entry["base_url"] = cleaned
    if enabled is not None:
        entry["enabled"] = bool(enabled)
    if timeout_s is not None:
        entry["timeout_s"] = max(1, min(float(timeout_s), 600))
    if max_retries is not None:
        entry["max_retries"] = max(0, min(int(max_retries), 10))
    if model_remote_name is not None:
        models = entry.get("models") or []
        if models and isinstance(models[0], dict):
            models[0]["remote_name"] = model_remote_name.strip()
    if api_key is not None and api_key.strip():
        env = _env_name(entry.get("api_key")) or f"LLM_API_KEY_{provider_name.upper().replace('-', '_')}"
        if not entry.get("api_key"):
            entry["api_key"] = "${" + env + "}"
        _save_secrets({env: api_key.strip()})
    _write_raw(raw)
    return describe(key)


def add_provider(
    profile: str | None,
    *,
    name: str,
    base_url: str,
    model_remote_name: str,
    api_key: str | None = None,
    enabled: bool = True,
) -> dict[str, Any]:
    """在一个配置组里新增提供方（带一个模型）。"""
    raw = load_raw()
    key, group = _profile_or_raise(raw, profile)
    cleaned_url = (base_url or "").strip()
    if not cleaned_url.startswith(("http://", "https://")):
        raise ModelConfigError("接口地址要以 http:// 或 https:// 开头")
    provider_name = re.sub(r"[^a-z0-9-]", "-", (name or "").strip().lower()).strip("-")[:40]
    if not provider_name:
        raise ModelConfigError("提供方名只能用字母、数字和短横线")
    entries = group.setdefault("providers", [])
    if any(isinstance(item, dict) and item.get("name") == provider_name for item in entries):
        raise ModelConfigError(f"这一组里已经有 {provider_name}")

    env = f"LLM_API_KEY_{provider_name.upper().replace('-', '_')}"
    entries.append(
        {
            "name": provider_name,
            "type": "openai_compatible",
            "base_url": cleaned_url,
            "api_key": "${" + env + "}",
            "enabled": bool(enabled),
            "priority": len(entries) + 1,
            "timeout_s": 60,
            "max_retries": 2,
            "models": [
                {
                    "id": "main",
                    "remote_name": (model_remote_name or "").strip(),
                    "context_tokens": 128000,
                    "supports": {"json_schema": True, "tools": True, "vision": False},
                }
            ],
        }
    )
    if api_key and api_key.strip():
        _save_secrets({env: api_key.strip()})
    _write_raw(raw)
    return describe(key)


def remove_provider(profile: str | None, provider_name: str) -> dict[str, Any]:
    raw = load_raw()
    key, group = _profile_or_raise(raw, profile)
    entries = group.get("providers") or []
    kept = [item for item in entries if not (isinstance(item, dict) and item.get("name") == provider_name)]
    if len(kept) == len(entries):
        raise ModelConfigError(f"这一组里没有 {provider_name}")
    group["providers"] = kept
    _write_raw(raw)
    return describe(key)


def probe(profile: str | None = None, provider_name: str | None = None) -> dict[str, Any]:
    """探一次连通：按这一组（或指定提供方）的配置真发一个极小请求。"""
    import time

    import httpx

    raw = load_raw()
    key, group = _profile_or_raise(raw, profile)
    providers = [p for p in (group.get("providers") or []) if isinstance(p, dict)]
    target = next((p for p in providers if p.get("name") == provider_name), None)
    if target is None:
        target = next((p for p in providers if p.get("enabled", True)), None)
    if target is None:
        raise ModelConfigError("这一组里还没有提供方")

    base = _resolve_placeholders(str(target.get("base_url") or "")).strip()
    if not base or base.endswith("未配置)"):
        raise ModelConfigError("这个提供方没有填接口地址，或地址里的变量还没配值")
    env = _env_name(target.get("api_key"))
    secret = resolve_env_from_secrets(env) if env else ""
    if not secret:
        raise ModelConfigError("还没有配置密钥")
    models = target.get("models") or []
    model = ""
    if models and isinstance(models[0], dict):
        model = _resolve_placeholders(str(models[0].get("remote_name") or models[0].get("id") or ""))
    if not model or model.endswith("未配置)"):
        raise ModelConfigError("这个提供方还没有填模型名")

    started = time.perf_counter()
    try:
        response = httpx.post(
            base.rstrip("/") + "/chat/completions",
            headers={"Authorization": f"Bearer {secret}", "Content-Type": "application/json"},
            json={"model": model, "messages": [{"role": "user", "content": "答复一个字：好"}], "max_tokens": 8},
            timeout=20.0,
        )
    except httpx.HTTPError as exc:
        return {
            "ok": False,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "message": f"连不上：{type(exc).__name__}",
        }
    latency = int((time.perf_counter() - started) * 1000)
    if response.status_code >= 400:
        return {"ok": False, "latency_ms": latency, "message": f"HTTP {response.status_code}：{response.text[:160]}"}
    return {"ok": True, "latency_ms": latency, "message": f"连通正常，{latency} 毫秒返回", "model": model}
