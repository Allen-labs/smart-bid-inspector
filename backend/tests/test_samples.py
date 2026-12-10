"""示例载入：项目、五家投标人、四类材料、四个演示账号，以及 /api/samples/load 的返回结构。"""

from __future__ import annotations

from collections import Counter

from conftest import TEST_ADMIN, TEST_PASSWORD
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select

from app.models import Bidder, Document, Project
from app.samples.loader import DEMO_PASSWORD, SAMPLE_PROJECT_NAME, load_sample

EXPECTED_NAMES = {
    "上海甲辰照明工程有限公司",
    "上海乙巳电气安装有限公司",
    "上海丙戌照明科技有限公司",
    "上海丁亥市政养护有限公司",
    "上海戊子照明设备有限公司",
}
EXPECTED_ROLES = {"tender": 1, "bid": 5, "platform": 2, "evaluation": 1}


async def _load() -> dict:
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        return await load_sample(session)


async def _project_snapshot(project_id: str) -> tuple[Project, list[Bidder], list[Document]]:
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        project = await session.get(Project, project_id)
        bidders = list(
            (await session.execute(select(Bidder).where(Bidder.project_id == project_id).order_by(Bidder.name))).scalars()
        )
        documents = list(
            (await session.execute(select(Document).where(Document.project_id == project_id))).scalars()
        )
    return project, bidders, documents


async def _sample_project_count() -> int:
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        return int(
            (
                await session.execute(
                    select(func.count()).select_from(Project).where(Project.name == SAMPLE_PROJECT_NAME)
                )
            ).scalar_one()
        )


async def test_load_sample_creates_project_bidders_and_materials(client):
    result = await _load()

    project, bidders, documents = await _project_snapshot(result["project_id"])
    assert project is not None and project.is_sample is True
    assert project.name == SAMPLE_PROJECT_NAME

    # 五家投标人：A–C 来自 answers.yaml，D/E 与平台表同名
    assert len(bidders) == 5
    assert {bidder.name for bidder in bidders} == EXPECTED_NAMES
    assert all(bidder.credit_code for bidder in bidders)

    # 材料按角色：招标 1、投标 5、平台 2（开标一览表 + 外部数据快照）、评标 1
    assert Counter(document.role for document in documents) == Counter(EXPECTED_ROLES)
    bid_documents = [document for document in documents if document.role == "bid"]
    assert {document.bidder_id for document in bid_documents} == {bidder.id for bidder in bidders}
    assert {document.file_name for document in bid_documents} == {f"bid_{letter}.docx" for letter in "ABCDE"}
    assert all(document.storage_path.startswith("uploads/") for document in documents)
    assert all(document.size > 0 and document.sha256 for document in documents)

    assert len(result["bidders"]) == 5
    assert {account["role"] for account in result["demo_accounts"]} == {"admin", "operator", "reviewer", "leader"}
    assert all(account["username"].startswith("demo-") for account in result["demo_accounts"])


async def test_load_sample_is_idempotent(client):
    first = await _load()
    second = await _load()

    # 同名示例项目先删后建：只剩一个，材料与投标人数量不变
    assert first["project_id"] != second["project_id"]
    assert await _sample_project_count() == 1

    _, bidders, documents = await _project_snapshot(second["project_id"])
    assert len(bidders) == 5
    assert Counter(document.role for document in documents) == Counter(EXPECTED_ROLES)

    # 演示账号不会重复创建
    from app.auth.models import User
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        demo_count = int(
            (await session.execute(select(func.count()).select_from(User).where(User.demo.is_(True)))).scalar_one()
        )
    assert demo_count == 4


async def test_demo_accounts_login_with_different_permissions(client):
    await _load()

    users: dict[str, dict] = {}
    for username in ("demo-admin", "demo-operator", "demo-reviewer", "demo-leader"):
        response = await client.post("/api/auth/login", json={"username": username, "password": DEMO_PASSWORD})
        assert response.status_code == 200, response.text
        users[username] = response.json()["user"]

    assert len({user["role"] for user in users.values()}) == 4

    admin = set(users["demo-admin"]["permissions"])
    operator = set(users["demo-operator"]["permissions"])
    reviewer = set(users["demo-reviewer"]["permissions"])
    leader = set(users["demo-leader"]["permissions"])

    assert "user.manage" in admin and "rule.maintain" in admin
    assert "material.upload" in operator and "user.manage" not in operator
    assert "finding.review" in reviewer and "run.start" not in reviewer
    assert "finding.view" in leader and "material.upload" not in leader
    assert users["demo-leader"]["masked"] is True
    assert users["demo-admin"]["masked"] is False


def _samples_app():
    """只挂示例路由的测试应用：证明 `from app.api import samples; samples.router` 可用。"""
    from fastapi import FastAPI

    from app.api import auth, samples
    from app.auth.middleware import install_auth
    from app.core.errors import install_handlers

    test_app = FastAPI()
    install_handlers(test_app)
    for router in (auth.router, samples.router):
        test_app.include_router(router, prefix="/api")
    install_auth(test_app)
    return test_app


async def test_samples_load_endpoint_matches_frontend_shape(client, monkeypatch):
    from app.core.config import get_settings

    # 这个入口只在演示模式下开放：直接改设置对象上的值（pydantic 设置不可直接赋值属性时退到环境变量）
    try:
        get_settings().demo_mode = True
    except Exception:  # noqa: BLE001
        monkeypatch.setenv("INSPECTOR_DEMO_MODE", "true")
        get_settings.cache_clear()
    async with AsyncClient(transport=ASGITransport(app=_samples_app()), base_url="http://test") as http:
        login = await http.post("/api/auth/login", json={"username": TEST_ADMIN, "password": TEST_PASSWORD})
        assert login.status_code == 200, login.text

        response = await http.post("/api/samples/load")
        assert response.status_code == 200, response.text
        body = response.json()

    # 与 frontend/src/lib/types/admin.ts 的 SampleLoadResult 对齐
    assert isinstance(body["project_id"], str) and body["project_id"]
    assert isinstance(body["run_ids"], list)
    assert isinstance(body["bidders"], list) and len(body["bidders"]) == 5
    assert isinstance(body["demo_accounts"], list) and len(body["demo_accounts"]) == 4
    for account in body["demo_accounts"]:
        assert {"username", "display_name", "role"} <= set(account)
