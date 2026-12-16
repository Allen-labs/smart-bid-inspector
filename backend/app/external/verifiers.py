"""核验适配器与五级降级链：实时接口 → 缓存 → 快照 → 人工核验 → 未核。

每条结果都必须能回答：谁、什么时候、在哪查的、数据截至什么时候、现在用的是哪一级。
降级不静默：取不到就写清卡在哪（受阻九类之一），需要人处理时由 jobs 汇总成待补充事项。

合规硬约束（与 network.egress_decision 一起构成两道闸）：
- 官方没有接口的核验源永远不出网，直接走快照与人工核验；
- 适配器按官方接口的形状实现，默认关闭，需要凭据；
- 接口返回里只保留字段映射里登记的字段（个人信息最小化）；
- 出网留痕：域名、参数摘要、响应摘要、时间；密钥不进日志、不进审计。
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.external import credentials, network, reasons, registry, relations
from app.external.audit import record
from app.external.clock import now_utc
from app.external.models import (
    LEVEL_CACHE,
    LEVEL_LIVE,
    LEVEL_MANUAL,
    LEVEL_SNAPSHOT,
    LEVEL_UNVERIFIED,
    MODE_DEMO,
    MODE_LIVE,
    MODE_OFF,
    MODE_SNAPSHOT,
    ExternalFact,
)
from app.providers import registry as snapshot_store
from app.providers.models import STATUS_PENDING, STATUS_UNABLE, STATUS_VERIFIED, VerificationTask

log = logging.getLogger("inspector")

LIVE_TIMEOUT_SECONDS = 10.0
MANUAL_NOTICE = "需人工登录官方查询入口核验并留存证据"
DEMO_NOTICE = "演示数据，仅供演示，不得作为认定依据"
SNAPSHOT_NOTICE = "快照，非实时数据；仍以官方查询入口为准"
LOCAL_NOTICE = "来自本地库比对，不出网"
SEARCH_NOTICE = "公开网页检索结果只作为线索，标注来源与时间，不直接作为结论"

# 官方接口的调用形状：只按各家公开文档的形状拼请求，不抓取任何网页
_ADAPTERS = ("qcc", "tianyancha", "bocha", "generic")


@dataclass
class PairOutcome:
    """一家投标人对一个核验源的结果。"""

    bidder_id: str
    bidder_name: str
    verifier_id: str
    verifier_name: str
    level: str
    source: str
    queried_at: datetime
    data_as_of: str | None
    facts: dict
    blocked_reason: str | None = None
    assistance_id: str | None = None
    task_id: str | None = None
    needs_assistance: bool = False
    egress: dict | None = None
    notes: list[str] = field(default_factory=list)
    fact_id: str | None = None

    def as_dict(self) -> dict:
        return {
            "bidder_id": self.bidder_id,
            "bidder_name": self.bidder_name,
            "verifier_id": self.verifier_id,
            "verifier_name": self.verifier_name,
            "level": self.level,
            "source": self.source,
            "queried_at": self.queried_at.isoformat(),
            "data_as_of": self.data_as_of,
            "facts": self.facts,
            "blocked_reason": self.blocked_reason,
            "blocked_reason_name": reasons.label_of(self.blocked_reason),
            "assistance_id": self.assistance_id,
        }


# ---------- 字段映射 ----------


def _payload_of(raw: dict) -> dict:
    """接口返回里的数据体：各家包一层，取第一层字典。"""
    for key in ("Result", "result", "Data", "data", "body"):
        value = raw.get(key)
        if isinstance(value, dict):
            return value
        if isinstance(value, list) and value and isinstance(value[0], dict):
            return value[0]
    return raw


def map_facts(column_map: dict, raw: dict) -> dict:
    """按字段映射取字段；没登记的字段一律丢弃，只取与审查相关的字段。"""
    payload = _payload_of(raw)
    out: dict = {}
    for ours, theirs in (column_map or {}).items():
        if theirs in payload:
            out[str(ours)] = payload[theirs]
    return out


def _digest(value: object) -> str:
    """参数与响应的摘要：留痕用，不留原文。"""
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:16]


# ---------- 各级取数 ----------


async def _tier_local(session: AsyncSession, setting: registry.VerifierSetting, subject: str) -> dict | None:
    """本地库比对：法规库与行业标准库走知识组的检索，不出网。"""
    try:
        from app.knowledge.recall import recall
    except ImportError:
        return None
    collection = "regulation" if setting.spec.kind == "regulation" else "standard"
    try:
        items = await recall(session, subject, collections=[collection], top_k=5)
    except Exception as exc:  # noqa: BLE001 - 知识组未交付或检索失败都按取不到处理
        log.warning("本地库检索失败 %s：%s %s", setting.code, type(exc).__name__, exc)
        return None
    rows = [
        {
            "title": item.get("title"),
            "text": item.get("text"),
            "item_id": item.get("item_id"),
            "clause_no": item.get("clause_no"),
            "page_no": item.get("page_no"),
        }
        for item in (items or [])
        if isinstance(item, dict)
    ]
    if not rows:
        return None
    return {"items": rows, "notice": LOCAL_NOTICE, "collection": collection}


async def _tier_cache(
    session: AsyncSession,
    project_id: str,
    bidder_id: str,
    setting: registry.VerifierSetting,
    now: datetime,
) -> PairOutcome | None:
    """缓存：库里已有的实时接口或快照结果，还在缓存有效期内就直接用。"""
    ttl_hours = setting.cache_ttl_hours
    if ttl_hours <= 0:
        return None
    since = now - timedelta(hours=ttl_hours)
    row = (
        await session.execute(
            relations.confirmed_facts_query(project_id)
            .where(
                ExternalFact.bidder_id == bidder_id,
                ExternalFact.verifier_id == setting.code,
                ExternalFact.level.in_((LEVEL_LIVE, LEVEL_SNAPSHOT)),
                ExternalFact.queried_at >= since,
            )
            .order_by(ExternalFact.queried_at.desc())
            .limit(1)
        )
    ).scalars().first()
    if row is None or relations.is_demo_fact(row):
        return None
    facts = dict(row.facts or {})
    facts["cached_from"] = row.level
    facts["cached_at"] = row.queried_at.isoformat()
    return PairOutcome(
        bidder_id=bidder_id,
        bidder_name="",
        verifier_id=setting.code,
        verifier_name=setting.spec.name,
        level=LEVEL_CACHE,
        source=row.source,
        queried_at=now,
        data_as_of=row.data_as_of,
        facts=facts,
    )


def _tier_snapshot(setting: registry.VerifierSetting, subject: str) -> tuple[dict, str, str] | None:
    """快照：读 data/snapshots/{核验源代码}/{日期}.json，不联网。"""
    try:
        date, record_row, digest = snapshot_store.lookup_snapshot(setting.code, subject, None)
    except snapshot_store.SnapshotError:
        return None
    except Exception as exc:  # noqa: BLE001 - 快照文件坏了按没有快照处理
        log.warning("读快照失败 %s：%s %s", setting.code, type(exc).__name__, exc)
        return None
    facts = {
        "record": record_row,
        "snapshot_date": date,
        "notice": SNAPSHOT_NOTICE,
        "raw_hash": digest,
    }
    return facts, f"快照 {date}", date


def _tier_demo(setting: registry.VerifierSetting, subject: str) -> tuple[dict, str, str] | None:
    """演示数据：内置一份标明“演示数据”的记录，用于流程演示与联调。"""
    spec = setting.spec
    if spec.kind not in {"public", "qualification"}:
        return None
    today = now_utc().date().isoformat()
    facts = {
        "notice": DEMO_NOTICE,
        "demo": True,
        "subject": subject,
        "legal_person": f"{subject}演示法定代表人",
        "shareholders": [f"{subject}演示股东甲", f"{subject}演示股东乙"],
        "controller": f"{subject}演示实际控制人",
        "address": "演示省演示市演示区演示路 1 号",
        "phone": "021-00000000",
        "credit_code": "91310000DEMO0000X",
        "co_bids": [],
    }
    return facts, "演示数据（内置）", today


async def _tier_manual(
    session: AsyncSession,
    project_id: str,
    subject: str,
    setting: registry.VerifierSetting,
    reason_code: str,
    now: datetime,
    *,
    dry_run: bool,
) -> tuple[PairOutcome, VerificationTask | None]:
    """人工核验：派发核验任务；同一主体同一事项不重复派。"""
    spec = setting.spec
    item = spec.item_name
    existing = (
        await session.execute(
            select(VerificationTask).where(
                VerificationTask.project_id == project_id,
                VerificationTask.subject == subject,
                VerificationTask.item == item,
            )
        )
    ).scalars().first()

    if existing is not None and existing.status == STATUS_UNABLE:
        # 人已经核过且核不了：不再重复派发，如实记为未核
        outcome = PairOutcome(
            bidder_id="",
            bidder_name=subject,
            verifier_id=setting.code,
            verifier_name=spec.name,
            level=LEVEL_UNVERIFIED,
            source=spec.official_url or "人工核验",
            queried_at=now,
            data_as_of=None,
            facts={
                "status": "未核",
                "notice": "人工核验无法完成：官方入口查不到或无权限",
                "task_id": existing.id,
            },
            blocked_reason=reasons.normalize(existing.reason_code) or reason_code,
            task_id=existing.id,
            needs_assistance=True,
        )
        return outcome, None

    if existing is not None and existing.status == STATUS_VERIFIED:
        verified_at = existing.verified_at or existing.created_at
        outcome = PairOutcome(
            bidder_id="",
            bidder_name=subject,
            verifier_id=setting.code,
            verifier_name=spec.name,
            level=LEVEL_MANUAL,
            source=spec.official_url or "人工核验",
            queried_at=now,
            data_as_of=verified_at.date().isoformat() if verified_at else None,
            facts={
                "notice": "人工核验结论",
                "conclusion": existing.conclusion,
                "verifier": existing.verifier,
                "evidence_name": existing.evidence_name,
                "task_id": existing.id,
            },
            task_id=existing.id,
            needs_assistance=False,
        )
        return outcome, None

    task = existing
    if task is None and not dry_run:
        task = VerificationTask(
            project_id=project_id,
            subject=subject,
            item=item,
            official_source=spec.official_url,
            status=STATUS_PENDING,
            reason_code=reason_code,
        )
        session.add(task)
        await session.flush()
    outcome = PairOutcome(
        bidder_id="",
        bidder_name=subject,
        verifier_id=setting.code,
        verifier_name=spec.name,
        level=LEVEL_MANUAL,
        source=spec.official_url or "人工核验",
        queried_at=now,
        data_as_of=None,
        facts={
            "notice": MANUAL_NOTICE,
            "items": list(spec.fields),
            "task_id": task.id if task is not None else None,
            "official_url": spec.official_url,
        },
        blocked_reason=reason_code,
        task_id=task.id if task is not None else None,
        needs_assistance=True,
    )
    return outcome, task


# ---------- 官方接口适配器 ----------


def _request_for(
    impl: str, spec: registry.VerifierSpec, secret: str, subject: str
) -> tuple[str, str, dict, dict, dict | None]:
    """按各家官方接口的形状拼请求：返回（方法, 地址, 查询参数, 请求头, 请求体）。"""
    url = spec.base_url.rstrip("/") + spec.path
    if impl == "qcc":
        return "GET", url, {"key": secret, "keyword": subject}, {}, None
    if impl == "tianyancha":
        return "GET", url, {"keyword": subject}, {"Authorization": secret}, None
    if impl == "bocha":
        return "POST", url, {}, {"Authorization": f"Bearer {secret}"}, {"query": subject, "count": 5}
    return "GET", url, {"keyword": subject}, {"Authorization": f"Bearer {secret}"}, None


def _reason_from_response(status: int, body: str) -> str:
    """把接口的失败状态收敛到受阻九类。"""
    if status in (401,):
        return reasons.LOGIN_REQUIRED
    if status in (402,):
        return reasons.ACCOUNT_EXPIRED
    if status in (403,):
        return reasons.AUTHORIZATION_REQUIRED
    if status == 429:
        return reasons.RATE_LIMITED
    if "验证码" in body:
        return reasons.CAPTCHA_REQUIRED
    if "登录" in body:
        return reasons.LOGIN_REQUIRED
    return reasons.SITE_UNREACHABLE


async def _live_call(
    session: AsyncSession,
    setting: registry.VerifierSetting,
    credential,
    subject: str,
    user,
) -> tuple[dict | None, str | None, str, dict]:
    """调一次官方接口。返回（事实, 受阻原因, 说明, 留痕）。密钥不进日志、不进留痕。"""
    spec = setting.spec
    secret = credentials.secret_of(credential)
    if not secret:
        return None, reasons.CREDENTIAL_MISSING, "凭据解不开，请重新提供", {}
    impl = spec.impl if spec.impl in _ADAPTERS else "generic"
    method, url, params, headers, body = _request_for(impl, spec, secret, subject)
    trace = {
        "verifier": spec.code,
        "domain": spec.domain,
        "impl": impl,
        "params_digest": _digest(sorted(params.keys())),
        "subject_digest": _digest(subject),
        "at": now_utc().isoformat(),
    }
    from app.core.config import get_settings

    options: dict = {"trust_env": False, "timeout": LIVE_TIMEOUT_SECONDS}
    proxy = get_settings().http_proxy
    if proxy:
        options["proxy"] = proxy
    try:
        async with httpx.AsyncClient(**options) as client:
            if method == "POST":
                response = await client.post(url, headers=headers, json=body)
            else:
                response = await client.get(url, headers=headers, params=params)
    except httpx.HTTPError as exc:
        trace["result"] = "error"
        trace["error"] = type(exc).__name__
        await record(session, user, "external.query", "verifier", spec.code, None, trace, "failed")
        return None, reasons.SITE_UNREACHABLE, f"接口连不上（{type(exc).__name__}）", trace

    text = response.text[:500]
    trace["status"] = response.status_code
    trace["response_digest"] = _digest(text)
    if response.status_code != 200:
        reason = _reason_from_response(response.status_code, text)
        trace["result"] = "blocked"
        await record(session, user, "external.query", "verifier", spec.code, None, trace, "failed")
        return None, reason, f"接口返回 {response.status_code}", trace
    try:
        raw = response.json()
    except ValueError:
        trace["result"] = "bad_json"
        await record(session, user, "external.query", "verifier", spec.code, None, trace, "failed")
        return None, reasons.SITE_UNREACHABLE, "接口返回的不是可解析的内容", trace
    if impl == "bocha":
        pages = ((raw.get("data") or {}).get("webPages") or {}).get("value") or []
        facts = {
            "results": [map_facts(setting.column_map, item) for item in pages if isinstance(item, dict)],
            "notice": SEARCH_NOTICE,
        }
    else:
        facts = map_facts(setting.column_map, raw)
    if not facts or (impl == "bocha" and not facts["results"]):
        trace["result"] = "empty"
        await record(session, user, "external.query", "verifier", spec.code, None, trace, "success")
        return None, reasons.MATERIAL_MISSING, "接口没有返回这个主体的记录", trace
    facts["notice"] = facts.get("notice") or "来自官方接口"
    trace["result"] = "ok"
    await record(session, user, "external.query", "verifier", spec.code, None, trace, "success")
    return facts, None, "", trace


# ---------- 降级链 ----------


async def verify_pair(
    session: AsyncSession,
    *,
    project_id: str,
    bidder_id: str,
    bidder_name: str,
    setting: registry.VerifierSetting,
    policy_mode: str,
    now: datetime | None = None,
    dry_run: bool = False,
    job_id: str | None = None,
    user=None,
) -> PairOutcome:
    """一家投标人对一个核验源走一遍降级链，落一条外部事实（演练时不落库）。"""
    now = now or now_utc()
    spec = setting.spec
    notes: list[str] = []
    blocked: str | None = None
    egress: dict | None = None
    outcome: PairOutcome | None = None

    if not setting.enabled or setting.mode == MODE_OFF:
        outcome = PairOutcome(
            bidder_id=bidder_id,
            bidder_name=bidder_name,
            verifier_id=spec.code,
            verifier_name=spec.name,
            level=LEVEL_UNVERIFIED,
            source=spec.official_url or spec.name,
            queried_at=now,
            data_as_of=None,
            facts={"status": "未核", "notice": "这个核验源当前是关闭状态，未核验"},
        )
    else:
        # 一、实时接口
        if setting.mode == MODE_LIVE:
            if spec.access == registry.ACCESS_LOCAL:
                facts = await _tier_local(session, setting, bidder_name)
                if facts:
                    outcome = PairOutcome(
                        bidder_id=bidder_id,
                        bidder_name=bidder_name,
                        verifier_id=spec.code,
                        verifier_name=spec.name,
                        level=LEVEL_LIVE,
                        source=f"本地{spec.name}",
                        queried_at=now,
                        data_as_of=now.date().isoformat(),
                        facts=facts,
                    )
                else:
                    notes.append("本地库里没有相关内容")
            else:
                decision = network.egress_decision(setting, policy_mode, dry_run=dry_run)
                egress = decision.as_dict()
                if decision.allowed:
                    credential = await credentials.active_for(session, spec.code, now)
                    if credential is None:
                        blocked = reasons.CREDENTIAL_MISSING
                        notes.append("没有可用的凭据")
                    else:
                        facts, reason, message, _trace = await _live_call(session, setting, credential, bidder_name, user)
                        if facts is not None:
                            outcome = PairOutcome(
                                bidder_id=bidder_id,
                                bidder_name=bidder_name,
                                verifier_id=spec.code,
                                verifier_name=spec.name,
                                level=LEVEL_LIVE,
                                source=spec.official_url or spec.base_url,
                                queried_at=now,
                                data_as_of=now.date().isoformat(),
                                facts=facts,
                                egress=egress,
                            )
                        else:
                            blocked = reason
                            notes.append(message)
                else:
                    notes.append(decision.reason)

        # 二、缓存
        if outcome is None:
            cached = await _tier_cache(session, project_id, bidder_id, setting, now)
            if cached is not None:
                cached.bidder_name = bidder_name
                cached.notes = notes
                cached.egress = egress
                cached.blocked_reason = blocked
                outcome = cached

        # 三、快照与演示数据
        if outcome is None and setting.mode in (MODE_SNAPSHOT, MODE_LIVE, MODE_DEMO):
            if setting.mode == MODE_DEMO:
                demo = _tier_demo(setting, bidder_name)
                if demo is not None:
                    facts, source, as_of = demo
                    outcome = PairOutcome(
                        bidder_id=bidder_id,
                        bidder_name=bidder_name,
                        verifier_id=spec.code,
                        verifier_name=spec.name,
                        level=LEVEL_SNAPSHOT,
                        source=source,
                        queried_at=now,
                        data_as_of=as_of,
                        facts=facts,
                        notes=notes,
                        egress=egress,
                        blocked_reason=blocked,
                    )
            if outcome is None:
                snapshot = _tier_snapshot(setting, bidder_name)
                if snapshot is not None:
                    facts, source, as_of = snapshot
                    outcome = PairOutcome(
                        bidder_id=bidder_id,
                        bidder_name=bidder_name,
                        verifier_id=spec.code,
                        verifier_name=spec.name,
                        level=LEVEL_SNAPSHOT,
                        source=source,
                        queried_at=now,
                        data_as_of=as_of,
                        facts=facts,
                        notes=notes,
                        egress=egress,
                        blocked_reason=blocked,
                    )
                else:
                    notes.append("没有可用的快照")
                    blocked = blocked or reasons.MATERIAL_MISSING

        # 四、人工核验
        if outcome is None:
            reason_code = blocked or spec.default_blocked_reason
            manual, task = await _tier_manual(
                session, project_id, bidder_name, setting, reason_code, now, dry_run=dry_run
            )
            manual.bidder_id = bidder_id
            manual.bidder_name = bidder_name
            manual.notes = notes
            manual.egress = egress
            outcome = manual
            if task is not None:
                # 任务刚建出来还没有编号之外的关联；汇总待补充事项时再回填
                outcome.task_id = task.id

    if outcome.notes and "notes" not in outcome.facts:
        outcome.facts = {**outcome.facts, "degraded_reason": "；".join(outcome.notes)}
    if not dry_run:
        fact = ExternalFact(
            project_id=project_id,
            bidder_id=bidder_id,
            verifier_id=spec.code,
            level=outcome.level,
            source=outcome.source[:300],
            queried_at=outcome.queried_at,
            data_as_of=outcome.data_as_of,
            facts=outcome.facts,
            blocked_reason=outcome.blocked_reason,
            job_id=job_id,
        )
        session.add(fact)
        await session.flush()
        outcome.fact_id = fact.id
    return outcome
