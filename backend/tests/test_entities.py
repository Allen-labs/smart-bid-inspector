"""实体关系服务的单元测试：抽取、模糊归并、图写入与查询、关系线索。

用 Kuzu 的临时目录，不碰真实数据；图算法用 NetworkX，实体归并用 rapidfuzz。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.entities import service as entity_service


def _fact(bidder_id: str, facts: dict) -> object:
    """造一条外部事实（只用到这几个字段，用简单对象顶替 ORM 行）。"""

    class _Row:
        pass

    row = _Row()
    row.bidder_id = bidder_id  # type: ignore[attr-defined]
    row.facts = facts  # type: ignore[attr-defined]
    row.queried_at = datetime(2026, 12, 1, tzinfo=UTC)  # type: ignore[attr-defined]
    return row


def test_extract_from_facts_builds_company_and_shared_person():
    names = {"b1": "上海昶垣照明工程有限公司", "b2": "上海澜奕电气设备有限公司"}
    facts = [
        _fact("b1", {"shareholders": ["张三"], "phone": ["13817340612"]}),
        _fact("b2", {"shareholders": ["张三"], "phone": ["13817340612"]}),
    ]
    out = entity_service.extract_from_facts(names, facts)  # type: ignore[arg-type]
    entity_ids = {item["id"] for item in out.entities}
    assert "company:b1" in entity_ids
    assert any(item.startswith("person:张三") for item in entity_ids)
    # 两家都连到同一个股东与同一个电话
    target_ids = {rel["target"] for rel in out.relations}
    assert any("person:张三" in target for target in target_ids)
    assert len([rel for rel in out.relations if rel["kind"] == "same_shareholder"]) == 2


def test_extract_handles_chinese_field_names():
    """快照来自人工导入，字段可能是中文表头。"""
    names = {"b1": "甲公司"}
    facts = [_fact("b1", {"股东": ["李四"], "注册地址": "上海市浦东新区某路 1 号"})]
    out = entity_service.extract_from_facts(names, facts)  # type: ignore[arg-type]
    names_out = {item["name"] for item in out.entities}
    assert "李四" in names_out
    assert "上海市浦东新区某路 1 号" in names_out


def test_merge_fuzzy_merges_almost_identical_company_names():
    entities = [
        {"id": "company:1", "name": "上海昶垣照明工程有限公司", "kind": "company", "origin": "投标人档案"},
        {"id": "company:2", "name": "上海昶垣照明工程有限公司 ", "kind": "company", "origin": "文件名"},
        {"id": "company:3", "name": "完全不同的另一家公司", "kind": "company", "origin": "文件名"},
        {"id": "person:1", "name": "张三", "kind": "person", "origin": "股东"},
    ]
    merged, mapping = entity_service.merge_fuzzy(entities)
    companies = [item for item in merged if item["kind"] == "company"]
    # 前两家相似度够高被合并；第三家保留
    assert len(companies) == 2
    assert mapping.get("company:2") == "company:1"
    assert "company:3" not in mapping


def test_graph_store_write_and_read(tmp_path: Path, monkeypatch):
    """写进 Kuzu 再读出来：实体、关系、等级都留着。"""
    store = entity_service.GraphStore(tmp_path / "g.kuzu")
    monkeypatch.setattr(entity_service, "store", lambda: store)

    entities = [
        {"id": "company:b1", "name": "甲公司", "kind": "company", "origin": "投标人档案"},
        {"id": "company:b2", "name": "乙公司", "kind": "company", "origin": "投标人档案"},
        {"id": "person:张三", "name": "张三", "kind": "person", "origin": "股东"},
    ]
    relations = [
        {
            "source": "company:b1",
            "target": "person:张三",
            "kind": "same_shareholder",
            "grade": "重点核查",
            "fact": "甲公司股东张三",
        },
        {
            "source": "company:b2",
            "target": "person:张三",
            "kind": "same_shareholder",
            "grade": "重点核查",
            "fact": "乙公司股东张三",
        },
    ]
    store.write("p1", entities, relations)

    names = store.entity_names("p1")
    assert len(names) == 3
    edges = store.relations("p1")
    assert len(edges) == 2
    assert {edge["label"] for edge in edges} == {"同一股东"}


@pytest.mark.asyncio
async def test_infer_reports_a_cluster_when_person_bridges_two_companies(tmp_path: Path, monkeypatch):
    """一个股东同时连两家公司 → 出一条要人确认的关系线索。"""
    store = entity_service.GraphStore(tmp_path / "g2.kuzu")
    monkeypatch.setattr(entity_service, "store", lambda: store)
    entities = [
        {"id": "company:b1", "name": "甲公司", "kind": "company", "origin": ""},
        {"id": "company:b2", "name": "乙公司", "kind": "company", "origin": ""},
        {"id": "person:张三", "name": "张三", "kind": "person", "origin": ""},
    ]
    relations = [
        {"source": "company:b1", "target": "person:张三", "kind": "same_shareholder", "grade": "重点核查", "fact": ""},
        {"source": "company:b2", "target": "person:张三", "kind": "same_shareholder", "grade": "重点核查", "fact": ""},
    ]
    store.write("p1", entities, relations)

    clues = await entity_service.infer(session=None, project_id="p1")  # type: ignore[arg-type]
    assert len(clues) == 1
    clue = clues[0]
    assert set(clue["companies"]) == {"甲公司", "乙公司"}
    assert "人员" in clue["bridges"]
    assert "张三" in clue["reason"]
    assert clue["grade"] == "重点核查"


@pytest.mark.asyncio
async def test_infer_only_claims_the_companies_a_bridge_actually_links(tmp_path: Path, monkeypatch):
    """连通块里三家、但中介只连两家时，文案不能写成三家都通过它相连。"""
    store = entity_service.GraphStore(tmp_path / "g3.kuzu")
    monkeypatch.setattr(entity_service, "store", lambda: store)
    entities = [
        {"id": "company:a", "name": "甲公司", "kind": "company", "origin": ""},
        {"id": "company:b", "name": "乙公司", "kind": "company", "origin": ""},
        {"id": "company:c", "name": "丙公司", "kind": "company", "origin": ""},
        {"id": "person:张三", "name": "张三", "kind": "person", "origin": ""},
    ]
    relations = [
        {"source": "company:a", "target": "person:张三", "kind": "same_person", "grade": "疑似异常", "fact": ""},
        {"source": "company:b", "target": "person:张三", "kind": "same_person", "grade": "疑似异常", "fact": ""},
        # 丙只和乙有一条直接关联，与张三无关
        {"source": "company:b", "target": "company:c", "kind": "embedded", "grade": "一般关注", "fact": "同一条线索点名"},
    ]
    store.write("p1", entities, relations)

    clues = await entity_service.infer(session=None, project_id="p1")  # type: ignore[arg-type]
    assert len(clues) == 1
    clue = clues[0]
    assert set(clue["companies"]) == {"甲公司", "乙公司", "丙公司"}
    bridge = next(item for item in clue["bridge_detail"] if item["name"] == "张三")
    assert set(bridge["companies"]) == {"甲公司", "乙公司"}
    # 文案里“通过人员（张三）相连”的主语只有甲、乙，不含丙
    head = clue["reason"].split("通过人员")[0]
    assert "丙公司" not in head
    # 等级取连通块里最重的一条
    assert clue["grade"] == "疑似异常"
