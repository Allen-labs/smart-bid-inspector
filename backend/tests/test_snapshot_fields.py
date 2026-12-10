"""企业信息快照的表头与历史项目的拆分：同一字段的不同写法都要认得，否则线索会静默漏掉。"""

from __future__ import annotations

from datetime import UTC, datetime

from app.entities import service as entity_service
from app.external import relations
from app.external.models import ExternalFact

SNAPSHOT = {
    "企业名称": "甲公司",
    "历史共同投标项目": "2025 年滨江工业园物业管理服务项目；2025 年南汇科技园综合物业服务项目",
    "法定代表人": "何某",
    "实际控制人名称": "何某",
    "注册地址": "上海市静安区恒丰路 218 号 601 室",
    "联系电话": "021-63330001",
}


def test_snapshot_headers_are_recognised_in_all_their_spellings():
    assert relations.split_projects(relations._values(SNAPSHOT, "co_bids")) == [
        "2025 年滨江工业园物业管理服务项目",
        "2025 年南汇科技园综合物业服务项目",
    ]
    assert relations._values(SNAPSHOT, "legal_person") == ["何某"]
    assert relations._values(SNAPSHOT, "controller") == ["何某"]
    assert relations._values(SNAPSHOT, "address") == ["上海市静安区恒丰路 218 号 601 室"]
    assert relations._values(SNAPSHOT, "phone") == ["021-63330001"]


def test_project_leader_is_not_the_legal_person():
    # 投标文件里的“项目负责人”不是登记里的单位负责人，不能当成法定代表人
    assert relations._values({"项目负责人": "陈某"}, "legal_person") == []


def _fact(bidder_id: str, projects: str) -> ExternalFact:
    return ExternalFact(
        project_id="p1",
        bidder_id=bidder_id,
        verifier_id="snapshot",
        level="snapshot",
        source="企业信息快照",
        queried_at=datetime.now(UTC),
        facts={"企业名称": bidder_id, "历史共同投标项目": projects},
    )


def test_shared_history_projects_become_nodes_linking_both_bidders():
    extracted = entity_service.extract_from_facts(
        {"b1": "甲公司", "b2": "乙公司"},
        [_fact("b1", "A 项目；B 项目"), _fact("b2", "A 项目；C 项目")],
    )
    projects = {item["name"] for item in extracted.entities if item["kind"] == "project"}
    assert projects == {"A 项目", "B 项目", "C 项目"}  # 一格里的几个项目各自成一个节点
    shared = entity_service._eid("project", entity_service._norm("A 项目"))
    assert sorted(row["source"] for row in extracted.relations if row["target"] == shared) == sorted(
        [entity_service._eid("company", "b1"), entity_service._eid("company", "b2")]
    )
