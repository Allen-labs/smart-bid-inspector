"""外部数据源注册表：配置读写、离线快照、演示数据、人工核验任务。

第一版不抓取任何网站，这里没有任何出网调用：
- live 模式一律不可用，调用时返回“未接入实时接口”，并把原因写进该数据源的 last_error；
- snapshot 模式只读 data/snapshots/{name}/{日期}.json；
- mock 模式只读本文件里的内置演示数据，每一条都标明“演示数据”；
- manual 模式只生成人工核验任务，由人登录官方入口核验并留存证据。

取数统一返回 ExternalFact。降级规则：当前模式取不到数据时按该数据源的 fallback 再试一次
（最多两跳），降级过程写在 payload 的 degraded_from / error 里。
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import logging
import os
import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.schema import CreateTable

from app.core import db
from app.core.config import BACKEND_DIR, CONFIG_DIR, get_settings
from app.models import Bidder, Run
from app.providers.models import ProviderConfig, VerificationTask

log = logging.getLogger("inspector")

MODES = ("off", "live", "snapshot", "mock", "manual")
MODE_LABEL = {
    "off": "标记未核",
    "live": "实时接口",
    "snapshot": "离线快照",
    "mock": "演示数据",
    "manual": "人工核验",
}

LIVE_UNAVAILABLE = "未接入实时接口：第一版不抓取任何网站，请改用离线快照或人工核验"
MOCK_NOTICE = "演示数据：非真实信息，不得作为认定依据"
SNAPSHOT_NOTICE = "离线快照，非实时数据；仍以官方查询入口为准"
MANUAL_NOTICE = "需人工登录官方查询入口核验并留存证据"

# 数据源的中文名称：配置里只有英文标识，界面上要让人一眼看懂
LABELS = {
    "gsxt": "企业工商信息",
    "bocha": "公开网页搜索",
    "manual": "人工核验",
    "snapshot": "离线快照",
    "mock": "演示数据",
}
KIND_LABEL = {
    "company": "企业信息",
    "search": "搜索引擎",
    "manual": "人工核验",
    "snapshot": "离线快照",
    "mock": "演示数据",
}


def label_of(provider: ProviderConfig) -> str:
    return LABELS.get(provider.name, provider.name)


def kind_label(kind: str) -> str:
    return KIND_LABEL.get(kind, kind)


# 官方查询入口：只登记入口链接，本系统不去抓取。
OFFICIAL_SOURCES: dict[str, str] = {
    "国家企业信用信息公示系统": "https://www.gsxt.gov.cn/",
    "中国裁判文书网": "https://wenshu.court.gov.cn/",
    "上海政府采购网": "https://www.ccgp-shanghai.gov.cn/",
}

# 标中运行结束后为每家投标人生成的核验事项：(事项, 官方入口名)。
# 中国裁判文书网留给人工新增任务时选用（例如核对共同涉诉），三条自动任务里不用。
VERIFICATION_ITEMS: tuple[tuple[str, str], ...] = (
    ("单位负责人是否同一人", "国家企业信用信息公示系统"),
    ("股东或最终受益人是否交叉", "国家企业信用信息公示系统"),
    ("历史是否共同参投", "上海政府采购网"),
)

# 配置文件缺失时的预置五类，与 config/providers.yaml 保持一致。
DEFAULT_PROVIDERS: list[dict] = [
    {
        "name": "gsxt",
        "kind": "company",
        "mode": "off",
        "enabled": False,
        "rate_limit_rpm": 30,
        "cache_ttl_s": 86400,
        "fallback": "manual",
        "description": "企业信息：股东、法定代表人、最终受益人等登记信息。官方入口为国家企业信用信息公示系统；第一版未接入实时接口，默认关闭。",
        "last_error": "",
    },
    {
        "name": "bocha",
        "kind": "search",
        "mode": "off",
        "enabled": False,
        "rate_limit_rpm": 60,
        "cache_ttl_s": 3600,
        "fallback": "manual",
        "description": "搜索引擎：公开网页里的企业关联信息与历史中标公告。第一版未接入实时接口，默认关闭。",
        "last_error": "",
    },
    {
        "name": "manual",
        "kind": "manual",
        "mode": "manual",
        "enabled": True,
        "rate_limit_rpm": 0,
        "cache_ttl_s": 0,
        "fallback": "",
        "description": "公开数据人工核验：生成核验任务，由人登录官方查询入口核对并上传存证。",
        "last_error": "",
    },
    {
        "name": "snapshot",
        "kind": "snapshot",
        "mode": "snapshot",
        "enabled": True,
        "rate_limit_rpm": 120,
        "cache_ttl_s": 3600,
        "fallback": "manual",
        "description": "离线快照：读 data/snapshots/snapshot/ 下导入的 JSON 或 CSV 快照，不联网。",
        "last_error": "",
    },
    {
        "name": "mock",
        "kind": "mock",
        "mode": "mock",
        "enabled": True,
        "rate_limit_rpm": 600,
        "cache_ttl_s": 0,
        "fallback": "manual",
        "description": "演示数据：用于流程演示与联调；每一条都标明“演示数据”，不得作为认定依据。",
        "last_error": "",
    },
]

HEADER = """# 外部数据源：启用、模式、限流、缓存、降级。
# 模式：off 标记未核；live 实时接口（第一版一律不可用，不抓取任何网站）；
#       snapshot 读 data/snapshots/{name}/{日期}.json；mock 读内置演示数据；manual 生成人工核验任务。
# fallback：当前模式取不到数据时降级到的模式。rate_limit_rpm 为 0 表示不限流，cache_ttl_s 为 0 表示不缓存。
# 界面上的“数据源配置”保存后会重写本文件（注释会丢，字段保留）。密钥不写在这里。
"""

SNAPSHOT_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
SUBJECT_KEYS = ("subject", "name", "企业名称", "单位名称", "名称", "投标人", "供应商", "主体")

# 进程内的限流窗口与结果缓存。配置里的限流与缓存只在本进程内生效。
_hits: dict[str, list[float]] = {}
_cache: dict[tuple[str, str, str | None], tuple[float, ExternalFact]] = {}
_schema_ready = False


class SnapshotError(Exception):
    """离线快照不可用：没有文件、格式不对、里面没有这个主体。"""


@dataclass(frozen=True)
class ExternalFact:
    """一条外部事实，统一结构。mode 是实际产出这条事实的模式（降级后是降级到的模式）。"""

    subject: str
    provider: str
    mode: str
    kind: str
    payload: dict
    source_url: str | None
    queried_at: datetime
    snapshot_date: str | None
    raw_hash: str

    def as_dict(self) -> dict:
        return {
            "subject": self.subject,
            "provider": self.provider,
            "mode": self.mode,
            "kind": self.kind,
            "payload": self.payload,
            "source_url": self.source_url,
            "queried_at": self.queried_at.isoformat(),
            "snapshot_date": self.snapshot_date,
            "raw_hash": self.raw_hash,
        }


@dataclass(frozen=True)
class SnapshotInfo:
    snapshot_date: str
    count: int
    created_at: datetime


# ---------- 配置 ----------


def config_path() -> Path:
    """配置文件位置：环境变量优先，其次工程根 config/，再次 backend/config/。"""
    override = os.environ.get("INSPECTOR_PROVIDERS_CONFIG")
    if override:
        return Path(override)
    root = CONFIG_DIR / "providers.yaml"
    if root.exists() or not (BACKEND_DIR / "config" / "providers.yaml").exists():
        return root
    return BACKEND_DIR / "config" / "providers.yaml"


def load_raw(path: str | Path | None = None) -> dict:
    """读整份配置。文件不存在或读坏了都退回预置五类，不让界面空着。"""
    file = Path(path) if path else config_path()
    if file.exists():
        try:
            doc = yaml.safe_load(file.read_text(encoding="utf-8")) or {}
            if isinstance(doc, dict) and isinstance(doc.get("providers"), list):
                return doc
            log.warning("数据源配置格式不对，改用预置配置：%s", file)
        except (OSError, yaml.YAMLError) as exc:
            log.warning("数据源配置读不出来，改用预置配置：%s %s", file, type(exc).__name__)
    return {"providers": [dict(entry) for entry in DEFAULT_PROVIDERS]}


def save_raw(doc: dict) -> None:
    file = config_path()
    file.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, default_flow_style=False, width=100)
    tmp = file.with_name(file.name + ".tmp")
    tmp.write_text(HEADER + body, encoding="utf-8")
    os.replace(tmp, file)  # 写一半就断电也不会留下半个配置文件


def load_providers(path: str | Path | None = None) -> list[ProviderConfig]:
    entries = load_raw(path).get("providers", [])
    return [ProviderConfig.from_entry(entry) for entry in entries if str(entry.get("name", "")).strip()]


def get_provider(name: str, path: str | Path | None = None) -> ProviderConfig | None:
    return next((p for p in load_providers(path) if p.name == name), None)


def update_provider(
    name: str,
    *,
    mode: str | None = None,
    enabled: bool | None = None,
    rate_limit_rpm: int | None = None,
    cache_ttl_s: int | None = None,
    fallback: str | None = None,
) -> ProviderConfig:
    """改一条数据源配置并写回 YAML。未知数据源抛 KeyError；模式不合法抛 ValueError。"""
    doc = load_raw()
    for entry in doc.get("providers", []):
        if entry.get("name") != name:
            continue
        if mode is not None:
            if mode not in MODES:
                raise ValueError(f"模式只能是 {'、'.join(MODES)}")
            entry["mode"] = mode
        if enabled is not None:
            entry["enabled"] = bool(enabled)
        if rate_limit_rpm is not None:
            entry["rate_limit_rpm"] = int(rate_limit_rpm)
        if cache_ttl_s is not None:
            entry["cache_ttl_s"] = int(cache_ttl_s)
        if fallback is not None:
            if fallback and fallback not in MODES:
                raise ValueError(f"降级模式只能是 {'、'.join(MODES)} 或留空")
            entry["fallback"] = fallback
        save_raw(doc)
        reset_state()  # 模式或限流改了，缓存与窗口都要作废
        return ProviderConfig.from_entry(entry)
    raise KeyError(name)


def record_error(name: str, message: str) -> None:
    """把失败原因写进该数据源的 last_error，下次打开配置页还看得到。"""
    doc = load_raw()
    for entry in doc.get("providers", []):
        if entry.get("name") == name:
            entry["last_error"] = f"{datetime.now(UTC).isoformat(timespec='seconds')} {message}"[:500]
            try:
                save_raw(doc)
            except OSError as exc:  # 配置写不回去也不能让取数失败
                log.warning("写回数据源配置失败：%s", type(exc).__name__)
            return


def clear_error(name: str) -> None:
    doc = load_raw()
    for entry in doc.get("providers", []):
        if entry.get("name") == name and entry.get("last_error"):
            entry["last_error"] = ""
            try:
                save_raw(doc)
            except OSError:
                log.warning("写回数据源配置失败：%s", name)
            return


def official_sources() -> dict[str, str]:
    """官方查询入口：YAML 里登记的覆盖内置的。"""
    sources = dict(OFFICIAL_SOURCES)
    for entry in load_raw().get("official_sources") or []:
        if isinstance(entry, dict):
            name, url = str(entry.get("name", "")).strip(), str(entry.get("url", "")).strip()
            if name and url:
                sources[name] = url
    return sources


def verification_specs(subject: str) -> list[dict]:
    """某个主体要核的三件事与各自的官方入口链接。"""
    sources = official_sources()
    return [
        {"subject": subject, "item": item, "official_source": sources.get(portal, "")}
        for item, portal in VERIFICATION_ITEMS
    ]


# ---------- 离线快照 ----------


def snapshot_dir(name: str) -> Path:
    return Path(get_settings().data_dir) / "snapshots" / name


def _records(doc) -> list[dict]:
    if isinstance(doc, list):
        return [row for row in doc if isinstance(row, dict)]
    if isinstance(doc, dict):
        for key in ("records", "items", "data", "rows"):
            if isinstance(doc.get(key), list):
                return [row for row in doc[key] if isinstance(row, dict)]
        return [doc]
    return []


def _created_at(doc, path: Path) -> datetime:
    if isinstance(doc, dict) and doc.get("imported_at"):
        try:
            return datetime.fromisoformat(str(doc["imported_at"]))
        except ValueError:
            pass
    return datetime.fromtimestamp(path.stat().st_mtime, UTC)


def list_snapshots(name: str) -> list[SnapshotInfo]:
    """某数据源已导入的离线快照，按日期倒序。"""
    directory = snapshot_dir(name)
    if not directory.is_dir():
        return []
    infos: list[SnapshotInfo] = []
    for path in sorted(directory.glob("*.json"), reverse=True):
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            log.warning("离线快照读不出来，已跳过：%s", path.name)
            continue
        infos.append(SnapshotInfo(path.stem, len(_records(doc)), _created_at(doc, path)))
    return infos


def validate_snapshot_date(value: str) -> str:
    text = (value or "").strip()
    if not SNAPSHOT_DATE_RE.match(text):
        raise SnapshotError("快照日期格式应为 YYYY-MM-DD")
    try:
        datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise SnapshotError(f"没有这一天：{text}") from None
    return text


def parse_snapshot(file_name: str, data: bytes) -> list[dict]:
    """把上传的 JSON 或 CSV 快照解析成记录列表。"""
    suffix = Path(file_name or "").suffix.lower()
    if suffix == ".json":
        try:
            doc = json.loads(data.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SnapshotError(f"JSON 解析失败：{exc}") from None
        records = _records(doc)
    elif suffix == ".csv":
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise SnapshotError("CSV 不是 UTF-8 编码，请另存为 UTF-8 后再导入") from None
        rows = csv.DictReader(io.StringIO(text))
        records = [{(k or "").strip(): (v or "").strip() for k, v in row.items() if k is not None} for row in rows]
        records = [row for row in records if any(row.values())]
    else:
        raise SnapshotError("只支持 .json 或 .csv 快照")
    if not records:
        raise SnapshotError("快照里没有记录")
    return records


def write_snapshot(name: str, snapshot_date: str, records: list[dict], source_file: str = "") -> SnapshotInfo:
    directory = snapshot_dir(name)
    directory.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    doc = {
        "provider": name,
        "snapshot_date": snapshot_date,
        "imported_at": now.isoformat(),
        "source_file": source_file,
        "records": records,
    }
    (directory / f"{snapshot_date}.json").write_text(
        json.dumps(doc, ensure_ascii=False, indent=2, default=str), encoding="utf-8"
    )
    reset_state()
    return SnapshotInfo(snapshot_date, len(records), now)


def _match(records: list[dict], subject: str) -> dict | None:
    target = subject.strip()
    for record in records:
        for key in SUBJECT_KEYS:
            for actual, value in record.items():
                if str(actual).strip().lower() == key and str(value).strip() == target:
                    return record
    for record in records:  # 表头不认识时，任何一格等于主体名也算命中
        if any(str(value).strip() == target for value in record.values()):
            return record
    return None


def _lookup_snapshot(name: str, subject: str, snapshot_date: str | None) -> tuple[str, dict, str]:
    directory = snapshot_dir(name)
    if snapshot_date:
        path = directory / f"{snapshot_date}.json"
        if not path.is_file():
            raise SnapshotError(f"没有 {snapshot_date} 的离线快照")
    else:
        infos = list_snapshots(name)
        if not infos:
            raise SnapshotError("没有离线快照：请先在数据源配置页导入")
        path = directory / f"{infos[0].snapshot_date}.json"
    raw = path.read_bytes()
    try:
        records = _records(json.loads(raw.decode("utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SnapshotError(f"离线快照 {path.name} 读不出来：{exc}") from None
    record = _match(records, subject)
    if record is None:
        raise SnapshotError(f"离线快照 {path.stem} 里没有 {subject}")
    return path.stem, record, hashlib.sha256(raw).hexdigest()


# ---------- 取数 ----------


def _hash_payload(payload: dict) -> str:
    body = json.dumps(payload, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def _fact(
    provider: ProviderConfig,
    mode: str,
    subject: str,
    payload: dict,
    *,
    snapshot_date: str | None = None,
    raw_hash: str | None = None,
    source_url: str | None = None,
) -> ExternalFact:
    return ExternalFact(
        subject=subject,
        provider=provider.name,
        mode=mode,
        kind=provider.kind,
        payload=payload,
        source_url=source_url,
        queried_at=datetime.now(UTC),
        snapshot_date=snapshot_date,
        raw_hash=raw_hash or _hash_payload(payload),
    )


def _mock_payload(kind: str, subject: str) -> dict:
    """内置演示数据。每一条记录都带 notice，不能被当成真实信息引用。"""
    if kind == "search":
        return {
            "notice": MOCK_NOTICE,
            "demo": True,
            "subject": subject,
            "results": [
                {
                    "title": f"{subject} 演示搜索结果一",
                    "snippet": f"{MOCK_NOTICE}：仅用于演示检索结果的展示位置。",
                    "url": "",
                    "notice": MOCK_NOTICE,
                },
                {
                    "title": f"{subject} 演示搜索结果二",
                    "snippet": f"{MOCK_NOTICE}：仅用于演示检索结果的展示位置。",
                    "url": "",
                    "notice": MOCK_NOTICE,
                },
            ],
        }
    return {
        "notice": MOCK_NOTICE,
        "demo": True,
        "subject": subject,
        "legal_person": "演示法定代表人",
        "shareholders": ["演示股东甲", "演示股东乙"],
        "unified_credit_code": "91310000DEMO0000X",
        "registered_address": "演示省演示市演示区演示路 1 号",
        "established_on": "2015-06-01",
        "registration_status": "存续（在业）",
    }


def _manual_payload(subject: str) -> dict:
    return {
        "action": "manual_verification",
        "subject": subject,
        "notice": MANUAL_NOTICE,
        "items": [
            {"item": spec["item"], "official_source": spec["official_source"]} for spec in verification_specs(subject)
        ],
    }


def _degrade(
    provider: ProviderConfig,
    mode: str,
    subject: str,
    snapshot_date: str | None,
    depth: int,
    message: str,
) -> ExternalFact:
    """当前模式取不到数据：按 fallback 再试一次；降级原因留在 payload 里。"""
    target = provider.fallback or ""
    if target and target != mode and depth < 2:
        fact = _produce(provider, target, subject, snapshot_date, depth + 1)
        payload = dict(fact.payload)
        if "error" in payload:  # 降级后仍然取不到：把降级那一跳的原因也留着
            payload["fallback_error"] = payload.pop("error")
        payload["error"] = message  # 主因：当前模式为什么取不到
        payload["degraded_from"] = mode
        return ExternalFact(
            subject=fact.subject,
            provider=fact.provider,
            mode=fact.mode,
            kind=fact.kind,
            payload=payload,
            source_url=fact.source_url,
            queried_at=fact.queried_at,
            snapshot_date=fact.snapshot_date,
            raw_hash=_hash_payload(payload),
        )
    return _fact(
        provider,
        mode,
        subject,
        {"error": message, "degraded_from": mode, "degraded_to": None, "notice": "取不到时没有可替代的来源"},
    )


def _produce(provider: ProviderConfig, mode: str, subject: str, snapshot_date: str | None, depth: int) -> ExternalFact:
    if mode == "off":
        return _fact(provider, "off", subject, {"status": "未核", "notice": "该数据源当前为关闭状态，未核验"})
    if mode == "manual":
        return _fact(provider, "manual", subject, _manual_payload(subject))
    if mode == "mock":
        return _fact(provider, "mock", subject, _mock_payload(provider.kind, subject))
    if mode == "snapshot":
        try:
            date, record, digest = _lookup_snapshot(provider.name, subject, snapshot_date)
        except SnapshotError as exc:
            record_error(provider.name, str(exc))
            return _degrade(provider, mode, subject, snapshot_date, depth, str(exc))
        payload = {"record": record, "snapshot_date": date, "notice": SNAPSHOT_NOTICE}
        return _fact(provider, "snapshot", subject, payload, snapshot_date=date, raw_hash=digest)
    if mode == "live":
        record_error(provider.name, LIVE_UNAVAILABLE)
        return _degrade(provider, mode, subject, snapshot_date, depth, LIVE_UNAVAILABLE)
    message = f"未知模式：{mode}"
    record_error(provider.name, message)
    return _degrade(provider, mode, subject, snapshot_date, depth, message)


def _rate_limited(provider: ProviderConfig) -> bool:
    limit = provider.rate_limit_rpm
    if limit <= 0:
        return False
    now = time.monotonic()
    window = [stamp for stamp in _hits.get(provider.name, []) if now - stamp < 60]
    if len(window) >= limit:
        _hits[provider.name] = window
        return True
    window.append(now)
    _hits[provider.name] = window
    return False


def lookup_snapshot(name: str, subject: str, snapshot_date: str | None = None) -> tuple[str, dict, str]:
    """按核验源（或数据源）名字取一条快照记录：返回（快照日期, 记录, 文件摘要）。

    没有快照、格式不对、里面没有这个主体时抛 SnapshotError。核验源与数据源共用同一套快照目录。
    """
    return _lookup_snapshot(name, subject, snapshot_date)


def query_fact(name: str, subject: str, snapshot_date: str | None = None) -> ExternalFact:
    """按配置取一条外部事实。不发起任何网络请求；未知数据源抛 KeyError。"""
    provider = get_provider(name)
    if provider is None:
        raise KeyError(name)

    key = (name, subject, snapshot_date)
    cached = _cache.get(key)
    if cached is not None and provider.cache_ttl_s > 0 and time.monotonic() - cached[0] <= provider.cache_ttl_s:
        return cached[1]

    if not provider.enabled:
        return _fact(
            provider,
            "off",
            subject,
            {"status": "未核", "error": "数据源已停用", "degraded_from": provider.mode},
        )
    if _rate_limited(provider):
        message = f"已触发限流：每分钟最多 {provider.rate_limit_rpm} 次"
        record_error(provider.name, message)
        return _fact(provider, provider.mode, subject, {"error": message, "degraded_from": provider.mode})

    fact = _produce(provider, provider.mode, subject, snapshot_date, 0)
    if "error" in fact.payload:
        return fact
    if provider.last_error:
        clear_error(provider.name)
    if provider.cache_ttl_s > 0:
        _cache[key] = (time.monotonic(), fact)
    return fact


def reset_state() -> None:
    """清掉进程内的限流窗口与结果缓存（配置变更、导入快照、测试之间用）。"""
    _hits.clear()
    _cache.clear()


# ---------- 人工核验任务 ----------


async def ensure_schema() -> None:
    """幂等建表：已经跑起来、还没重启过的后端进程也能直接用这张表。"""
    global _schema_ready
    if _schema_ready:
        return
    engine = await db.startup()
    async with engine.begin() as conn:
        await conn.execute(CreateTable(VerificationTask.__table__, if_not_exists=True))
    _schema_ready = True


async def ensure_verification_tasks(run_id: str | None, subjects: Sequence[str] | None = None) -> int:
    """为该次运行所属项目的每家投标人生成 3 条人工核验任务，返回新增条数。

    同一项目重复运行不重复生成：项目里已经有同主体、同事项的任务就跳过，
    人工新增过的也不会被自动任务覆盖。生成失败只记日志，不影响本次审查结论。
    """
    if not run_id:
        return 0
    try:
        await ensure_schema()
        factory = db.session_factory()
        async with factory() as session:
            run = await session.get(Run, run_id)
            if run is None:
                return 0
            if subjects is None:
                rows = (await session.execute(select(Bidder.name).where(Bidder.project_id == run.project_id))).scalars()
                names = [str(name).strip() for name in rows if str(name).strip()]
            else:
                names = [str(name).strip() for name in subjects if str(name).strip()]
            names = list(dict.fromkeys(names))
            if not names:
                return 0
            existing = {
                (row[0], row[1])
                for row in (
                    await session.execute(
                        select(VerificationTask.subject, VerificationTask.item).where(
                            VerificationTask.project_id == run.project_id
                        )
                    )
                ).all()
            }
            created = 0
            for subject in names:
                for spec in verification_specs(subject):
                    if (subject, spec["item"]) in existing:
                        continue
                    session.add(
                        VerificationTask(
                            project_id=run.project_id,
                            subject=subject,
                            item=spec["item"],
                            official_source=spec["official_source"],
                        )
                    )
                    created += 1
            if created:
                await session.commit()
            return created
    except Exception as exc:  # noqa: BLE001 - 生成核验任务失败不影响审查结论，只记日志
        log.warning("生成人工核验任务失败 run=%s：%s %s", run_id, type(exc).__name__, exc)
        return 0
