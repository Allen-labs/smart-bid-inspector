"""外部数据接口：核验源、一键核验、凭据、刷新计划、联网策略、待补充事项、通知。

只走 HTTP：业务规则由 app/external/* 保证，这里验证路由已暴露、字段能对上前端契约。
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid

from app.core import db
from app.external import notifications as notification_service


async def _project(client, label: str = "核验") -> str:
    response = await client.post(
        "/api/projects", json={"name": f"{label}-{uuid.uuid4().hex[:8]}", "jurisdiction": "gov"}
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _bidder(client, project_id: str, name: str = "甲公司") -> str:
    response = await client.post(f"/api/projects/{project_id}/bidders", json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


async def _start_job(
    client,
    project_id: str,
    bidder_ids: list[str] | None = None,
    verifier_ids: list[str] | None = None,
) -> str:
    response = await client.post(
        "/api/verifications",
        json={"project_id": project_id, "bidder_ids": bidder_ids, "verifier_ids": verifier_ids},
    )
    assert response.status_code == 202, response.text
    assert response.json()["job_id"]
    return response.json()["job_id"]


async def _wait_job(client, job_id: str, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    detail: dict = {}
    while time.monotonic() < deadline:
        response = await client.get(f"/api/jobs/{job_id}")
        assert response.status_code == 200, response.text
        detail = response.json()
        if detail["status"] in {"succeeded", "failed"}:
            return detail
        await asyncio.sleep(0.05)
    raise AssertionError(f"核验任务迟迟没有结束：{detail}")


async def test_verifier_list_and_update(client):
    listed = await client.get("/api/verifiers")
    assert listed.status_code == 200, listed.text
    rows = listed.json()
    assert isinstance(rows, list) and len(rows) >= 5
    by_id = {row["id"]: row for row in rows}
    assert {"qcc-open", "manual-review", "regulation-library"}.issubset(by_id)

    qcc = by_id["qcc-open"]
    assert qcc["access"] == "api" and qcc["has_official_api"] is True
    assert qcc["mode"] == "off" and qcc["kind_label"]
    assert qcc["column_map"]  # 配置里的字段映射原样带出
    assert by_id["tianyancha-open"]["has_credential"] is False  # 测试不建这家的凭据

    # 改运行配置：停用、改刷新间隔；再恢复，免得影响别的用例
    updated = await client.put(
        "/api/verifiers/manual-review",
        json={"enabled": False, "mode": "manual", "refresh_interval_days": 14},
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["enabled"] is False and body["refresh_interval_days"] == 14
    assert body["updated_by"] and body["updated_at"]

    restored = await client.put(
        "/api/verifiers/manual-review",
        json={"enabled": True, "mode": "manual", "refresh_interval_days": 30},
    )
    assert restored.status_code == 200 and restored.json()["enabled"] is True

    # 硬约束：官方没有接口的核验源不能设成实时接口；未知模式 422；未知核验源 404
    forbidden_mode = await client.put("/api/verifiers/manual-review", json={"mode": "live"})
    assert forbidden_mode.status_code == 422
    assert forbidden_mode.json()["code"] == "SYS_INVALID_INPUT"
    bad_mode = await client.put("/api/verifiers/qcc-open", json={"mode": "bogus"})
    assert bad_mode.status_code == 422
    assert (await client.put("/api/verifiers/not-exist", json={"enabled": True})).status_code == 404


async def test_verifier_dry_run_does_not_persist(client):
    response = await client.post("/api/verifiers/manual-review/dry-run", params={"subject": "演练主体"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["level"] == "manual"
    assert body["message"]
    assert body["facts"]["task_id"] is None  # 演练不派人工任务
    assert body["queried_at"] and body["data_as_of"] is None
    assert (await client.post("/api/verifiers/not-exist/dry-run", params={"subject": "x"})).status_code == 404


async def test_verifier_snapshot_import_and_list(client):
    payload = {"records": [{"企业名称": "甲公司", "法定代表人": "张三"}]}
    imported = await client.post(
        "/api/verifiers/qcc-open/snapshots",
        files={"file": ("snap.json", json.dumps(payload, ensure_ascii=False).encode("utf-8"), "application/json")},
        data={"snapshot_date": "2026-01-01"},
    )
    assert imported.status_code == 201, imported.text
    assert imported.json()["snapshot_date"] == "2026-01-01"
    assert imported.json()["count"] == 1

    listed = await client.get("/api/verifiers/qcc-open/snapshots")
    assert listed.status_code == 200
    assert any(item["snapshot_date"] == "2026-01-01" and item["count"] == 1 for item in listed.json())
    bad_date = await client.post(
        "/api/verifiers/qcc-open/snapshots",
        files={"file": ("snap.json", b"[]", "application/json")},
        data={"snapshot_date": "2026-13-01"},
    )
    assert bad_date.status_code == 422


async def test_one_click_verification_builds_job_and_reports_progress(client):
    project_id = await _project(client, "一键核验")
    bidder_id = await _bidder(client, project_id, "甲公司")
    job_id = await _start_job(client, project_id, [bidder_id], ["manual-review"])

    detail = await _wait_job(client, job_id)
    assert detail["status"] == "succeeded", detail.get("error")
    assert detail["project_id"] == project_id
    assert detail["total"] == 1 and detail["done"] == 1
    assert detail["dry_run"] is False

    result = detail["results"][0]
    assert result["bidder_id"] == bidder_id
    assert result["verifier_id"] == "manual-review"
    assert result["level"] == "manual"
    assert result["assistance_id"]
    assert result["job_id"] == job_id

    facts = await client.get(f"/api/projects/{project_id}/external/facts")
    assert facts.status_code == 200, facts.text
    page = facts.json()
    assert page["total"] >= 1
    item = page["items"][0]
    assert item["bidder_id"] == bidder_id and item["bidder_name"] == "甲公司"
    assert item["verifier_name"] == "人工核验" and item["level_name"]
    assert item["assistance_id"] == result["assistance_id"]

    assert (await client.get("/api/jobs/not-exist")).status_code == 404


async def test_credentials_create_and_revoke_never_leak_secret(client):
    secret = f"unit-secret-{uuid.uuid4().hex}"
    created = await client.post(
        "/api/credentials", json={"verifier_id": "qcc-open", "label": "接口测试凭据", "secret": secret}
    )
    assert created.status_code == 201, created.text
    body = created.json()
    assert secret not in created.text
    assert "secret" not in body and "secret_enc" not in body
    assert body["masked"] and body["status"] == "active"
    assert body["verifier_name"] == "企查查开放平台（工商与关联）"
    credential_id = body["id"]

    listed = await client.get("/api/credentials")
    assert listed.status_code == 200
    assert secret not in listed.text
    row = next(item for item in listed.json() if item["id"] == credential_id)
    assert row["verifier_id"] == "qcc-open" and row["masked"]

    verifiers = {item["id"]: item for item in (await client.get("/api/verifiers")).json()}
    assert verifiers["qcc-open"]["has_credential"] is True

    revoked = await client.delete(f"/api/credentials/{credential_id}")
    assert revoked.status_code == 204
    after = next(item for item in (await client.get("/api/credentials")).json() if item["id"] == credential_id)
    assert after["status"] == "revoked" and after["revoked_at"]
    assert secret not in (await client.get("/api/credentials")).text

    assert (await client.delete("/api/credentials/not-exist")).status_code == 404
    too_short = await client.post(
        "/api/credentials", json={"verifier_id": "qcc-open", "label": "太短", "secret": "1"}
    )
    assert too_short.status_code == 422


async def test_network_policy_read_and_write(client):
    global_policy = await client.get("/api/network/policy")
    assert global_policy.status_code == 200, global_policy.text
    assert global_policy.json()["scope"] == "global"
    assert global_policy.json()["mode"] in {"offline", "restricted", "online"}
    assert "pending_approval" in global_policy.json()

    # 保持受限：不算放宽，直接生效，不产生待确认申请
    written = await client.put("/api/network/policy", json={"mode": "restricted", "note": "接口测试"})
    assert written.status_code == 200, written.text
    assert written.json()["mode"] == "restricted"
    assert written.json()["applied"] is True
    assert written.json()["pending_approval"] is None

    project_id = await _project(client, "联网策略")
    inherited = await client.get(f"/api/projects/{project_id}/network-policy")
    assert inherited.status_code == 200
    assert inherited.json()["scope"] == "project" and inherited.json()["project_id"] == project_id
    assert inherited.json()["mode"] == "restricted" and inherited.json()["inherited"] is True

    tightened = await client.put(f"/api/projects/{project_id}/network-policy", json={"mode": "offline"})
    assert tightened.status_code == 200, tightened.text
    assert tightened.json()["mode"] == "offline" and tightened.json()["inherited"] is False
    assert (await client.get(f"/api/projects/{project_id}/network-policy")).json()["mode"] == "offline"

    # offline -> restricted 是回到全局允许的范围内，不是相对项目当前值的违规放宽
    widened = await client.put(f"/api/projects/{project_id}/network-policy", json={"mode": "restricted"})
    assert widened.status_code == 200, widened.text
    assert widened.json()["mode"] == "restricted"

    # 项目不能比全局更宽；未知模式 422；未知项目 404
    too_wide = await client.put(f"/api/projects/{project_id}/network-policy", json={"mode": "online"})
    assert too_wide.status_code == 422
    bad_mode = await client.put("/api/network/policy", json={"mode": "opened"})
    assert bad_mode.status_code == 422
    assert (await client.get("/api/projects/not-exist/network-policy")).status_code == 404

    global_offline = await client.put("/api/network/policy", json={"mode": "offline"})
    assert global_offline.status_code == 200, global_offline.text
    exceeds_offline = await client.put(
        f"/api/projects/{project_id}/network-policy", json={"mode": "restricted"}
    )
    assert exceeds_offline.status_code == 422
    # 直接恢复夹具状态：offline -> restricted 的 API 放宽可能需要第二人审批，不能把全局离线留给后续用例。
    from app.external.models import GLOBAL_POLICY_ID, NET_RESTRICTED, NetworkPolicy

    factory = db.session_factory()
    async with factory() as session:
        policy = await session.get(NetworkPolicy, GLOBAL_POLICY_ID)
        policy.mode = NET_RESTRICTED
        await session.commit()


async def test_assistance_request_provide_and_resolve(client):
    project_id = await _project(client, "待补充事项")
    bidder_id = await _bidder(client, project_id, "乙公司")
    await _wait_job(client, await _start_job(client, project_id, [bidder_id], ["manual-review"]))

    board = await client.get("/api/assistance-requests", params={"status": "open", "project_id": project_id})
    assert board.status_code == 200, board.text
    assert board.json()["total"] >= 1
    row = board.json()["items"][0]
    assert row["kind"] == "assistance"
    assert row["reason_label"] and row["what_is_needed"] and row["alternatives"]
    assert row["verifier_name"] == "人工核验" and row["project_name"]
    assert bidder_id in row["subjects"] and row["impact"] >= 1

    credential = await client.post(
        "/api/credentials",
        json={"verifier_id": "qcc-open", "label": "协助用", "secret": f"assist-{uuid.uuid4().hex}"},
    )
    assert credential.status_code == 201, credential.text
    provided = await client.post(
        f"/api/assistance-requests/{row['id']}/provide",
        json={"credential_id": credential.json()["id"], "note": "已提供凭据"},
    )
    assert provided.status_code == 200, provided.text
    assert provided.json()["resolution"] == "已提供凭据"
    assert provided.json()["secret_ref"] == credential.json()["id"]
    assert provided.json()["assignee"]

    resolved = await client.post(
        f"/api/assistance-requests/{row['id']}/resolve", json={"action": "manual", "note": "转人工核验"}
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved" and resolved.json()["resolved_at"]
    assert resolved.json()["resolution"] == "转人工核验"

    bad_action = await client.post(
        f"/api/assistance-requests/{row['id']}/resolve", json={"action": "auto", "note": "不支持"}
    )
    assert bad_action.status_code == 422

    dismissed = await client.post(
        f"/api/assistance-requests/{row['id']}/dismiss", json={"note": "跳过并记为未核"}
    )
    assert dismissed.status_code == 200
    assert dismissed.json()["status"] == "dismissed"
    assert (await client.post("/api/assistance-requests/not-exist/dismiss", json={"note": "x"})).status_code == 404


async def test_notifications_list_and_mark_read(client):
    marker = uuid.uuid4().hex
    # 先把此前用例留下的未读全部标记已读：全量跑时未读可能积累到数百条，
    # 新发的这一条会被挤出分页。这个用例验证的是“列表与标记已读”，从干净的未读状态开始。
    assert (await client.post("/api/notifications/read", json={"all": True})).status_code == 200
    factory = db.session_factory()
    async with factory() as session:
        await notification_service.notify(
            "run.finished",
            {"title": f"测试通知 {marker}", "body": "用于接口测试", "link": f"/test/{marker}"},
        )
        await session.commit()

    # 按标题翻页找，找不到时给出可读的断言
    target = None
    for page in range(1, 6):
        listed = await client.get("/api/notifications", params={"unread_only": 1, "page": page, "page_size": 50})
        assert listed.status_code == 200, listed.text
        target = next((item for item in listed.json()["items"] if item["title"] == f"测试通知 {marker}"), None)
        if target is not None:
            break
    assert target is not None, "通知列表里找不到刚发出的那条"
    assert target["read_at"] is None
    assert target["event"] == "run.finished" and target["event_name"]
    assert target["link"] == f"/test/{marker}"

    marked = await client.post("/api/notifications/read", json={"ids": [target["id"]]})
    assert marked.status_code == 200 and marked.json()["updated"] >= 1
    after = await client.get("/api/notifications", params={"unread_only": 1, "page_size": 50})
    assert all(item["id"] != target["id"] for item in after.json()["items"])

    everything = await client.post("/api/notifications/read", json={"all": True})
    assert everything.status_code == 200
    assert (await client.get("/api/notifications", params={"unread_only": 1, "page_size": 50})).json()["total"] == 0

    channels = await client.get("/api/notifications/channels")
    assert channels.status_code == 200, channels.text
    rows = channels.json()
    in_app = next(item for item in rows if item["kind"] == "in_app")
    assert in_app["enabled"] is True and in_app["closable"] is False
    # 外部渠道预建好、默认停用：管理员只需填配置再打开，不必自己新建
    assert {item["kind"] for item in rows} >= {"in_app", "bot", "webhook", "email"}
    for kind in ("bot", "webhook", "email"):
        item = next(row for row in rows if row["kind"] == kind)
        assert item["enabled"] is False and item["closable"] is True

    # 配一个群机器人：密钥类字段只回掩码
    bot = next(item for item in rows if item["kind"] == "bot")
    saved = await client.put(
        f"/api/notifications/channels/{bot['id']}",
        json={"enabled": True, "config": {"provider": "feishu", "url": "https://open.feishu.cn/open-apis/bot/v2/hook/abcdef123456"}},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["enabled"] is True
    assert "abcdef123456" not in json.dumps(saved.json(), ensure_ascii=False)

    tested = await client.post("/api/notifications/test", json={"channel_id": in_app["id"]})
    assert tested.status_code == 200 and tested.json()["ok"] is True
    cannot_disable = await client.put(f"/api/notifications/channels/{in_app['id']}", json={"enabled": False})
    assert cannot_disable.status_code == 422
    assert (await client.post("/api/notifications/test", json={"channel_id": "not-exist"})).status_code == 404


async def test_refresh_plan_crud_and_manual_run(client):
    project_id = await _project(client, "刷新计划")
    await _bidder(client, project_id, "丙公司")

    created = await client.post(
        "/api/refresh-plans",
        json={"verifier_id": "manual-review", "project_id": project_id, "interval_days": 7, "enabled": True},
    )
    assert created.status_code == 201, created.text
    plan = created.json()
    assert plan["id"] and plan["verifier_name"] == "人工核验"
    assert plan["next_run_at"] and plan["scheduled"] is False  # 没有定时器，只是预计时间

    listed = await client.get("/api/refresh-plans")
    assert listed.status_code == 200
    found = next(item for item in listed.json() if item["id"] == plan["id"])
    assert found["project_id"] == project_id and found["project_name"]

    updated = await client.put(f"/api/refresh-plans/{plan['id']}", json={"interval_days": 3, "enabled": True})
    assert updated.status_code == 200
    assert updated.json()["interval_days"] == 3

    ran = await client.post(f"/api/refresh-plans/{plan['id']}/run")
    assert ran.status_code == 200, ran.text
    run = ran.json()
    assert run["status"] == "succeeded", run.get("error")
    assert run["stats"]["trigger"] == "manual"
    assert run["stats"]["projects"] >= 1 and run["stats"]["pairs"] >= 1
    assert run["finished_at"]

    runs = await client.get("/api/refresh-runs", params={"plan_id": plan["id"], "page": 1, "page_size": 20})
    assert runs.status_code == 200, runs.text
    assert runs.json()["total"] >= 1
    assert any(item["id"] == run["id"] for item in runs.json()["items"])

    disabled = await client.put(f"/api/refresh-plans/{plan['id']}", json={"enabled": False})
    assert disabled.status_code == 200
    assert disabled.json()["enabled"] is False and disabled.json()["next_run_at"] is None

    assert (await client.post("/api/refresh-plans/not-exist/run")).status_code == 404
    unknown_project = await client.post(
        "/api/refresh-plans",
        json={"verifier_id": "manual-review", "project_id": "not-exist", "interval_days": 7, "enabled": True},
    )
    assert unknown_project.status_code == 404
