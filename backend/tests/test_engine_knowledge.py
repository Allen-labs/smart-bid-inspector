"""引擎专用知识召回：按明确法规依据精确取原文，不用语义结果凑数。"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.inspection import tools
from app.inspection.tools import ToolRunner
from app.knowledge import recall


def _regulation_row(chunk_id: str, title: str, clause_no: str):
    return SimpleNamespace(
        chunk_id=chunk_id,
        item_id=f"item-{chunk_id}",
        version_id=f"version-{chunk_id}",
        text=f"{clause_no} 这是对应法规的已发布原文。",
        page_no=0,
        bbox=None,
        clause_no=clause_no,
        title=title,
        collection="regulation",
        layer="shared",
        replaced_by=None,
        score=1.0,
    )


REGULATION_ROWS = [
    _regulation_row("zb32", "中华人民共和国招标投标法", "第三十二条"),
    _regulation_row("zb37", "中华人民共和国招标投标法", "第三十七条"),
    _regulation_row("tl39", "中华人民共和国招标投标法实施条例", "第三十九条"),
    _regulation_row("tl40", "中华人民共和国招标投标法实施条例", "第四十条"),
    _regulation_row("zfcg32", "中华人民共和国政府采购法", "第三十二条"),
]


class FakeResult:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeSession:
    def __init__(self, rows):
        self.rows = rows
        self.statements: list[str] = []

    async def execute(self, statement, params):
        self.statements.append(str(statement))
        return FakeResult(self.rows)


def _forbid_semantic_search(monkeypatch: pytest.MonkeyPatch) -> None:
    async def semantic_search_must_not_run(*args, **kwargs):
        raise AssertionError("精确依据召回不得回退到语义检索")

    monkeypatch.setattr(recall, "search", semantic_search_must_not_run)


async def test_exact_basis_recall_matches_normalized_names_and_multiple_clauses(monkeypatch: pytest.MonkeyPatch):
    _forbid_semantic_search(monkeypatch)
    session = FakeSession(REGULATION_ROWS)
    rows = await recall.recall(
        session,
        "《 招标投标法 》第三十二条、第三十七条、《招投标条例》第四十条",
        collections=["regulation"],
        top_k=10,
        exact_basis=True,
    )

    expected = {
        ("中华人民共和国招标投标法", "第三十二条"),
        ("中华人民共和国招标投标法", "第三十七条"),
        ("中华人民共和国招标投标法实施条例", "第四十条"),
    }
    actual = {(row["title"], row["clause_no"]) for row in rows}
    assert actual == expected
    assert all(row["text"] and not row["insufficient"] for row in rows)
    assert "i.published_version_id = c.version_id" in session.statements[0]
    assert "i.status = 'published'" in session.statements[0]


async def test_exact_basis_recall_returns_empty_for_wrong_law_or_clause(monkeypatch: pytest.MonkeyPatch):
    _forbid_semantic_search(monkeypatch)
    session = FakeSession(REGULATION_ROWS)
    wrong_law = await recall.recall(
        session,
        "《中华人民共和国政府采购法》第四十条",
        collections=["regulation"],
        exact_basis=True,
    )
    missing_clause = await recall.recall(
        session,
        "《招标投标法》第九百九十九条",
        collections=["regulation"],
        exact_basis=True,
    )
    unknown_law = await recall.recall(
        session,
        "《不存在的法规》第三十二条",
        collections=["regulation"],
        exact_basis=True,
    )

    assert wrong_law == []
    assert missing_clause == []
    assert unknown_law == []


async def test_exact_basis_recall_without_parseable_basis_does_not_query():
    class NoSQLSession:
        async def execute(self, *args, **kwargs):
            raise AssertionError("没有可解析依据时不应执行 SQL")

    rows = await recall.recall(
        NoSQLSession(),
        "不同投标人的投标文件由同一单位或者个人编制",
        collections=["regulation"],
        exact_basis=True,
    )
    assert rows == []


async def test_regulation_tool_can_be_disabled_without_sql(monkeypatch: pytest.MonkeyPatch):
    def session_factory_must_not_run():
        raise AssertionError("关闭知识检索后不应创建数据库会话")

    async def recall_must_not_run(*args, **kwargs):
        raise AssertionError("关闭知识检索后不应调用知识库")

    monkeypatch.setattr(tools, "recall", recall_must_not_run)
    runner = ToolRunner(session_factory=session_factory_must_not_run, knowledge_enabled=False)
    result = await runner.search_regulation("《招标投标法》第三十二条")

    assert result["insufficient"] is True
    assert result["items"] == []
    assert "关闭" in result["note"]


async def test_regulation_tool_keeps_default_semantic_recall(monkeypatch: pytest.MonkeyPatch):
    captured = {}

    class SessionContext:
        async def __aenter__(self):
            return object()

        async def __aexit__(self, *args):
            return None

    async def fake_recall(session, query, **kwargs):
        captured["query"] = query
        captured["kwargs"] = kwargs
        return [{"text": "第三十二条 原文", "title": "中华人民共和国招标投标法", "clause_no": "第三十二条"}]

    monkeypatch.setattr(tools, "recall", fake_recall)
    runner = ToolRunner(session_factory=SessionContext, domain="construction", project_id="project-1")
    result = await runner.search_regulation("投标人相互串通投标报价")

    assert result["insufficient"] is False
    assert result["items"][0]["clause_no"] == "第三十二条"
    assert captured["query"] == "投标人相互串通投标报价"
    assert captured["kwargs"]["collections"] == ["regulation"]
    assert captured["kwargs"]["domain"] == "construction"
    assert captured["kwargs"]["project_id"] == "project-1"
    assert "exact_basis" not in captured["kwargs"]
