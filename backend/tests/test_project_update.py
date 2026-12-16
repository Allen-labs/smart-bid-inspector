"""项目基础信息修改（PATCH /api/projects/{id}）：改名、归档与取消归档、权限点。

前端归档按钮调 projectsApi.update(id, { stage: 'archived' })，返回与 GET 相同的 ProjectOut。
"""

from __future__ import annotations

from sqlalchemy import select

from app.audit.models import AuditLog
from app.core import db


async def _create(client, name: str = "2026 年路灯养护项目") -> str:
    created = await client.post("/api/projects", json={"name": name, "jurisdiction": "gov"})
    assert created.status_code == 201, created.text
    return created.json()["id"]


async def test_archive_and_unarchive(client):
    project_id = await _create(client)

    archived = await client.patch(f"/api/projects/{project_id}", json={"stage": "archived"})
    assert archived.status_code == 200, archived.text
    body = archived.json()
    assert body["stage"] == "archived" and body["archived_at"] is not None
    # 返回与 GET 相同的结构
    got = (await client.get(f"/api/projects/{project_id}")).json()
    assert got["stage"] == "archived" and got["archived_at"] == body["archived_at"]

    # 归档后只读：其他修改被拒，只有取消归档放行
    locked = await client.patch(f"/api/projects/{project_id}", json={"name": "换名字"})
    assert locked.status_code == 409

    unarchived = await client.patch(f"/api/projects/{project_id}", json={"stage": "materials"})
    assert unarchived.status_code == 200, unarchived.text
    assert unarchived.json()["stage"] == "materials"
    assert unarchived.json()["archived_at"] is None

    # 取消归档后又可以改了
    renamed = await client.patch(f"/api/projects/{project_id}", json={"name": "2026 年路灯养护项目（更名）"})
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "2026 年路灯养护项目（更名）"


async def test_update_fields_and_invalid_stage(client):
    project_id = await _create(client)

    updated = await client.patch(
        f"/api/projects/{project_id}",
        json={"name": "更名后的项目", "procurement_mode": "公开招标", "jurisdiction": "construction"},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["name"] == "更名后的项目"
    assert body["procurement_mode"] == "公开招标"
    assert body["jurisdiction"] == "construction"

    # 阶段只能取允许值；空的修改体没有意义
    bad_stage = await client.patch(f"/api/projects/{project_id}", json={"stage": "不存在"})
    assert bad_stage.status_code == 422
    empty = await client.patch(f"/api/projects/{project_id}", json={})
    assert empty.status_code == 422
    missing = await client.patch("/api/projects/no-such-id", json={"name": "换个名字"})
    assert missing.status_code == 404


async def test_patch_requires_configure_permission(client, login_as):
    """复核人即使进了项目，没有配置项目的权限点也改不了。"""
    project_id = await _create(client)
    reviewer = await login_as("reviewer")
    await login_as("admin")
    added = await client.post(
        f"/api/projects/{project_id}/members",
        json={"user_id": reviewer["id"], "role_in_project": "reviewer"},
    )
    assert added.status_code in (200, 201, 409), added.text
    await login_as("reviewer", username="test-reviewer")

    denied = await client.patch(f"/api/projects/{project_id}", json={"stage": "archived"})
    assert denied.status_code == 403
    assert denied.json()["code"] == "AUTH_FORBIDDEN"

    # 数据范围本身是放行的：能读项目，只是改不了
    assert (await client.get(f"/api/projects/{project_id}")).status_code == 200


async def test_analysis_switches_defaults_update_and_invalid_combination(client):
    created = await client.post(
        "/api/projects",
        json={"name": "分析开关默认值", "industry": "lighting", "group_name": "初始分组"},
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["model_judgement_enabled"] is True
    assert body["rule_analysis_enabled"] is True
    assert body["knowledge_recall_enabled"] is True

    rejected = await client.post(
        "/api/projects",
        json={"name": "非法分析组合", "rule_analysis_enabled": False},
    )
    assert rejected.status_code == 422
    assert "规则分析" in rejected.text and "模型" in rejected.text

    project_id = body["id"]
    updated = await client.patch(
        f"/api/projects/{project_id}",
        json={
            "industry": "it_equipment",
            "group_name": "  集团采购评审  ",
            "rule_analysis_enabled": False,
            "model_judgement_enabled": False,
            "knowledge_recall_enabled": False,
        },
    )
    assert updated.status_code == 200, updated.text
    saved = updated.json()
    assert saved["industry"] == "it_equipment"
    assert saved["group_name"] == "集团采购评审"
    assert saved["rule_analysis_enabled"] is False
    assert saved["model_judgement_enabled"] is False
    assert saved["knowledge_recall_enabled"] is False

    invalid = await client.patch(
        f"/api/projects/{project_id}", json={"model_judgement_enabled": True}
    )
    assert invalid.status_code == 422
    unchanged = (await client.get(f"/api/projects/{project_id}")).json()
    assert unchanged["rule_analysis_enabled"] is False
    assert unchanged["model_judgement_enabled"] is False

    factory = db.session_factory()
    async with factory() as session:
        entry = (
            await session.execute(
                select(AuditLog)
                .where(AuditLog.action == "project.update", AuditLog.object_id == project_id)
                .order_by(AuditLog.at.desc())
            )
        ).scalars().first()
        assert entry is not None
        assert entry.before["industry"] == "lighting"
        assert entry.before["group_name"] == "初始分组"
        assert entry.before["rule_analysis_enabled"] is True
        assert entry.after["industry"] == "it_equipment"
        assert entry.after["group_name"] == "集团采购评审"
        assert entry.after["rule_analysis_enabled"] is False
        assert entry.after["model_judgement_enabled"] is False
        assert entry.after["knowledge_recall_enabled"] is False
