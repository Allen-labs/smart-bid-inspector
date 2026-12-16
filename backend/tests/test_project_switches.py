"""项目分析开关、运行快照与稳定 Finding ID 的回归测试。

所有模型、知识检索与公开网页访问都使用测试替身，不调用真实服务。
"""

from __future__ import annotations

import importlib
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml
from sqlalchemy import select, text

from app.core import db
from app.inspection import engine
from app.inspection.common import Draft
from app.inspection.rules import load_pre_rules
from app.models import Bidder, Finding, Project, Run


def _draft(finding_id: str) -> Draft:
    return Draft(
        finding_id=finding_id,
        rule_id="B1-07",
        category="B1",
        category_name="同人编制",
        title="测试线索",
        grade="一般关注",
        basis="测试依据",
        reason="测试规则命中",
    )


async def _create_run(client, stage: str, **switches) -> tuple[str, str]:
    body = {
        "name": f"开关运行-{stage}-{uuid.uuid4().hex[:8]}",
        "model_judgement_enabled": False,
        **switches,
    }
    created = await client.post("/api/projects", json=body)
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    offline = await client.put(f"/api/projects/{project_id}/network-policy", json={"mode": "offline"})
    assert offline.status_code == 200, offline.text
    factory = db.session_factory()
    async with factory() as session:
        run = Run(project_id=project_id, stage=stage, status="queued")
        session.add(run)
        await session.commit()
        return project_id, run.id


def _patch_engine(monkeypatch, stage: str, *, with_draft: bool = True) -> dict:
    calls = {
        "providers": [],
        "inspect_providers": [],
        "synthesis_providers": [],
        "recall": [],
        "runners": [],
    }
    finding_id = f"stable-{stage}-finding"
    draft = _draft(finding_id)

    def first_provider():
        calls["providers"].append("first_provider")
        return {"models": [{"remote_name": "must-not-be-called"}]}

    async def inspect_pre(*args, **_kwargs):
        calls["inspect_providers"].append(args[2])
        drafts = [draft] if with_draft else []
        return drafts, {
            "mode": "rule",
            "findings": len(drafts),
            "grades": {"一般关注": len(drafts)} if drafts else {},
            "rating": "未发现异常",
            "rating_reason": "测试规则结果",
        }

    async def inspect_mid(*args, **_kwargs):
        calls["inspect_providers"].append(args[4])
        drafts = [draft] if with_draft else []
        return drafts, {
            "mode": "rule",
            "findings": len(drafts),
            "grades": {"一般关注": len(drafts)} if drafts else {},
            "rating": "未发现异常",
            "rating_reason": "测试规则结果",
        }

    async def synthesize(*args, **_kwargs):
        calls["synthesis_providers"].append(args[4])
        return {"available": False, "reason": "测试：未调用模型"}

    async def ingest(*_args, **_kwargs):
        return None

    class FakeToolRunner:
        def __init__(self, **kwargs):
            self.clauses = []
            calls["runners"].append(kwargs)

    async def knowledge_recall(*args, **kwargs):
        calls["recall"].append((args, kwargs))
        return []

    monkeypatch.setattr(engine, "first_provider", first_provider)
    monkeypatch.setattr(engine.pre, "inspect_pre", inspect_pre)
    monkeypatch.setattr(engine.mid, "inspect_mid", inspect_mid)
    monkeypatch.setattr(engine.synthesis, "run", synthesize)
    monkeypatch.setattr(engine, "ToolRunner", FakeToolRunner)
    monkeypatch.setattr(engine, "_ingest_materials", ingest)
    knowledge_module = importlib.import_module("app.knowledge.recall")
    monkeypatch.setattr(knowledge_module, "recall", knowledge_recall)
    return calls


@pytest.mark.parametrize("stage", ["pre", "mid"])
async def test_model_and_knowledge_off_apply_to_next_pre_and_mid_run(client, monkeypatch, stage):
    """关闭后连 provider 都不解析；逐条与项目归纳都收到 None，知识检索零调用。"""
    calls = _patch_engine(monkeypatch, stage)
    project_id, run_id = await _create_run(
        client,
        stage,
        rule_analysis_enabled=True,
        model_judgement_enabled=False,
        knowledge_recall_enabled=False,
    )

    await engine.execute_run(run_id)

    factory = db.session_factory()
    async with factory() as session:
        run = await session.get(Run, run_id)
        assert run is not None and run.status == "succeeded", run.error if run else "missing run"
        assert run.summary["switches"] == {
            "rule_analysis_enabled": True,
            "model_judgement_enabled": False,
            "knowledge_recall_enabled": False,
            "network_enabled": False,
        }
        assert run.summary["network_mode"] == "offline"
        assert run.summary["knowledge"]["enabled"] is False
        finding = (await session.execute(select(Finding).where(Finding.run_id == run_id))).scalars().one()
        assert finding.id == f"stable-{stage}-finding"
    assert calls["providers"] == []
    assert calls["inspect_providers"] == [None]
    assert calls["synthesis_providers"] == [None]
    assert calls["recall"] == []
    assert len(calls["runners"]) == 1
    assert calls["runners"][0]["knowledge_enabled"] is False


async def test_rule_off_model_off_skips_rule_pipeline(client, monkeypatch):
    calls = _patch_engine(monkeypatch, "pre", with_draft=False)
    _project_id, run_id = await _create_run(
        client,
        "pre",
        rule_analysis_enabled=False,
        model_judgement_enabled=False,
        knowledge_recall_enabled=True,
    )

    await engine.execute_run(run_id)

    factory = db.session_factory()
    async with factory() as session:
        run = await session.get(Run, run_id)
        assert run is not None and run.status == "succeeded", run.error if run else "missing run"
        assert run.summary["findings"] == 0
        assert run.summary["switches"]["rule_analysis_enabled"] is False
        assert "规则分析已关闭" in run.summary["mode_reason"]
    assert calls["inspect_providers"] == []
    assert calls["providers"] == []


async def test_rule_off_model_on_is_explicitly_rejected_at_run_time(client, monkeypatch):
    """绕过 API 的旧数据/并发修改也不能静默跑成“只送模型”。"""
    calls = _patch_engine(monkeypatch, "pre", with_draft=False)
    project_id, run_id = await _create_run(
        client,
        "pre",
        rule_analysis_enabled=False,
        model_judgement_enabled=False,
    )
    factory = db.session_factory()
    async with factory() as session:
        project = await session.get(Project, project_id)
        project.model_judgement_enabled = True
        await session.commit()

    await engine.execute_run(run_id)

    async with factory() as session:
        run = await session.get(Run, run_id)
        assert run is not None and run.status == "failed"
        assert "规则分析已关闭" in run.error and "模型" in run.error
        assert run.summary["switches"]["rule_analysis_enabled"] is False
        assert run.summary["switches"]["model_judgement_enabled"] is True
    assert calls["inspect_providers"] == []
    assert calls["synthesis_providers"] == []
    assert calls["runners"] == []


async def test_offline_mid_run_makes_no_public_search_requests(client, monkeypatch):
    calls = _patch_engine(monkeypatch, "mid", with_draft=False)
    project_id, run_id = await _create_run(
        client,
        "mid",
        rule_analysis_enabled=True,
        model_judgement_enabled=False,
        knowledge_recall_enabled=False,
    )
    factory = db.session_factory()
    async with factory() as session:
        session.add(Bidder(project_id=project_id, name="离线测试投标人"))
        await session.commit()

    public_calls = []

    async def status(*_args, **_kwargs):
        public_calls.append("status")
        return {"available": True}

    async def search(*_args, **_kwargs):
        public_calls.append("search")
        return SimpleNamespace(ok=True, hits=[], backend="test", error="")

    websearch = importlib.import_module("app.external.websearch")
    monkeypatch.setattr(websearch, "status", status)
    monkeypatch.setattr(websearch, "web_search", search)

    await engine.execute_run(run_id)

    async with factory() as session:
        run = await session.get(Run, run_id)
        assert run is not None and run.status == "succeeded", run.error if run else "missing run"
        assert run.summary["switches"]["network_enabled"] is False
        assert run.summary["web_supplement"]["bidders"] == []
        assert "离线" in run.summary["web_supplement"]["note"]
    assert public_calls == []
    assert calls["providers"] == []


async def test_050_project_switch_migration_is_idempotent(client):
    await client.get("/api/projects")  # client 夹具已完成建库；此处同时确认 API 可用
    migration = Path(__file__).resolve().parents[1] / "migrations" / "050_project_analysis_switches.sql"
    sql = migration.read_text(encoding="utf-8")
    engine_instance = await db.startup()
    async with engine_instance.begin() as connection:
        await connection.execute(text(sql))
        await connection.execute(text(sql))
        rows = (
            await connection.execute(
                text(
                    "SELECT column_name, column_default FROM information_schema.columns "
                    "WHERE table_name = 'projects' AND column_name IN "
                    "('rule_analysis_enabled', 'knowledge_recall_enabled')"
                )
            )
        ).all()
    assert len(rows) == 2
    assert all("true" in str(row.column_default).lower() for row in rows)


def test_b7_is_the_only_manual_rule_and_counts_stay_55_54_1():
    path = Path(__file__).resolve().parents[2] / "packs" / "lighting-maintenance" / "rules" / "mid_bid.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    mid_rules = data["rules"]
    manual = [rule for rule in mid_rules if rule.get("manual_only") is True]
    registered = len(load_pre_rules()) + len(mid_rules)
    assert registered == 55
    assert registered - len(manual) == 54
    assert len(manual) == 1
    assert manual[0]["id"] == "B7-01"
    assert "人工核验" in manual[0]["note"]
    assert "不得" in manual[0]["note"] and "反推" in manual[0]["note"]


def test_finding_uses_the_id_assigned_to_the_draft():
    draft = _draft("draft-owned-finding-id")
    finding = engine._finding("run-1", "project-1", "mid", draft)
    assert finding.id == "draft-owned-finding-id"
    assert draft.finding_id == "draft-owned-finding-id"
