"""演示外部事实必须在每个评级消费入口隔离，真实快照仍正常参与。"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.core import db
from app.entities import service as entity_service
from app.external import jobs, relations, verifiers
from app.external.models import LEVEL_LIVE, LEVEL_SNAPSHOT, LEVEL_UNVERIFIED, ExternalFact
from app.inspection import external_clues
from app.models import Bidder, Project


class _MemoryGraph:
    def __init__(self) -> None:
        self.entities: list[dict] = []
        self.edges: list[dict] = []
        self.reset_project_id = ""

    def reset_project(self, project_id: str) -> None:
        self.reset_project_id = project_id
        self.entities = []
        self.edges = []

    def write(self, project_id: str, entities: list[dict], relations: list[dict]) -> None:
        self.entities = entities
        self.edges = relations

    def entity_names(self, project_id: str) -> dict[str, dict]:
        return {item["id"]: item for item in self.entities}

    def relations(self, project_id: str) -> list[dict]:
        return self.edges


async def _project_with_bidders(name: str) -> dict:
    async with db.session_factory()() as session:
        project = Project(name=name, jurisdiction="gov")
        session.add(project)
        await session.flush()
        left = Bidder(project_id=project.id, name="甲公司")
        right = Bidder(project_id=project.id, name="乙公司")
        session.add_all([left, right])
        await session.flush()
        result = {
            "project_id": project.id,
            "left_id": left.id,
            "right_id": right.id,
            "names": {left.id: left.name, right.id: right.name},
        }
        await session.commit()
        return result


def _fact(
    seed: dict,
    bidder_key: str,
    facts: dict,
    *,
    level: str,
    queried_at: datetime,
) -> ExternalFact:
    return ExternalFact(
        project_id=seed["project_id"],
        bidder_id=seed[bidder_key],
        verifier_id="test-verifier",
        level=level,
        source="测试来源",
        queried_at=queried_at,
        data_as_of="2026-12-01",
        facts=facts,
    )


async def test_demo_facts_never_reach_b6_b8_coverage_entity_graph_or_clusters(client, monkeypatch):
    seed = await _project_with_bidders("只含演示事实")
    now = datetime(2026, 12, 1, tzinfo=UTC)
    demo_values = {
        "demo": True,
        "shareholders": ["演示股东"],
        "address": "演示地址",
        "co_bids": ["演示项目一", "演示项目二"],
    }
    async with db.session_factory()() as session:
        session.add_all(
            [
                _fact(seed, "left_id", demo_values, level=LEVEL_LIVE, queried_at=now),
                _fact(seed, "right_id", demo_values, level=LEVEL_LIVE, queried_at=now),
            ]
        )
        await session.commit()

    async with db.session_factory()() as session:
        assert await relations.project_relations(session, seed["project_id"]) == []
        assert await external_clues.fact_coverage(session, seed["project_id"]) == {
            "enterprise": False,
            "history": False,
        }
        drafts, sources = await external_clues.external_drafts(session, seed["project_id"], seed["names"], [])
        assert drafts == [] and sources == {}

        graph = _MemoryGraph()
        monkeypatch.setattr(entity_service, "store", lambda: graph)
        built = await entity_service.build_project_graph(session, seed["project_id"])
        assert built["entities"] == 2
        assert built["relations"] == 0
        assert graph.reset_project_id == seed["project_id"]
        assert {item["kind"] for item in graph.entities} == {"company"}
        assert graph.edges == []

        def contaminate_stale_graph() -> None:
            companies = [
                {
                    "id": f"company:{seed[key]}",
                    "name": seed["names"][seed[key]],
                    "kind": "company",
                    "origin": "投标人档案",
                }
                for key in ("left_id", "right_id")
            ]
            graph.entities = companies + [
                {"id": "person:演示股东", "name": "演示股东", "kind": "person", "origin": "旧版演示事实"}
            ]
            graph.edges = [
                {
                    "source": f"company:{seed[key]}",
                    "target": "person:演示股东",
                    "kind": "same_shareholder",
                    "label": "同一股东",
                    "grade": "重点核查",
                    "fact": "旧版演示关系",
                    "count": 1,
                }
                for key in ("left_id", "right_id")
            ]

        # 读取与推断都要清掉旧版 Kuzu 子图，不能只保证下一次手动重建是干净的。
        contaminate_stale_graph()
        view = await entity_service.project_graph(session, seed["project_id"])
        assert "演示" not in str(view)
        contaminate_stale_graph()
        assert await entity_service.infer(session, seed["project_id"]) == []

    # 即使另一个调用方绕过共享查询、直接传 ORM 形状的事实列表，抽取层也不能放行。
    direct_rows = [
        SimpleNamespace(bidder_id=seed[key], facts=demo_values, queried_at=now)
        for key in ("left_id", "right_id")
    ]
    direct = entity_service.extract_from_facts(seed["names"], direct_rows)  # type: ignore[arg-type]
    assert {item["kind"] for item in direct.entities} == {"company"}
    assert direct.relations == []


async def test_missing_and_false_demo_flags_still_feed_real_relations(client, monkeypatch):
    seed = await _project_with_bidders("真实事实与更新演示事实混合")
    now = datetime(2026, 12, 1, tzinfo=UTC)
    real_left = {"shareholders": ["真实股东"], "co_bids": ["真实项目一", "真实项目二"]}
    real_right = {"demo": False, "shareholders": ["真实股东"], "co_bids": ["真实项目一", "真实项目二"]}
    async with db.session_factory()() as session:
        session.add_all(
            [
                _fact(seed, "left_id", real_left, level=LEVEL_SNAPSHOT, queried_at=now),
                _fact(seed, "right_id", real_right, level=LEVEL_SNAPSHOT, queried_at=now),
                _fact(
                    seed,
                    "left_id",
                    {"demo": True, "shareholders": ["演示甲"], "address": "演示地址"},
                    level=LEVEL_LIVE,
                    queried_at=now + timedelta(hours=1),
                ),
                _fact(
                    seed,
                    "right_id",
                    {"demo": True, "shareholders": ["演示乙"], "address": "演示地址"},
                    level=LEVEL_LIVE,
                    queried_at=now + timedelta(hours=1),
                ),
                _fact(
                    seed,
                    "left_id",
                    {"notice": "真实未核记录仍应展示"},
                    level=LEVEL_UNVERIFIED,
                    queried_at=now + timedelta(hours=2),
                ),
            ]
        )
        await session.commit()

    async with db.session_factory()() as session:
        edges = await relations.project_relations(session, seed["project_id"])
        assert {edge["kind"] for edge in edges} == {"shareholder", "co_bid"}
        assert "演示" not in str(edges)
        assert await external_clues.fact_coverage(session, seed["project_id"]) == {
            "enterprise": True,
            "history": True,
        }
        drafts, _sources = await external_clues.external_drafts(session, seed["project_id"], seed["names"], [])
        assert {draft.rule_id for draft in drafts} == {"B6-01", "B8-01"}
        assert "演示" not in str(drafts)

        graph = _MemoryGraph()
        monkeypatch.setattr(entity_service, "store", lambda: graph)
        await entity_service.build_project_graph(session, seed["project_id"])
        assert "真实股东" in {item["name"] for item in graph.entities}
        assert "真实项目一" in {item["name"] for item in graph.entities}
        assert "演示" not in str(graph.entities)
        assert "演示" not in str(graph.edges)

        listed = await jobs.project_facts(session, seed["project_id"], page_size=20)
        assert len(listed["items"]) == 3
        assert {item["level"] for item in listed["items"]} == {LEVEL_SNAPSHOT, LEVEL_UNVERIFIED}
        assert all(item["facts"].get("demo") is not True for item in listed["items"])

        setting = SimpleNamespace(
            cache_ttl_hours=24,
            code="test-verifier",
            spec=SimpleNamespace(name="测试核验源"),
        )
        cached = await verifiers._tier_cache(
            session,
            seed["project_id"],
            seed["left_id"],
            setting,  # type: ignore[arg-type]
            now + timedelta(hours=3),
        )
        assert cached is not None
        assert cached.facts["shareholders"] == ["真实股东"]
        assert cached.facts.get("demo") is not True
