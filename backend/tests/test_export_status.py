"""报告导出只对成功运行开放，所有格式都在生成文件之前执行同一门禁。"""

from __future__ import annotations

import json
from datetime import UTC, datetime

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from app.api import inspections
from app.api.utils import guard_run
from app.core import db
from app.core.errors import install_handlers
from app.inspection import report, report_pdf
from app.models import Project, Run

FORMATS = ("docx", "xlsx", "json", "pdf")


class _EmptyResult:
    def scalars(self):
        return self

    def all(self):
        return []

    def __iter__(self):
        return iter([])


class _Session:
    def __init__(self, project: Project) -> None:
        self.project = project

    async def get(self, model, item_id):
        return self.project if model is Project else None

    async def execute(self, statement):
        return _EmptyResult()


def _client(status: str) -> AsyncClient:
    project = Project(id=f"project-{status}", name=f"导出门禁-{status}", jurisdiction="gov", created_by="测试人")
    run = Run(
        id=f"run-{status}",
        project_id=project.id,
        stage="mid",
        status=status,
        mode="rule",
        summary={"rating": "未发现异常", "rating_reason": "测试运行。", "units": 0, "candidates": 0, "notes": []},
        finished_at=datetime.now(UTC) if status in {"succeeded", "failed", "cancelled"} else None,
    )
    app = FastAPI()
    install_handlers(app)
    app.include_router(inspections.router, prefix="/api")
    app.dependency_overrides[guard_run] = lambda: run

    async def session_override():
        yield _Session(project)

    app.dependency_overrides[db.get_session] = session_override
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.parametrize("status", ("queued", "running", "failed", "cancelled"))
async def test_every_export_format_returns_409_before_building_any_file(monkeypatch, status):
    def forbidden(*args, **kwargs):
        raise AssertionError("非成功运行不得调用任何报告生成器")

    monkeypatch.setattr(report, "build_json", forbidden)
    monkeypatch.setattr(report, "build_xlsx", forbidden)
    monkeypatch.setattr(report, "build_docx", forbidden)
    monkeypatch.setattr(report_pdf, "build_pdf", forbidden)

    async with _client(status) as client:
        for export_format in FORMATS:
            response = await client.get(f"/api/runs/run-{status}/report", params={"format": export_format})
            assert response.status_code == 409, (export_format, response.text)
            assert response.headers["content-type"].startswith("application/json")
            assert "content-disposition" not in response.headers
            payload = response.json()
            assert payload["code"] == "SYS_CONFLICT"
            assert status in payload["detail"]
            assert not response.content.startswith((b"%PDF", b"PK"))


async def test_succeeded_run_exports_all_formats_with_correct_pdf_content_type():
    expected_media = {
        "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "json": "application/json",
        "pdf": "application/pdf",
    }
    async with _client("succeeded") as client:
        for export_format in FORMATS:
            response = await client.get("/api/runs/run-succeeded/report", params={"format": export_format})
            assert response.status_code == 200, (export_format, response.text)
            assert response.headers["content-type"].split(";", 1)[0] == expected_media[export_format]
            assert response.headers["content-disposition"].startswith("attachment;")
            assert response.content
            if export_format == "pdf":
                assert response.content.startswith(b"%PDF-")
            elif export_format in {"docx", "xlsx"}:
                assert response.content.startswith(b"PK")
            else:
                assert json.loads(response.content)["封面"]["分析阶段"] == "投标文件分析"
