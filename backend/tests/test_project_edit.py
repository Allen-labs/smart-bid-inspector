"""项目与材料的增删改：改名、归档、改材料标题与归属、删除，以及同一份材料只取最新一版。

这些动作都是用户实际会做的：填错名字要改、传错文件要删、甲方发了答疑版要重新上传一版。
接口本来就有，这里把它们锁进测试，免得以后改坏。
"""

from __future__ import annotations

import io

from app.inspection.engine import _latest_versions
from app.models import Document


def _doc(
    role: str, title: str, version: int, bidder_id: str | None = None, created: int = 0, file_name: str | None = None
) -> Document:
    from datetime import UTC, datetime, timedelta

    return Document(
        id=f"{role}-{title}-{version}-{bidder_id or 'none'}-{created}",
        project_id="p",
        bidder_id=bidder_id,
        role=role,
        title=title,
        file_name=file_name or f"{title}.txt",
        storage_path="x",
        sha256="0" * 64,
        mime="text/plain",
        version=version,
        created_at=datetime(2026, 1, 1, tzinfo=UTC) + timedelta(minutes=created),
    )


def test_latest_versions_keeps_only_newest_per_material():
    """同一角色、同一投标人、同一标题的多版只留最新一版；不同材料各自保留。"""
    documents = [
        _doc("tender", "招标文件", 1),
        _doc("tender", "招标文件", 2, created=10),
        _doc("tender", "招标文件", 3, created=5),
        _doc("tender", "采购需求", 1),
        _doc("bid", "技术标", 1, bidder_id="a"),
        _doc("bid", "技术标", 1, bidder_id="b"),
        # 同一标题、但文件名不同的两份（没传标题时后端会填默认名）：各自保留，不当作同一份的两版
        _doc("evaluation", "评标资料", 1, file_name="评分汇总.xlsx"),
        _doc("evaluation", "评标资料", 1, file_name="专家打分表.xlsx"),
    ]
    kept = _latest_versions(documents)
    titles = sorted((item.role, item.title, item.version, item.bidder_id or "") for item in kept)
    # 排序后按角色、标题、版本比对；评标资料两份标题相同、文件名不同，各保留一份
    assert titles == [
        ("bid", "技术标", 1, "a"),
        ("bid", "技术标", 1, "b"),
        ("evaluation", "评标资料", 1, ""),
        ("evaluation", "评标资料", 1, ""),
        ("tender", "招标文件", 3, ""),  # 版本号最高的一版，不看上传时间先后
        ("tender", "采购需求", 1, ""),
    ]


async def _new_project(client, name: str = "接口验证项目") -> dict:
    response = await client.post(
        "/api/projects", json={"name": name, "procurement_mode": "公开招标", "jurisdiction": "gov"}
    )
    assert response.status_code == 201, response.text
    return response.json()


async def test_project_rename_archive_and_delete(client):
    project = await _new_project(client, "改名前")
    project_id = project["id"]

    renamed = await client.patch(
        f"/api/projects/{project_id}",
        json={"name": "改名后", "procurement_mode": "竞争性磋商", "jurisdiction": "common"},
    )
    assert renamed.status_code == 200, renamed.text
    body = renamed.json()
    assert body["name"] == "改名后"
    assert body["procurement_mode"] == "竞争性磋商"
    assert body["jurisdiction"] == "common"

    archived = await client.patch(f"/api/projects/{project_id}", json={"archived": True})
    assert archived.status_code == 200
    assert archived.json()["archived_at"]
    # 归档后不再接受普通修改
    blocked = await client.patch(f"/api/projects/{project_id}", json={"name": "归档后改名"})
    assert blocked.status_code == 409
    restored = await client.patch(f"/api/projects/{project_id}", json={"archived": False})
    assert restored.status_code == 200
    assert restored.json()["archived_at"] is None

    removed = await client.delete(f"/api/projects/{project_id}")
    assert removed.status_code == 204
    assert (await client.get(f"/api/projects/{project_id}")).status_code == 404


async def test_document_title_and_bidder_can_be_edited(client):
    project = (await _new_project(client, "材料改名")).get("id")
    upload = await client.post(
        f"/api/projects/{project}/documents",
        data={"role": "tender", "title": "招标文件", "version": "1"},
        files={"file": ("a.txt", io.BytesIO(b"first version"), "text/plain")},
    )
    assert upload.status_code == 201, upload.text
    document_id = upload.json()["id"]

    renamed = await client.patch(
        f"/api/projects/{project}/documents/{document_id}", json={"title": "招标文件（答疑版）"}
    )
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["title"] == "招标文件（答疑版）"
    # 改过之后解析状态回落，下一次分析会重新读
    assert renamed.json()["parse_status"] == "pending"

    # 招标资料不属于某一家：指定投标人要被拒
    rejected = await client.patch(f"/api/projects/{project}/documents/{document_id}", json={"bidder_id": "x"})
    assert rejected.status_code == 422

    removed = await client.delete(f"/api/projects/{project}/documents/{document_id}")
    assert removed.status_code == 204
    remaining = (await client.get(f"/api/projects/{project}/documents")).json()
    assert remaining["total"] == 0

    await client.delete(f"/api/projects/{project}")


async def test_new_version_is_kept_next_to_the_old_one(client):
    """以新版本上传同一份材料：两版都在库里，分析只读最新一版（由 _latest_versions 保证）。"""
    project = (await _new_project(client, "材料换版")).get("id")
    for version, payload in ((1, b"version one"), (2, b"version two")):
        response = await client.post(
            f"/api/projects/{project}/documents",
            data={"role": "tender", "title": "招标文件", "version": str(version)},
            files={"file": ("a.txt", io.BytesIO(payload), "text/plain")},
        )
        assert response.status_code == 201, response.text
        assert response.json()["version"] == version

    listed = (await client.get(f"/api/projects/{project}/documents")).json()
    assert listed["total"] == 2
    assert sorted(item["version"] for item in listed["items"]) == [1, 2]
    await client.delete(f"/api/projects/{project}")


async def test_batch_bidder_creation_dedupes_by_name(client):
    """整文件夹拖入走的批量建档：同名不重复建，已存在的原样返回；请求体字段名是 bidders。"""
    project = (await _new_project(client, "批量建档")).get("id")

    first = await client.post(
        f"/api/projects/{project}/bidders/batch",
        json={"bidders": [{"name": "甲公司"}, {"name": "乙公司"}, {"name": "甲公司"}]},
    )
    assert first.status_code == 201, first.text
    body = first.json()
    assert [item["name"] for item in body["created"]] == ["甲公司", "乙公司"]
    assert body["existing"] == []

    again = await client.post(
        f"/api/projects/{project}/bidders/batch",
        json={"bidders": [{"name": "甲公司"}, {"name": "丙公司"}]},
    )
    assert again.status_code == 201
    body = again.json()
    assert [item["name"] for item in body["created"]] == ["丙公司"]
    assert [item["name"] for item in body["existing"]] == ["甲公司"]

    listed = (await client.get(f"/api/projects/{project}/bidders")).json()
    assert sorted(item["name"] for item in listed["items"]) == ["丙公司", "乙公司", "甲公司"]

    # 空批次要被拒，不能静默返回空（项目还在的时候请求）
    empty = await client.post(f"/api/projects/{project}/bidders/batch", json={"bidders": []})
    assert empty.status_code == 422

    await client.delete(f"/api/projects/{project}")
