"""项目、投标人、材料：招标资料与每家投标文件分开管理。"""

from __future__ import annotations

import os
from pathlib import Path

import pymupdf


def _pdf(text: str) -> bytes:
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), text)
    data = doc.tobytes()
    doc.close()
    return data


async def test_materials_are_separated_by_role_and_bidder(client):
    # 建项目
    created = await client.post("/api/projects", json={"name": "2026 年路灯养护项目", "jurisdiction": "gov"})
    assert created.status_code == 201
    project = created.json()
    project_id = project["id"]
    assert project["bidder_count"] == 0 and project["document_count"] == 0

    # 建投标人档案
    created = await client.post(f"/api/projects/{project_id}/bidders", json={"name": "甲公司"})
    assert created.status_code == 201
    bidder_id = created.json()["id"]

    bid_pdf = _pdf("甲公司投标文件")
    # 投标文件不指定投标人：拒绝，并说明下一步
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("a.pdf", bid_pdf, "application/pdf")},
        data={"role": "bid"},
    )
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"

    # 投标文件挂到甲公司名下
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("a.pdf", bid_pdf, "application/pdf")},
        data={"role": "bid", "bidder_id": bidder_id, "title": "技术标"},
    )
    assert response.status_code == 201
    bid_doc = response.json()
    assert bid_doc["page_count"] == 1 and bid_doc["bidder_name"] == "甲公司" and bid_doc["title"] == "技术标"

    # 同一个文件再传一次：按内容哈希去重，返回已有记录
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("a-副本.pdf", bid_pdf, "application/pdf")},
        data={"role": "bid", "bidder_id": bidder_id},
    )
    assert response.status_code == 200
    assert response.json()["id"] == bid_doc["id"]

    # 招标资料单独上传
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("招标文件.pdf", _pdf("招标文件"), "application/pdf")},
        data={"role": "tender", "title": "招标文件"},
    )
    assert response.status_code == 201

    tender_docs = (await client.get(f"/api/projects/{project_id}/documents", params={"role": "tender"})).json()
    bid_docs = (await client.get(f"/api/projects/{project_id}/documents", params={"role": "bid"})).json()
    assert tender_docs["total"] == 1 and tender_docs["items"][0]["bidder_id"] is None
    assert bid_docs["total"] == 1 and bid_docs["items"][0]["bidder_id"] == bidder_id

    # 名下还有文件的投标人不能删
    response = await client.delete(f"/api/bidders/{bidder_id}")
    assert response.status_code == 409
    assert response.json()["code"] == "SYS_CONFLICT"

    # 项目统计随材料变化
    rows = (await client.get("/api/projects")).json()["items"]
    row = next(item for item in rows if item["id"] == project_id)
    assert row["document_count"] == 2 and row["bidder_count"] == 1


async def test_unsupported_format_is_rejected_with_error_code(client):
    project_id = (await client.post("/api/projects", json={"name": "测试"})).json()["id"]
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("a.exe", b"MZ", "application/octet-stream")},
        data={"role": "tender"},
    )
    assert response.status_code == 400
    assert response.json()["code"] == "PARSE_UNSUPPORTED_FORMAT"


async def test_unknown_id_returns_structured_error(client):
    response = await client.get("/api/projects/no-such-id")
    assert response.status_code == 404
    body = response.json()
    assert body["code"] == "SYS_NOT_FOUND" and body["retryable"] is False


async def test_deleting_project_removes_materials_and_files(client):
    project_id = (await client.post("/api/projects", json={"name": "待删除项目"})).json()["id"]
    bidder_id = (await client.post(f"/api/projects/{project_id}/bidders", json={"name": "乙公司"})).json()["id"]
    response = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("b.pdf", _pdf("乙公司投标文件"), "application/pdf")},
        data={"role": "bid", "bidder_id": bidder_id},
    )
    assert response.status_code == 201
    # 接口不暴露服务器上的文件路径，这里按存储规则找到它：data/uploads/<项目>/…
    project_dir = Path(os.environ["INSPECTOR_DATA_DIR"]) / "uploads" / project_id
    assert any(project_dir.rglob("*.pdf"))

    response = await client.delete(f"/api/projects/{project_id}")
    assert response.status_code == 204

    assert (await client.get(f"/api/projects/{project_id}")).status_code == 404
    assert (await client.get(f"/api/projects/{project_id}/bidders")).status_code == 404
    assert not project_dir.exists(), "项目删除后，上传的文件也要一起清掉"
