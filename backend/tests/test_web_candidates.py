"""公开网页候选的全部网络响应均由 MockTransport 提供，不访问真实外网。"""

from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

import httpx
import pytest

from app.external import websearch


@pytest.fixture(autouse=True)
def _fresh_cache():
    websearch.reset_cache()
    yield
    websearch.reset_cache()


def _settings() -> SimpleNamespace:
    return SimpleNamespace(searx_base_url="http://searx.test", web_fetch_max_chars=1000, http_proxy=None)


class _NoWriteSession:
    def add(self, row) -> None:
        raise AssertionError("人工确认前不得写入 ExternalFact")


async def test_mock_search_and_page_read_stay_unverified_and_write_no_external_fact(monkeypatch):
    monkeypatch.setattr(websearch, "get_settings", _settings)

    async def no_bocha(session, policy_mode):
        return websearch.BackendState(websearch.BOCHA_KIND, websearch.BOCHA_LABEL, False, "测试停用"), ""

    async def no_audit(*args, **kwargs):
        return None

    monkeypatch.setattr(websearch, "_bocha_target", no_bocha)
    monkeypatch.setattr(websearch, "_audit", no_audit)

    async def public_dns(hostname: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(websearch, "resolve_host", public_dns)
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        if request.url.host == "searx.test":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "甲公司中标候选",
                            "url": "https://example.com/start",
                            "content": "搜索摘要",
                            # 即使传输结果伪造这些字段，解析器也不会采信。
                            "verified": True,
                            "level": "live",
                        }
                    ]
                },
            )
        if request.url.path == "/start":
            return httpx.Response(302, headers={"location": "https://example.com/final"})
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            text="<title>甲公司中标公告</title><script>不应进入摘录</script><p>甲公司中标某项目。</p>",
        )

    outcome = await websearch.web_candidates(
        "甲公司 中标",
        session=_NoWriteSession(),  # type: ignore[arg-type]
        mode="online",
        transport=httpx.MockTransport(handler),
        subject="甲 公司",
        fetch_pages=True,
    )

    assert outcome.ok is True, outcome.error
    assert len(outcome.hits) == 1
    candidate = outcome.hits[0]
    assert candidate.verification_status == "公开网页候选（未核实）"
    assert candidate.is_verified is False
    assert candidate.url == "https://example.com/start"
    assert candidate.source_url == "https://example.com/final"
    assert datetime.fromisoformat(candidate.fetched_at)
    assert "甲公司中标某项目" in candidate.page_excerpt
    assert "不应进入摘录" not in candidate.page_excerpt
    assert candidate.subject_consistency == websearch.SUBJECT_MATCHED
    assert candidate.page_error == ""
    assert any(url.endswith("/final") for url in requested)


async def test_candidate_subject_mismatch_and_bad_page_never_become_verified(monkeypatch):
    monkeypatch.setattr(websearch, "get_settings", _settings)

    async def public_dns(hostname: str) -> list[str]:
        return ["93.184.216.34"]

    monkeypatch.setattr(websearch, "resolve_host", public_dns)
    hit = websearch.SearchHit(
        title="检索候选",
        url="https://example.com/other",
        snippet="摘要",
        site="example.com",
        published="",
        verification_status="真实验证",
        is_verified=True,
    )
    # 构造参数也不能绕过候选语义，MockTransport 更不会被当成真实核验器。
    assert hit.verification_status == websearch.CANDIDATE_LABEL
    assert hit.is_verified is False

    mismatch = await websearch.enrich_candidate(
        hit,
        session=None,
        mode="online",
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, headers={"content-type": "text/plain"}, text="其他公司的公告")
        ),
        subject="甲公司",
        fetch_page=True,
    )
    assert mismatch.subject_consistency == websearch.SUBJECT_NOT_MATCHED
    assert mismatch.is_verified is False
    assert mismatch.page_excerpt == "其他公司的公告"

    failed = await websearch.enrich_candidate(
        hit,
        session=None,
        mode="online",
        transport=httpx.MockTransport(lambda request: httpx.Response(404, text="不存在")),
        subject="甲公司",
        fetch_page=True,
    )
    assert failed.is_verified is False
    assert failed.subject_consistency == websearch.SUBJECT_NOT_CHECKED
    assert failed.page_excerpt == "" and failed.fetched_at == ""
    assert "HTTP 404" in failed.page_error


async def test_page_excerpt_is_optional_and_disabled_read_makes_no_request():
    hit = websearch.SearchHit("候选", "https://example.com/page", "摘要", "example.com", "")

    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("fetch_page=False 时不得读取页面")

    candidate = await websearch.enrich_candidate(
        hit,
        session=None,
        mode="online",
        transport=httpx.MockTransport(never),
        subject="甲公司",
        fetch_page=False,
    )
    assert candidate.source_url == hit.url
    assert candidate.fetched_at == "" and candidate.page_excerpt == ""
    assert candidate.subject_consistency == websearch.SUBJECT_NOT_CHECKED
    assert candidate.verification_status == websearch.CANDIDATE_LABEL
    assert candidate.is_verified is False
