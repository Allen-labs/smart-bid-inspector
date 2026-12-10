"""需要登录的系统状态接口：给设置页的“系统状态”用，带版本与各项检查。"""

from __future__ import annotations


async def test_system_status_reports_checks(client):
    response = await client.get("/api/system/status")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] in {"ok", "degraded", "down"}
    assert {"database", "pgvector", "disk", "llm", "embedding", "ocr"} <= set(body["checks"])
    assert body["version"]
    assert body["started_at"]
