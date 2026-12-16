"""全网检索：检索源选择与解析、联网网关策略、页面读取的 SSRF 防线、HTTP 层行为。

全部离线：HTTP 用 httpx.MockTransport 注入，域名解析用假解析器，不发出任何真实网络请求。
"""

from __future__ import annotations

import json
import uuid
from types import SimpleNamespace

import httpx
import pytest
from sqlalchemy import select

from app.core import db
from app.external import websearch
from app.external.models import ExternalFact


@pytest.fixture(autouse=True)
def _fresh_cache():
    """检索结果缓存是进程内的：用例之间清掉，免得互相命中。"""
    websearch.reset_cache()
    yield
    websearch.reset_cache()


def _fake_settings(**overrides) -> SimpleNamespace:
    """替掉 get_settings()：只给 websearch 用到的三个字段，其余测试不碰配置。"""
    values = {"searx_base_url": None, "web_fetch_max_chars": 6000, "http_proxy": None}
    values.update(overrides)
    return SimpleNamespace(**values)


def _recording_transport(seen: list[httpx.Request], respond) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return respond(request)

    return httpx.MockTransport(handler)


async def test_offline_gateway_makes_no_request():
    """联网网关离线时一个请求都不发：检索与读网页都如实说离线。"""
    seen: list[httpx.Request] = []
    transport = _recording_transport(seen, lambda request: httpx.Response(200, json={"results": []}))

    outcome = await websearch.web_search("甲公司 中标", transport=transport)
    assert outcome.ok is False
    assert outcome.reason == "gateway_offline"
    assert "联网网关已关闭" in outcome.error
    assert outcome.hits == []

    page = await websearch.read_page("https://example.com/report", transport=transport)
    assert page.ok is False and seen == []

    data = await websearch.status(None)
    assert data["gateway"]["mode"] == "offline"
    assert data["gateway"]["allowed"] is False
    assert data["available"] is False


async def test_searxng_parses_results_and_caches(monkeypatch):
    """自建检索：JSON 结果解析成线索；同一检索词第二次命中缓存，不再出网。"""
    monkeypatch.setattr(websearch, "get_settings", lambda: _fake_settings(searx_base_url="http://searx.test"))
    payload = {
        "results": [
            {
                "title": "甲公司 中标公告",
                "url": "https://www.ccgp.gov.cn/notice/1",
                "content": "甲公司中标某采购项目，金额 800 万元",
                "engine": "bing",
                "publishedDate": "2026-01-02",
            },
            {"title": "没有链接的结果不算数", "url": "", "content": "应被丢弃"},
        ]
    }
    seen: list[httpx.Request] = []
    transport = _recording_transport(seen, lambda request: httpx.Response(200, json=payload))

    outcome = await websearch.web_search("甲公司 中标", session=None, mode="online", transport=transport, count=5)
    assert outcome.ok is True, outcome.error
    assert outcome.backend == "searxng"
    assert outcome.error == ""
    assert len(outcome.hits) == 1
    hit = outcome.hits[0]
    assert hit.title == "甲公司 中标公告"
    assert hit.url == "https://www.ccgp.gov.cn/notice/1"
    assert "甲公司中标" in hit.snippet
    assert hit.site == "www.ccgp.gov.cn"
    assert hit.published == "2026-01-02"

    request = seen[0]
    assert request.url.params["format"] == "json"
    assert request.url.params["language"] == "zh-CN"
    assert request.url.params["q"] == "甲公司 中标"

    # 缓存命中：换一个一被调就失败的传输层，结果仍然原样返回，说明没有再出网
    def boom(request: httpx.Request) -> httpx.Response:
        raise AssertionError("缓存命中时不应再次出网")

    again = await websearch.web_search(
        "甲公司 中标", session=None, mode="online", transport=httpx.MockTransport(boom), count=5
    )
    assert again.ok is True and [hit.url for hit in again.hits] == ["https://www.ccgp.gov.cn/notice/1"]
    assert len(seen) == 1


async def test_bocha_carries_credential_and_parses(monkeypatch):
    """博查：请求头带凭据、按 data.webPages.value 解析；密钥不出现在任何返回里。"""
    payload = {
        "data": {
            "webPages": {
                "value": [
                    {
                        "name": "乙公司 股东变更",
                        "url": "https://www.gsxt.gov.cn/b/2",
                        "summary": "乙公司股东由张某变更为李某",
                        "siteName": "国家企业信用信息公示系统",
                        "datePublished": "2026-02-03",
                    }
                ]
            }
        }
    }
    seen: list[httpx.Request] = []
    transport = _recording_transport(seen, lambda request: httpx.Response(200, json=payload))
    secret = "test-key-abcdef"

    async def fake_target(session, policy_mode):
        state = websearch.BackendState(
            websearch.BOCHA_KIND, websearch.BOCHA_LABEL, True, "", base_url="https://api.bocha.test/v1/web-search"
        )
        return state, secret

    monkeypatch.setattr(websearch, "_bocha_target", fake_target)
    outcome = await websearch.web_search("乙公司 股东", session=None, mode="online", transport=transport, count=3)
    assert outcome.ok is True, outcome.error
    assert outcome.backend == "bocha"
    hit = outcome.hits[0]
    assert hit.title == "乙公司 股东变更" and hit.site == "www.gsxt.gov.cn"

    request = seen[0]
    assert request.method == "POST"
    assert request.headers["Authorization"] == f"Bearer {secret}"
    sent = json.loads(request.read())
    assert sent["query"] == "乙公司 股东"
    assert sent["count"] == 3 and sent["summary"] is True

    # 密钥不进结果、不进错误信息
    assert secret not in str(outcome)


async def test_without_backends_reports_not_configured():
    """什么检索源都没配：检索给出 not_configured，status 如实说不可用并写明每个检索源的原因。"""
    seen: list[httpx.Request] = []
    transport = _recording_transport(seen, lambda request: httpx.Response(200, json={"results": []}))

    outcome = await websearch.web_search("某公司 失信", session=None, mode="online", transport=transport)
    assert outcome.ok is False
    assert outcome.reason == "not_configured"
    assert "检索源" in outcome.error
    assert seen == []

    data = await websearch.status(None, mode="online")
    assert data["gateway"]["mode"] == "online"
    assert data["gateway"]["allowed"] is True
    assert data["available"] is False
    kinds = {item["kind"] for item in data["backends"]}
    assert kinds == {"searxng", "bocha"}
    for item in data["backends"]:
        assert item["enabled"] is False
        assert item["reason"]


async def test_read_page_blocks_private_targets_and_non_html(monkeypatch):
    """读网页的 SSRF 防线：内网与非法协议拒绝、非网页文本拒绝；公网页面剥脚本、取标题、限长。"""

    async def fake_resolve(hostname: str) -> list[str]:
        return ["93.184.216.34"]  # 一个普通公网地址

    monkeypatch.setattr(websearch, "resolve_host", fake_resolve)

    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("被拒绝的链接不应发起请求")

    blocked = [
        "ftp://example.com/file",
        "http://127.0.0.1:8000/admin",
        "http://10.0.0.1/internal",
        "http://localhost/x",
        "http://169.254.169.254/latest/meta-data",
    ]
    for url in blocked:
        page = await websearch.read_page(url, session=None, mode="online", transport=httpx.MockTransport(never))
        assert page.ok is False, url
        assert "拒绝" in page.error or "只支持" in page.error, url

    # 内网地址只给自建检索的配置用（allow_private），这里验证口子本身是通的
    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/plain"}, text="内部检索服务正常")

    inside = await websearch.read_page(
        "http://searxng:8080/search",
        session=None,
        mode="online",
        transport=httpx.MockTransport(ok_handler),
        allow_private=True,
    )
    assert inside.ok is True and inside.text == "内部检索服务正常"

    # 非 HTML / 纯文本的内容类型直接拒绝，不读正文
    def pdf(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4 fake")

    page = await websearch.read_page(
        "https://example.com/doc.pdf", session=None, mode="online", transport=httpx.MockTransport(pdf)
    )
    assert page.ok is False and "不是网页文本" in page.error

    # 剥脚本样式、截断正文、取标题
    monkeypatch.setattr(websearch, "get_settings", lambda: _fake_settings(web_fetch_max_chars=60))
    body = (
        "<html><head><title>中标公告详情</title>"
        "<style>body{color:red}</style></head>"
        "<body><nav>导航</nav><script>alert('x')</script>"
        "<p>甲公司中标某项目 公示</p>" + "很长的正文" * 80 + "<footer>版权</footer></body></html>"
    )

    def html_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=body.encode())

    page = await websearch.read_page(
        "https://example.com/notice/1", session=None, mode="online", transport=httpx.MockTransport(html_handler)
    )
    assert page.ok is True
    assert page.title == "中标公告详情"
    assert "alert" not in page.text and "导航" not in page.text and "版权" not in page.text
    assert "甲公司中标" in page.text
    assert len(page.text) <= 60


async def test_read_page_revalidates_every_redirect_hop(monkeypatch):
    """重定向逐跳校验：公开页面把人引到内网地址时必须拦住；引到另一个公开页面则照常读完。"""

    async def fake_resolve(hostname: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(websearch, "resolve_host", fake_resolve)
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "http://127.0.0.1:8080/admin"})
        if request.url.path == "/entry":
            return httpx.Response(301, headers={"location": "https://example.com/final"})
        return httpx.Response(200, headers={"content-type": "text/html"}, text="<title>终页</title><p>正文</p>")

    blocked = await websearch.read_page(
        "https://example.com/start", session=None, mode="online", transport=httpx.MockTransport(handler)
    )
    assert blocked.ok is False and blocked.reason == websearch.REASON_BLOCKED_URL
    assert "重定向" in blocked.error
    assert all("127.0.0.1" not in url for url in requested), "跟着重定向去请求了内网地址"

    followed = await websearch.read_page(
        "https://example.com/entry", session=None, mode="online", transport=httpx.MockTransport(handler)
    )
    assert followed.ok is True and followed.title == "终页" and "正文" in followed.text


async def test_web_search_api_status_and_unavailable(client, monkeypatch):
    """HTTP 层：status 的形状；没有检索源时单次检索返回 409 WEB_SEARCH_UNAVAILABLE。"""

    async def no_searx():
        return websearch.BackendState("searxng", websearch.SEARX_LABEL, False, "未配置自建检索服务（SearXNG）")

    async def no_bocha(session, policy_mode):
        return websearch.BackendState("bocha", websearch.BOCHA_LABEL, False, "检索源未启用"), ""

    monkeypatch.setattr(websearch, "_searx_state", no_searx)
    monkeypatch.setattr(websearch, "_bocha_target", no_bocha)

    listed = await client.get("/api/web-search/status")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    assert {"gateway", "backends", "available"} == set(body)
    gateway = body["gateway"]
    assert gateway["mode"] in {"offline", "restricted", "online"}
    assert gateway["label"] and gateway["allowed"] == (gateway["mode"] != "offline")
    for item in body["backends"]:
        assert {"kind", "name", "enabled", "reason"} <= set(item)
        assert item["enabled"] is False
    assert body["available"] is False

    posted = await client.post("/api/web-search", json={"query": "甲公司 中标"})
    assert posted.status_code == 409, posted.text
    assert posted.json()["code"] == "WEB_SEARCH_UNAVAILABLE"


async def test_web_search_api_runs_one_search(client, monkeypatch):
    """HTTP 层：单次检索把线索按前端契约的形状返回。"""
    calls: list[dict] = []

    async def fake_search(query, **kwargs):
        calls.append({"query": query, **kwargs})
        return websearch.SearchOutcome(
            True,
            [
                websearch.SearchHit(
                    title="丙公司 失信公告",
                    url="https://creditchina.example.com/r/9",
                    snippet="丙公司被列入失信名单",
                    site="creditchina.example.com",
                    published="2026-03-04",
                )
            ],
            "searxng",
            "",
            "",
        )

    monkeypatch.setattr(websearch, "web_search", fake_search)
    posted = await client.post("/api/web-search", json={"query": "丙公司 失信", "count": 5})
    assert posted.status_code == 200, posted.text
    body = posted.json()
    assert body["ok"] is True and body["backend"] == "searxng"
    assert body["hits"][0]["published"] == "2026-03-04"
    assert {
        "title",
        "url",
        "snippet",
        "site",
        "published",
        "verification_status",
        "is_verified",
        "source_url",
        "fetched_at",
        "page_excerpt",
        "subject_consistency",
        "page_error",
    } == set(body["hits"][0])
    assert body["hits"][0]["verification_status"] == websearch.CANDIDATE_LABEL
    assert body["hits"][0]["is_verified"] is False
    assert body["checked_at"]
    assert calls and calls[0]["query"] == "丙公司 失信" and calls[0]["count"] == 5


async def test_project_web_lookup_returns_candidates_without_writing_facts(client, monkeypatch):
    """按投标人检索只返回候选：每家两条固定查询，人工确认前零事实落库。"""
    project = (
        await client.post(
            "/api/projects", json={"name": f"检索线索-{uuid.uuid4().hex[:8]}", "jurisdiction": "gov"}
        )
    ).json()
    bidder = (await client.post(f"/api/projects/{project['id']}/bidders", json={"name": "甲公司"})).json()
    assert bidder["id"]

    canned = websearch.SearchHit(
        title="甲公司中标公告",
        url="https://www.ccgp.gov.cn/notice/77",
        snippet="甲公司中标某采购项目",
        site="www.ccgp.gov.cn",
        published="2026-01-02",
    )
    calls: list[str] = []

    async def fake_search(query, **kwargs):
        calls.append(query)
        assert kwargs.get("project_id") == project["id"]
        return websearch.SearchOutcome(True, [canned], "searxng", "", "")

    monkeypatch.setattr(websearch, "web_search", fake_search)
    posted = await client.post(f"/api/projects/{project['id']}/web-lookup", json={"bidder_ids": [bidder["id"]]})
    assert posted.status_code == 200, posted.text
    body = posted.json()
    assert body["backend"] == "searxng" and body["checked_at"]
    assert len(body["items"]) == 1
    item = body["items"][0]
    assert item["bidder_id"] == bidder["id"] and item["bidder_name"] == "甲公司"
    assert item["ok"] is True and item["hits"] and item["error"] == ""
    assert item["hits"][0]["url"] == "https://www.ccgp.gov.cn/notice/77"

    # 每家投标人固定两条检索：中标公告、股东与实际控制人
    assert len(calls) == 2
    assert calls[0] == "甲公司 中标 公告"
    assert calls[1] == "甲公司 股东 实际控制人"

    assert item["queries"] == ["甲公司 中标 公告", "甲公司 股东 实际控制人"]
    assert item["hits"][0]["verification_status"] == websearch.CANDIDATE_LABEL
    assert item["hits"][0]["is_verified"] is False
    assert "人工确认前" in item["notice"]

    # 自动检索只留审计，不写 ExternalFact；人工确认后才可由另外的确认入口建事实。
    factory = db.session_factory()
    async with factory() as session:
        rows = list(
            (await session.execute(select(ExternalFact).where(ExternalFact.project_id == project["id"]))).scalars()
        )
    assert rows == []
