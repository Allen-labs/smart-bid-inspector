"""外部数据适配器与人工核验：配置、离线快照、模式语义、核验任务与存证、单家投标可发起。"""

from __future__ import annotations

import asyncio
import io
import json
import os
import shutil
from pathlib import Path

import pytest
from docx import Document as Docx
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api import bidders, documents, inspections, projects
from app.api import providers as providers_api
from app.core.config import CONFIG_DIR
from app.core.errors import install_handlers
from app.main import prepare_database
from app.providers import registry

DATA_DIR = Path(os.environ["INSPECTOR_DATA_DIR"])
OFFICIAL_LINKS = {"https://www.gsxt.gov.cn/", "https://wenshu.court.gov.cn/", "https://www.ccgp-shanghai.gov.cn/"}
CSV_SNAPSHOT = "企业名称,法定代表人,股东\n甲公司,张三,李四\n乙公司,王五,赵六\n".encode()


@pytest.fixture
def config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """把数据源配置指到临时文件：测试改配置不会动工程里的 config/providers.yaml。"""
    target = tmp_path / "providers.yaml"
    shutil.copyfile(CONFIG_DIR / "providers.yaml", target)
    monkeypatch.setenv("INSPECTOR_PROVIDERS_CONFIG", str(target))
    registry.reset_state()
    yield target
    registry.reset_state()


@pytest.fixture
async def api():
    """测试用的应用：只挂需要的路由。

    main.py 由负责人统一挂载数据源路由；这里自己搭一个，不带前端的兜底路由，
    免得测试结果随 main.py 的挂载顺序变化。
    """
    await prepare_database()
    test_app = FastAPI()
    install_handlers(test_app)
    for router in (projects.router, bidders.router, documents.router, inspections.router, providers_api.router):
        test_app.include_router(router, prefix="/api")
    async with AsyncClient(transport=ASGITransport(app=test_app), base_url="http://test") as client:
        yield client


def _docx(text: str) -> bytes:
    doc = Docx()
    doc.add_paragraph(f"{text} 投标文件")
    doc.add_paragraph("本方案由我司独立编制，施工组织安排与工期计划各不相同。")
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


async def _project(client, name: str) -> str:
    response = await client.post("/api/projects", json={"name": name, "jurisdiction": "gov"})
    assert response.status_code == 201
    return response.json()["id"]


async def _bidder_with_file(client, project_id: str, name: str) -> None:
    bidder = await client.post(f"/api/projects/{project_id}/bidders", json={"name": name})
    assert bidder.status_code == 201
    uploaded = await client.post(
        f"/api/projects/{project_id}/documents",
        files={
            "file": (
                f"{name}.docx",
                _docx(name),
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            )
        },
        data={"role": "bid", "bidder_id": bidder.json()["id"], "title": "技术标"},
    )
    assert uploaded.status_code == 201, uploaded.text


async def _run_mid(client, project_id: str) -> dict:
    """发起一次标中运行并等它跑完，返回运行详情。"""
    started = await client.post(f"/api/projects/{project_id}/runs", json={"stage": "mid"})
    assert started.status_code == 201, started.text
    run_id = started.json()["id"]
    detail: dict = {}
    for _ in range(300):
        detail = (await client.get(f"/api/runs/{run_id}")).json()
        if detail["status"] in {"succeeded", "failed"}:
            break
        await asyncio.sleep(0.1)
    assert detail["status"] == "succeeded", detail.get("error")
    return detail


# ---------- 预置配置 ----------


def test_shipped_config_presets_the_five_sources():
    configs = {config.name: config for config in registry.load_providers(CONFIG_DIR / "providers.yaml")}
    assert set(configs) == {"gsxt", "bocha", "manual", "snapshot", "mock"}
    assert configs["gsxt"].mode == "off" and configs["bocha"].mode == "off"
    assert configs["manual"].mode == "manual" and configs["manual"].enabled
    assert configs["snapshot"].mode == "snapshot" and configs["snapshot"].enabled
    assert configs["mock"].mode == "mock" and configs["mock"].enabled
    assert set(registry.official_sources().values()) == OFFICIAL_LINKS


async def test_provider_list_and_update_write_back_yaml(api, config_file: Path):
    listed = (await api.get("/api/providers")).json()
    assert [item["name"] for item in listed] == ["gsxt", "bocha", "manual", "snapshot", "mock"]
    assert set(listed[0]) == {
        "name",
        "label",
        "kind",
        "kind_label",
        "fallback",
        "mode",
        "enabled",
        "rate_limit_rpm",
        "cache_ttl_s",
        "description",
        "last_error",
        "snapshot_count",
    }
    assert listed[0]["snapshot_count"] == 0 and listed[0]["last_error"] is None
    assert listed[0]["label"] == "企业工商信息" and listed[0]["kind_label"] == "企业信息"

    updated = await api.put(
        "/api/providers/gsxt",
        json={"mode": "snapshot", "enabled": True, "rate_limit_rpm": 15, "cache_ttl_s": 120},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert (body["mode"], body["enabled"], body["rate_limit_rpm"], body["cache_ttl_s"]) == ("snapshot", True, 15, 120)
    text = config_file.read_text(encoding="utf-8")
    assert "mode: snapshot" in text and "rate_limit_rpm: 15" in text and "cache_ttl_s: 120" in text
    assert registry.get_provider("gsxt").mode == "snapshot"  # 重新读文件也是新值

    assert (await api.put("/api/providers/nope", json={"mode": "off"})).status_code == 404
    bad = await api.put("/api/providers/gsxt", json={"mode": "crawl"})
    assert bad.status_code == 422 and bad.json()["code"] == "SYS_INVALID_INPUT"


# ---------- 模式语义 ----------


async def test_live_mode_is_unavailable_and_last_error_is_written(api, config_file: Path):
    await api.put("/api/providers/gsxt", json={"mode": "live", "enabled": True})
    fact = registry.query_fact("gsxt", "甲公司")

    assert "未接入实时接口" in fact.payload["error"]  # 第一版不抓取任何网站
    assert fact.payload["degraded_from"] == "live"
    assert fact.mode == "manual"  # 按 fallback 降级到人工核验
    assert fact.payload["items"] and all(item["official_source"] in OFFICIAL_LINKS for item in fact.payload["items"])

    listed = {item["name"]: item for item in (await api.get("/api/providers")).json()}
    assert "未接入实时接口" in listed["gsxt"]["last_error"]
    assert "未接入实时接口" in config_file.read_text(encoding="utf-8")

    # 不给降级：模式仍是 live，事实里只有“未接入实时接口”
    await api.put("/api/providers/gsxt", json={"fallback": ""})
    fact = registry.query_fact("gsxt", "甲公司")
    assert fact.mode == "live" and "未接入实时接口" in fact.payload["error"]


def test_off_mode_marks_unverified(config_file: Path):
    fact = registry.query_fact("gsxt", "甲公司")  # 预置：停用且 off
    assert fact.mode == "off" and fact.payload["status"] == "未核"


def test_mock_mode_marks_every_record_as_demo(config_file: Path):
    fact = registry.query_fact("mock", "甲公司")
    assert fact.mode == "mock" and fact.payload["demo"] is True
    assert fact.payload["notice"] == registry.MOCK_NOTICE

    registry.update_provider("bocha", mode="mock", enabled=True)
    fact = registry.query_fact("bocha", "甲公司")
    assert fact.payload["results"] and all(item["notice"] == registry.MOCK_NOTICE for item in fact.payload["results"])


# ---------- 离线快照 ----------


async def test_snapshot_import_then_lookup(api, config_file: Path):
    created = await api.post(
        "/api/providers/snapshot/snapshots",
        files={"file": ("gsxt.csv", CSV_SNAPSHOT, "text/csv")},
        data={"snapshot_date": "2026-11-01"},
    )
    assert created.status_code == 201 and created.json()["count"] == 2
    assert (DATA_DIR / "snapshots" / "snapshot" / "2026-11-01.json").is_file()

    payload = json.dumps({"records": [{"subject": "丙公司", "legal_person": "孙七"}]}, ensure_ascii=False).encode()
    created = await api.post(
        "/api/providers/snapshot/snapshots",
        files={"file": ("gsxt.json", payload, "application/json")},
        data={"snapshot_date": "2026-12-01"},
    )
    assert created.status_code == 201 and created.json()["count"] == 1

    listed = (await api.get("/api/providers/snapshot/snapshots")).json()
    assert [item["snapshot_date"] for item in listed] == ["2026-12-01", "2026-11-01"]  # 新的在前
    assert [item["count"] for item in listed] == [1, 2]
    providers = {item["name"]: item for item in (await api.get("/api/providers")).json()}
    assert providers["snapshot"]["snapshot_count"] == 2

    fact = registry.query_fact("snapshot", "丙公司")  # 不指定日期取最新一份
    assert fact.mode == "snapshot" and fact.snapshot_date == "2026-12-01"
    assert fact.payload["record"]["legal_person"] == "孙七" and len(fact.raw_hash) == 64

    fact = registry.query_fact("snapshot", "甲公司", snapshot_date="2026-11-01")
    assert fact.payload["record"]["法定代表人"] == "张三"

    fact = registry.query_fact("snapshot", "丁公司")  # 快照里没有这个主体：降级到人工核验
    assert fact.mode == "manual" and fact.payload["degraded_from"] == "snapshot"
    assert "丁公司" in fact.payload["error"]

    assert (
        await api.post(
            "/api/providers/snapshot/snapshots",
            files={"file": ("a.txt", b"x", "text/plain")},
            data={"snapshot_date": "2026-12-01"},
        )
    ).status_code == 422
    assert (
        await api.post(
            "/api/providers/snapshot/snapshots",
            files={"file": ("a.csv", CSV_SNAPSHOT, "text/csv")},
            data={"snapshot_date": "2026-13-01"},
        )
    ).status_code == 422
    assert (
        await api.post(
            "/api/providers/nope/snapshots",
            files={"file": ("a.csv", CSV_SNAPSHOT, "text/csv")},
            data={"snapshot_date": "2026-12-01"},
        )
    ).status_code == 404


# ---------- 人工核验任务与存证 ----------


async def test_verification_task_create_update_and_evidence_file(api, config_file: Path):
    project_id = await _project(api, "核验项目")
    assert (await api.get(f"/api/projects/{project_id}/verifications")).json() == {"items": [], "total": 0}

    created = await api.post(
        f"/api/projects/{project_id}/verifications",
        json={"subject": "甲公司", "item": "单位负责人是否同一人", "official_source": "https://www.gsxt.gov.cn/"},
    )
    assert created.status_code == 201
    task = created.json()
    # 核验任务后来加了受阻原因与协助请求两个字段，这里只断言必需字段都在
    assert {
        "id",
        "project_id",
        "subject",
        "item",
        "official_source",
        "status",
        "verifier",
        "verified_at",
        "evidence_name",
        "conclusion",
        "created_at",
    } <= set(task)
    assert task["status"] == "pending" and task["verifier"] is None and task["verified_at"] is None

    refused = await api.post(
        f"/api/projects/{project_id}/verifications",
        json={"subject": "甲公司", "item": "股东或最终受益人是否交叉", "official_source": "国家企业信用信息公示系统"},
    )
    assert refused.status_code == 422  # 入口必须是链接

    evidence = b"\x89PNG\r\n\x1a\n fake screenshot"
    updated = await api.put(
        f"/api/verifications/{task['id']}",
        files={"evidence": ("截图.png", evidence, "image/png")},
        data={"status": "verified", "conclusion": "两家单位负责人为同一人", "verifier": "王工"},
    )
    assert updated.status_code == 200
    body = updated.json()
    assert body["status"] == "verified" and body["verifier"] == "王工"
    assert body["conclusion"] == "两家单位负责人为同一人"
    assert body["evidence_name"] == "截图.png" and body["verified_at"] is not None
    stored = DATA_DIR / "verifications" / task["id"] / "截图.png"
    assert stored.read_bytes() == evidence

    again = await api.put(
        f"/api/verifications/{task['id']}",
        files={"evidence": ("截图.png", b"second", "image/png")},
        data={"status": "unable", "conclusion": "官方入口查不到"},
    )
    assert again.json()["evidence_name"] == "截图-1.png"  # 同名不覆盖
    assert (DATA_DIR / "verifications" / task["id"] / "截图-1.png").read_bytes() == b"second"

    listed = (await api.get(f"/api/projects/{project_id}/verifications")).json()
    assert listed["total"] == 1 and listed["items"][0]["id"] == task["id"]

    assert (await api.put(f"/api/verifications/{task['id']}", data={"status": "done"})).status_code == 422
    assert (await api.put("/api/verifications/deadbeef", data={"status": "verified"})).status_code == 404


# ---------- 标中运行后自动生成核验任务 ----------


async def test_mid_run_generates_tasks_and_rerun_does_not_duplicate(api, config_file: Path):
    project_id = await _project(api, "标中项目")
    for name in ("甲公司", "乙公司"):
        await _bidder_with_file(api, project_id, name)

    detail = await _run_mid(api, project_id)
    tasks = (await api.get(f"/api/projects/{project_id}/verifications")).json()
    assert tasks["total"] == 6  # 两家 × 3 条
    assert {item["subject"] for item in tasks["items"]} == {"甲公司", "乙公司"}
    assert {item["item"] for item in tasks["items"]} == {
        "单位负责人是否同一人",
        "股东或最终受益人是否交叉",
        "历史是否共同参投",
    }
    assert {item["official_source"] for item in tasks["items"]} <= OFFICIAL_LINKS
    assert all(item["status"] == "pending" for item in tasks["items"])
    assert detail["summary"]["verification_tasks"] == 6

    second = await _run_mid(api, project_id)
    assert second["summary"]["verification_tasks"] == 0
    assert (await api.get(f"/api/projects/{project_id}/verifications")).json()["total"] == 6


async def test_single_bidder_run_is_allowed_and_only_extracts(api, config_file: Path):
    project_id = await _project(api, "单家项目")
    await _bidder_with_file(api, project_id, "甲公司")

    detail = await _run_mid(api, project_id)
    assert detail["summary"]["rating"] == "暂无法评级"  # 只做信息提取，不做跨主体判断
    assert (await api.get(f"/api/projects/{project_id}/verifications")).json()["total"] == 3

    empty_id = await _project(api, "没有投标文件的项目")
    refused = await api.post(f"/api/projects/{empty_id}/runs", json={"stage": "mid"})
    assert refused.status_code == 422
    assert refused.json()["message"] == "至少需要一份投标文件；只有一家时只做信息提取，不做跨主体判断"
