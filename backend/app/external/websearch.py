"""全网检索：公开网页检索与页面阅读，产出的都是「线索」，不是已确认的事实。

两个检索源、一个函数：
- 自建检索（SearXNG，INSPECTOR_SEARX_BASE_URL）：免密钥、内网部署，配置了就优先用；
- 博查（bocha-search 检索源）：要启用检索源、要有可用凭据、要联网策略放行。

合规边界与 verifiers.py 一致：
- 出不出网只认 network.effective_mode / egress_decision 这一处判断，这里不另立一套策略；
- 每次出网都留痕：检索源、域名、参数摘要、响应摘要、时间；密钥不进日志、不进审计、不进返回；
- 网络失败一律不抛错：返回 ok=False、一句能看懂的中文 error 和一个稳定的机器 reason。

read_page 是同源的 SSRF 防线：只收 http/https；域名先解析成 IP，
回环、内网、链路本地、保留、组播、未指定地址一律拒绝（自建检索的内网地址用
allow_private 显式放行，绝不允许用户提供的链接走这个口子）。

所有函数容忍 session=None / user=None（跳过审计与库访问），纯函数路径可直接单测。
"""

from __future__ import annotations

import asyncio
import hashlib
import html as html_lib
import ipaddress
import logging
import re
import socket
import time
from dataclasses import dataclass, replace
from urllib.parse import urljoin, urlparse

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.external import credentials, network, registry
from app.external.audit import record as audit_record
from app.external.clock import now_utc
from app.external.models import MODE_OFF, NET_OFFLINE

log = logging.getLogger("inspector")

BOCHA_CODE = "bocha-search"
SEARX_KIND = "searxng"
BOCHA_KIND = "bocha"
SEARX_LABEL = "自建检索（SearXNG）"
BOCHA_LABEL = "博查网页检索"

SEARCH_TIMEOUT_SECONDS = 20.0  # 一次检索的总超时
FETCH_TIMEOUT_SECONDS = 15.0  # 读一个网页的超时
MAX_BODY_BYTES = 2 * 1024 * 1024  # 网页正文最多读 2 MB，够提取正文了
MAX_REDIRECTS = 4  # 读网页最多跟几跳重定向；每一跳都重新校验目标地址
CACHE_TTL_SECONDS = 600  # 同一检索源、同一检索词的结果缓存 10 分钟
SEARCH_CONCURRENCY = 4  # 同时在飞的检索请求上限
MAX_QUERY_CHARS = 200
USER_AGENT = "Mozilla/5.0 (compatible; bid-inspector-websearch)"

# 稳定的机器原因：界面按 reason 决定怎么提示，中文 error 只给人看
REASON_GATEWAY_OFFLINE = "gateway_offline"
REASON_NOT_CONFIGURED = "not_configured"
REASON_CREDENTIAL_MISSING = "credential_missing"
REASON_TIMEOUT = "timeout"
REASON_UNREACHABLE = "unreachable"
REASON_BAD_RESPONSE = "bad_response"
REASON_EMPTY = "empty"
REASON_BLOCKED_URL = "blocked_url"

# 这三类是“当前环境就没有检索能力”，HTTP 层要转成 409；其余是单次查询的失败
CONFIG_REASONS = frozenset({REASON_GATEWAY_OFFLINE, REASON_NOT_CONFIGURED, REASON_CREDENTIAL_MISSING})

CANDIDATE_LABEL = "公开网页候选（未核实）"
FACT_NOTICE = f"{CANDIDATE_LABEL}：公开网页线索，引用须带原文链接；人工确认前不得写入外部事实或参与评级"
SUBJECT_NOT_CHECKED = "not_checked"
SUBJECT_MATCHED = "matched"
SUBJECT_NOT_MATCHED = "not_matched"

_STRIP_BLOCKS_RE = re.compile(
    r"<(script|style|noscript|nav|header|footer)\b[^>]*>.*?</\1\s*>", re.IGNORECASE | re.DOTALL
)
_STRIP_TAGS_RE = re.compile(r"<[^>]+>")
_TITLE_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)
_WHITESPACE_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class SearchHit:
    """一条公开网页候选；页面摘录也只是候选材料，不代表已完成真实性核验。"""

    title: str
    url: str
    snippet: str
    site: str
    published: str
    verification_status: str = CANDIDATE_LABEL
    is_verified: bool = False
    source_url: str = ""
    fetched_at: str = ""
    page_excerpt: str = ""
    subject_consistency: str = SUBJECT_NOT_CHECKED
    page_error: str = ""

    def __post_init__(self) -> None:
        # 检索与页面读取都没有核验能力，尤其不能把 MockTransport 的响应标成真实验证。
        object.__setattr__(self, "verification_status", CANDIDATE_LABEL)
        object.__setattr__(self, "is_verified", False)
        if not self.source_url:
            object.__setattr__(self, "source_url", self.url)


@dataclass
class SearchOutcome:
    """一次检索的结果。ok=False 时 error 是给人看的中文、reason 是给程序看的稳定码。"""

    ok: bool
    hits: list[SearchHit]
    backend: str
    error: str
    reason: str


@dataclass
class PageOutcome:
    """一次页面阅读的结果；text 是截断后的纯文本正文。"""

    ok: bool
    url: str
    title: str
    text: str
    error: str
    reason: str = ""  # 稳定的机器原因，与 SearchOutcome.reason 同一套码
    fetched_at: str = ""


@dataclass(frozen=True)
class BackendState:
    """一个检索源此刻的状态。base_url 不含密钥；密钥只在发起请求的那一刻经手。"""

    kind: str
    name: str
    enabled: bool
    reason: str = ""
    base_url: str = ""

    def as_status(self) -> dict:
        return {"kind": self.kind, "name": self.name, "enabled": self.enabled, "reason": self.reason}


# ---------- 出网判断 ----------


async def _policy_mode(session: AsyncSession | None, project_id: str | None, mode: str | None) -> str:
    """联网模式：显式传入的 mode 优先（测试与纯函数路径用），否则查策略表。

    没有会话就按离线处理：没有策略可查时宁可不连网，也不悄悄出网。
    """
    if mode:
        return mode
    if session is None:
        return NET_OFFLINE
    return await network.effective_mode(session, project_id)


# ---------- 检索源的可用状态 ----------


async def _searx_state() -> BackendState:
    """自建检索：配了地址就可用。它是部署内的内网服务，不需要凭据。"""
    base = (get_settings().searx_base_url or "").strip().rstrip("/")
    if not base:
        return BackendState(SEARX_KIND, SEARX_LABEL, False, "未配置自建检索服务（SearXNG）")
    return BackendState(SEARX_KIND, SEARX_LABEL, True, "", base_url=base)


async def _bocha_target(session: AsyncSession | None, policy_mode: str) -> tuple[BackendState, str]:
    """博查检索源：返回（状态, 密钥）。

    密钥只在这里解出一次、只在拼请求头时用，不进状态字典、不进日志、不进审计。
    """
    if session is None:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, "需要凭据：当前没有可读的配置库"), ""
    setting = await registry.setting_for(session, BOCHA_CODE)
    if setting is None:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, "检索源未登记"), ""
    if not setting.enabled or setting.mode == MODE_OFF:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, "检索源未启用"), ""
    # 出网判断复用核验源的同一套规则：受限模式按白名单放行（api.bochaai.com 已在白名单里）
    decision = network.egress_decision(setting, policy_mode)
    if not decision.allowed:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, decision.reason), ""
    credential = await credentials.active_for(session, BOCHA_CODE)
    if credential is None:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, "需要凭据：请先录入博查 API 密钥"), ""
    secret = credentials.secret_of(credential)
    if not secret:
        return BackendState(BOCHA_KIND, BOCHA_LABEL, False, "需要凭据：已录入的密钥解不开，请重新录入"), ""
    url = setting.spec.base_url.rstrip("/") + setting.spec.path
    return BackendState(BOCHA_KIND, BOCHA_LABEL, True, "", base_url=url), secret


async def _plan(session: AsyncSession | None, policy_mode: str) -> list[tuple[BackendState, str]]:
    """按优先级排出此刻可用的检索源：自建检索优先（免密钥），其次博查。"""
    plan: list[tuple[BackendState, str]] = []
    searx = await _searx_state()
    if searx.enabled:
        plan.append((searx, ""))
    bocha, secret = await _bocha_target(session, policy_mode)
    if bocha.enabled:
        plan.append((bocha, secret))
    return plan


async def status(session: AsyncSession | None = None, *, mode: str | None = None) -> dict:
    """检索能力现在的样子：网关模式、各检索源可用与原因、总体是否可用。"""
    policy_mode = await _policy_mode(session, None, mode)
    searx = await _searx_state()
    bocha, _secret = await _bocha_target(session, policy_mode)
    allowed = policy_mode != NET_OFFLINE
    return {
        "gateway": {"mode": policy_mode, "label": network.mode_label(policy_mode), "allowed": allowed},
        "backends": [searx.as_status(), bocha.as_status()],
        "available": allowed and any(state.enabled for state in (searx, bocha)),
    }


# ---------- HTTP 层（传输可注入，测试用 httpx.MockTransport） ----------


def _http_client(
    transport: httpx.AsyncBaseTransport | None,
    timeout: float,
    *,
    follow_redirects: bool = False,
) -> httpx.AsyncClient:
    """不读系统代理环境（trust_env=False），代理只认配置里的 http_proxy。"""
    options: dict = {
        "trust_env": False,
        "timeout": timeout,
        "follow_redirects": follow_redirects,
    }
    proxy = get_settings().http_proxy
    if proxy:
        options["proxy"] = proxy
    if transport is not None:
        options["transport"] = transport
    return httpx.AsyncClient(**options)


def _digest(value: object) -> str:
    """参数与响应的摘要：留痕用，不留原文。"""
    return hashlib.sha256(str(value).encode("utf-8")).hexdigest()[:16]


async def _audit(
    session: AsyncSession | None,
    user,
    action: str,
    object_type: str,
    object_id: str | None,
    trace: dict,
    result: str,
) -> None:
    """出网留痕：只有摘要与计数。没有会话（纯函数用法）就不记。"""
    if session is None:
        return
    try:
        await audit_record(session, user, action, object_type, object_id, None, trace, result)
    except Exception as exc:  # noqa: BLE001 - 留痕失败不能影响检索本身
        log.warning("检索留痕失败：%s %s", type(exc).__name__, exc)


# ---------- 检索 ----------

_cache: dict[tuple[str, str, int], tuple[float, SearchOutcome]] = {}
_search_semaphore = asyncio.Semaphore(SEARCH_CONCURRENCY)


def reset_cache() -> None:
    """清掉进程内的检索结果缓存（配置变更、测试之间用）。"""
    _cache.clear()


def _cache_get(kind: str, query: str, count: int) -> SearchOutcome | None:
    entry = _cache.get((kind, query, count))
    if entry is None:
        return None
    stamp, outcome = entry
    if time.monotonic() - stamp > CACHE_TTL_SECONDS:
        _cache.pop((kind, query, count), None)
        return None
    return outcome


def _cache_put(kind: str, query: str, count: int, outcome: SearchOutcome) -> None:
    _cache[(kind, query, count)] = (time.monotonic(), outcome)


async def web_search(
    query: str,
    *,
    session: AsyncSession | None = None,
    user=None,
    project_id: str | None = None,
    count: int = 8,
    transport: httpx.AsyncBaseTransport | None = None,
    mode: str | None = None,
) -> SearchOutcome:
    """公开网页检索：自建检索优先，其次博查；失败不抛错，逐个检索源说明原因。"""
    cleaned = (query or "").strip()[:MAX_QUERY_CHARS]
    count = max(1, min(10, int(count or 8)))
    if not cleaned:
        return SearchOutcome(False, [], "", "检索词是空的，请给出要查的关键词", REASON_EMPTY)
    policy_mode = await _policy_mode(session, project_id, mode)
    if policy_mode == NET_OFFLINE:
        # 离线策略：一个请求都不发，直接如实说明
        return SearchOutcome(False, [], "", "联网网关已关闭：当前为离线策略，只能用本地已导入的数据", REASON_GATEWAY_OFFLINE)
    plan = await _plan(session, policy_mode)
    if not plan:
        return SearchOutcome(False, [], "", "还没有可用的检索源：请配置自建检索服务，或启用博查检索源并录入密钥", REASON_NOT_CONFIGURED)

    first_kind = plan[0][0].kind
    errors: list[str] = []
    last_reason = REASON_UNREACHABLE
    for state, secret in plan:
        cached = _cache_get(state.kind, cleaned, count)
        if cached is not None:
            return cached
        outcome = await _search_once(state, secret, cleaned, count, transport, session=session, user=user)
        if outcome.ok:
            _cache_put(state.kind, cleaned, count, outcome)
            return outcome
        errors.append(f"{state.name}：{outcome.error}")
        last_reason = outcome.reason or last_reason
    return SearchOutcome(False, [], first_kind, "；".join(errors), last_reason)


async def web_candidates(
    query: str,
    *,
    session: AsyncSession | None = None,
    user=None,
    project_id: str | None = None,
    count: int = 8,
    transport: httpx.AsyncBaseTransport | None = None,
    mode: str | None = None,
    subject: str | None = None,
    fetch_pages: bool = False,
) -> SearchOutcome:
    """检索公开网页候选，可选读取页面摘录；不创建或更新 ExternalFact。

    页面读取失败只记录在该候选的 page_error 中，不把其他检索结果变成失败。subject 的一致性
    仅表示归一化后的名称是否出现在页面标题或正文里，不是主体身份认证，更不是真实性验证。
    """
    outcome = await web_search(
        query,
        session=session,
        user=user,
        project_id=project_id,
        count=count,
        transport=transport,
        mode=mode,
    )
    if not outcome.ok:
        return outcome
    hits = [
        await enrich_candidate(
            hit,
            session=session,
            user=user,
            project_id=project_id,
            transport=transport,
            mode=mode,
            subject=subject,
            fetch_page=fetch_pages,
        )
        for hit in outcome.hits
    ]
    return SearchOutcome(True, hits, outcome.backend, "", "")


async def enrich_candidate(
    hit: SearchHit,
    *,
    session: AsyncSession | None = None,
    user=None,
    project_id: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    mode: str | None = None,
    subject: str | None = None,
    fetch_page: bool = False,
) -> SearchHit:
    """为候选补充公开页面证据字段，始终保持未核实且不写业务事实表。"""
    candidate = replace(
        hit,
        verification_status=CANDIDATE_LABEL,
        is_verified=False,
        source_url=hit.url,
        fetched_at="",
        page_excerpt="",
        subject_consistency=SUBJECT_NOT_CHECKED,
        page_error="",
    )
    if not fetch_page:
        return candidate
    page = await read_page(
        hit.url,
        session=session,
        user=user,
        project_id=project_id,
        transport=transport,
        mode=mode,
    )
    if not page.ok:
        return replace(candidate, page_error=page.error)

    consistency = SUBJECT_NOT_CHECKED
    normalized_subject = _WHITESPACE_RE.sub("", subject or "").casefold()
    if normalized_subject:
        page_text = _WHITESPACE_RE.sub("", f"{page.title} {page.text}").casefold()
        consistency = SUBJECT_MATCHED if normalized_subject in page_text else SUBJECT_NOT_MATCHED
    return replace(
        candidate,
        source_url=page.url or hit.url,
        fetched_at=page.fetched_at,
        page_excerpt=page.text,
        subject_consistency=consistency,
    )


async def _search_once(
    state: BackendState,
    secret: str,
    query: str,
    count: int,
    transport: httpx.AsyncBaseTransport | None,
    *,
    session: AsyncSession | None,
    user,
) -> SearchOutcome:
    """对一个检索源发起一次请求并解析。网络异常一律收敛成 ok=False。"""
    domain = urlparse(state.base_url).hostname or ""
    trace = {
        "backend": state.kind,
        "domain": domain,
        "query_digest": _digest(query),
        "query_len": len(query),
        "count": count,
        "at": now_utc().isoformat(),
    }
    async with _search_semaphore:
        try:
            async with _http_client(transport, SEARCH_TIMEOUT_SECONDS) as client:
                if state.kind == SEARX_KIND:
                    response = await client.get(
                        state.base_url.rstrip("/") + "/search",
                        params={"q": query, "format": "json", "language": "zh-CN", "safesearch": 1, "count": count},
                    )
                else:
                    response = await client.post(
                        state.base_url,
                        headers={"Authorization": f"Bearer {secret}"},
                        json={"query": query, "count": count, "summary": True},
                    )
        except httpx.TimeoutException:
            trace["result"] = "timeout"
            await _audit(session, user, "web.search", "web_search", state.kind, trace, "failed")
            return SearchOutcome(False, [], state.kind, "检索服务响应超时，请稍后再试", REASON_TIMEOUT)
        except httpx.HTTPError as exc:
            trace["result"] = "error"
            trace["error"] = type(exc).__name__
            await _audit(session, user, "web.search", "web_search", state.kind, trace, "failed")
            return SearchOutcome(False, [], state.kind, "检索服务暂时连不上", REASON_UNREACHABLE)

    trace["status"] = response.status_code
    trace["response_digest"] = _digest(response.text[:500])
    if response.status_code != 200:
        trace["result"] = "bad_status"
        await _audit(session, user, "web.search", "web_search", state.kind, trace, "failed")
        return SearchOutcome(False, [], state.kind, f"检索服务返回 {response.status_code}", REASON_BAD_RESPONSE)
    try:
        raw = response.json()
    except ValueError:
        trace["result"] = "bad_json"
        await _audit(session, user, "web.search", "web_search", state.kind, trace, "failed")
        return SearchOutcome(False, [], state.kind, "检索服务返回的内容无法解析", REASON_BAD_RESPONSE)
    hits = _parse_searx(raw) if state.kind == SEARX_KIND else _parse_bocha(raw)
    if not hits:
        trace["result"] = "empty"
        await _audit(session, user, "web.search", "web_search", state.kind, trace, "success")
        return SearchOutcome(False, [], state.kind, "没有检索到相关内容，可以换个关键词再试", REASON_EMPTY)
    trace["result"] = "ok"
    trace["hits"] = len(hits)
    await _audit(session, user, "web.search", "web_search", state.kind, trace, "success")
    return SearchOutcome(True, hits, state.kind, "", "")


def _clean_text(value: object, limit: int = 500) -> str:
    return _WHITESPACE_RE.sub(" ", str(value or "")).strip()[:limit]


def _site_of(url: str, fallback: str = "") -> str:
    host = urlparse(str(url or "")).hostname or ""
    return host or _clean_text(fallback, 100)


def _parse_searx(raw: dict) -> list[SearchHit]:
    """SearXNG 的 JSON 格式：results[] 里 title / url / content / engine / publishedDate。"""
    hits: list[SearchHit] = []
    for row in raw.get("results") or []:
        if not isinstance(row, dict):
            continue
        url = _clean_text(row.get("url"), 2000)
        if not url:
            continue
        hits.append(
            SearchHit(
                title=_clean_text(row.get("title"), 300),
                url=url,
                snippet=_clean_text(row.get("content"), 500),
                site=_site_of(url, _clean_text(row.get("engine"), 100)),
                published=_clean_text(row.get("publishedDate"), 40),
            )
        )
    return hits


def _parse_bocha(raw: dict) -> list[SearchHit]:
    """博查的返回：data.webPages.value[] 里 name / url / summary|snippet / siteName / datePublished。"""
    pages = ((raw.get("data") or {}).get("webPages") or {}).get("value") or []
    hits: list[SearchHit] = []
    for row in pages:
        if not isinstance(row, dict):
            continue
        url = _clean_text(row.get("url"), 2000)
        if not url:
            continue
        hits.append(
            SearchHit(
                title=_clean_text(row.get("name"), 300),
                url=url,
                snippet=_clean_text(row.get("summary") or row.get("snippet"), 500),
                site=_site_of(url, _clean_text(row.get("siteName"), 100)),
                published=_clean_text(row.get("datePublished"), 40),
            )
        )
    return hits


# ---------- 页面阅读 ----------


def _is_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """回环、内网、链路本地、保留、组播、未指定地址一律不算公网。"""
    return not (
        ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified
    )


async def resolve_host(hostname: str) -> list[str]:
    """域名解析成 IP 列表；失败返回空表（空表按拒绝处理，宁可少读一个页面）。"""

    def _lookup() -> list[str]:
        try:
            infos = socket.getaddrinfo(hostname, None)
        except OSError:
            return []
        return [info[4][0] for info in infos]

    return await asyncio.to_thread(_lookup)


async def _host_is_public(hostname: str) -> bool:
    """字面 IP 直接判断；域名先解析，解析不出结果或解析出内网地址都拒绝。"""
    if hostname == "localhost" or hostname.endswith(".localhost"):
        return False
    try:
        direct = ipaddress.ip_address(hostname)
    except ValueError:
        direct = None
    if direct is not None:
        return _is_public_ip(direct)
    resolved = await resolve_host(hostname)
    if not resolved:
        return False
    for ip_text in resolved:
        try:
            ip = ipaddress.ip_address(ip_text)
        except ValueError:
            return False
        if not _is_public_ip(ip):
            return False
    return True


def _html_to_text(html_text: str, max_chars: int) -> tuple[str, str]:
    """剥掉脚本、样式、导航等结构再压成一行纯文本，截到 max_chars。"""
    title = ""
    matched = _TITLE_RE.search(html_text)
    if matched:
        title = _WHITESPACE_RE.sub(" ", html_lib.unescape(matched.group(1))).strip()[:200]
    cleaned = _STRIP_BLOCKS_RE.sub(" ", html_text)
    cleaned = _STRIP_TAGS_RE.sub(" ", cleaned)
    text = _WHITESPACE_RE.sub(" ", html_lib.unescape(cleaned)).strip()
    return title, text[:max_chars]


async def read_page(
    url: str,
    *,
    session: AsyncSession | None = None,
    user=None,
    project_id: str | None = None,
    transport: httpx.AsyncBaseTransport | None = None,
    mode: str | None = None,
    allow_private: bool = False,
) -> PageOutcome:
    """读一个公开网页的正文文本。只收 http/https；内网地址拒绝（allow_private 只给自建检索用）。

    用户提供的链接绝不传 allow_private：这条口子只为配置里的内网检索服务地址存在。
    """
    cleaned = (url or "").strip()
    parts = urlparse(cleaned)
    scheme = (parts.scheme or "").lower()
    hostname = (parts.hostname or "").lower()
    if scheme not in ("http", "https") or not hostname:
        return PageOutcome(False, cleaned, "", "", "只支持 http/https 的公开网页链接", REASON_BLOCKED_URL)

    # 离线判断放在域名解析之前：策略不允许时连 DNS 都不去碰
    policy_mode = await _policy_mode(session, project_id, mode)
    if policy_mode == NET_OFFLINE:
        return PageOutcome(False, cleaned, "", "", "联网网关已关闭：当前为离线策略，不能读取网页", REASON_GATEWAY_OFFLINE)

    async def _target(url: str, redirected: bool) -> tuple[str, str] | None:
        """这一跳的目标是否可读。重定向可能把公开地址引到内网，所以每一跳都要重新校验。"""
        parts = urlparse(url)
        scheme = (parts.scheme or "").lower()
        host = (parts.hostname or "").lower()
        if scheme not in ("http", "https") or not host:
            return ("重定向后的地址不是 http/https 链接，已停止读取" if redirected else "只支持 http/https 的公开网页链接"), REASON_BLOCKED_URL
        if not allow_private and not await _host_is_public(host):
            return ("页面重定向到了本机或内网地址，已拒绝读取" if redirected else "这个链接指向本机或内网地址，已拒绝读取"), REASON_BLOCKED_URL
        return None

    first_problem = await _target(cleaned, False)
    if first_problem is not None:
        return PageOutcome(False, cleaned, "", "", first_problem[0], first_problem[1])

    try:
        max_chars = int(get_settings().web_fetch_max_chars)
    except (TypeError, ValueError):
        max_chars = 0
    if max_chars <= 0:
        max_chars = 6000  # 配置坏了就回到默认值，不能把正文整个丢掉
    trace = {"domain": hostname, "url_digest": _digest(cleaned), "at": now_utc().isoformat()}
    # 不让客户端自动跟随重定向：逐跳校验目标地址，最多跟 4 跳
    async with _http_client(transport, FETCH_TIMEOUT_SECONDS, follow_redirects=False) as client:
        current = cleaned
        response = None
        for hop in range(MAX_REDIRECTS + 1):
            request = client.build_request(
                "GET", current, headers={"User-Agent": USER_AGENT, "Accept": "text/html,text/plain"}
            )
            try:
                response = await client.send(request, stream=True)
            except httpx.TimeoutException:
                trace["result"] = "timeout"
                await _audit(session, user, "web.read", "web_page", hostname, trace, "failed")
                return PageOutcome(False, cleaned, "", "", "读取网页超时，稍后再试", REASON_TIMEOUT)
            except httpx.HTTPError as exc:
                trace["result"] = "error"
                trace["error"] = type(exc).__name__
                await _audit(session, user, "web.read", "web_page", hostname, trace, "failed")
                return PageOutcome(False, cleaned, "", "", f"网页连不上（{type(exc).__name__}）", REASON_UNREACHABLE)
            if response.status_code not in (301, 302, 303, 307, 308):
                break
            location = response.headers.get("location") or ""
            await response.aclose()
            response = None
            if not location or hop == MAX_REDIRECTS:
                await _audit(session, user, "web.read", "web_page", hostname, {**trace, "result": "too_many_redirects"}, "failed")
                return PageOutcome(False, cleaned, "", "", "网页重定向次数过多，已停止读取", REASON_BAD_RESPONSE)
            current = urljoin(current, location)
            problem = await _target(current, True)
            if problem is not None:
                await _audit(session, user, "web.read", "web_page", hostname, {**trace, "result": "blocked_redirect"}, "failed")
                return PageOutcome(False, cleaned, "", "", problem[0], problem[1])
        assert response is not None  # 跟完重定向一定拿得到最终响应

    if response.status_code < 200 or response.status_code >= 300:
        trace["result"] = "bad_status"
        trace["status"] = response.status_code
        await response.aclose()
        await _audit(session, user, "web.read", "web_page", hostname, trace, "failed")
        return PageOutcome(
            False, cleaned, "", "", f"网页返回 HTTP {response.status_code}，未提取候选摘录", REASON_BAD_RESPONSE
        )
    content_type = (response.headers.get("content-type") or "").lower()
    if content_type and not content_type.startswith(("text/html", "text/plain")):
        trace["result"] = "not_html"
        await response.aclose()
        await _audit(session, user, "web.read", "web_page", hostname, trace, "failed")
        return PageOutcome(False, cleaned, "", "", "这个链接不是网页文本，只支持 HTML 或纯文本页面", REASON_BAD_RESPONSE)
    body = b""
    try:
        async for chunk in response.aiter_bytes():
            body += chunk
            if len(body) >= MAX_BODY_BYTES:
                break
    finally:
        await response.aclose()
    trace["result"] = "ok"
    trace["bytes"] = len(body)
    charset_match = re.search(r"charset=([\w-]+)", content_type)
    encoding = charset_match.group(1) if charset_match else "utf-8"
    try:
        html_text = body.decode(encoding, errors="replace")
    except (LookupError, UnicodeDecodeError):
        html_text = body.decode("utf-8", errors="replace")
    title, text = _html_to_text(html_text, max_chars)
    await _audit(session, user, "web.read", "web_page", hostname, trace, "success")
    return PageOutcome(True, current, title, text, "", fetched_at=now_utc().isoformat())
