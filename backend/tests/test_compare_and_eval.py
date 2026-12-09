"""并排比对与评测接口。"""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FILES = REPO / "testdata" / "files"


async def _upload(client, project_id: str, name: str, bidder_id: str) -> None:
    with (FILES / name).open("rb") as handle:
        response = await client.post(
            f"/api/projects/{project_id}/documents",
            files={"file": (name, handle)},
            data={"role": "bid", "title": "技术标", "bidder_id": bidder_id},
        )
    assert response.status_code in (200, 201)


async def test_compare_aligns_two_bidders(client):
    project = (await client.post("/api/projects", json={"name": "比对测试"})).json()
    a = (await client.post(f"/api/projects/{project['id']}/bidders", json={"name": "甲公司"})).json()
    b = (await client.post(f"/api/projects/{project['id']}/bidders", json={"name": "乙公司"})).json()
    await _upload(client, project["id"], "bid_A.docx", a["id"])
    await _upload(client, project["id"], "bid_B.docx", b["id"])

    response = await client.get(f"/api/projects/{project['id']}/compare", params={"bidders": f"{a['id']},{b['id']}"})
    assert response.status_code == 200
    body = response.json()
    assert [item["name"] for item in body["bidders"]] == ["甲公司", "乙公司"]
    assert body["total"] > 0
    top = body["rows"][0]
    assert top["similarity"] >= 0.85
    assert top["a"]["text"] and top["b"]["text"] and top["a"]["page_no"] >= 1

    assert (await client.get(f"/api/projects/{project['id']}/compare", params={"bidders": a["id"]})).status_code == 422

