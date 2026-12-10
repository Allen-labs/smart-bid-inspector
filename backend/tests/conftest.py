"""测试夹具：用临时数据目录，数据库由 pgserver 在进程内拉起，不碰开发数据。

`client` 夹具会自动以管理员身份登录（契约 §7）：装上登录体系后其余测试不用改。
登录体系还没有合进 main.py 时（别的组并行跑测试），`client` 照常可用——这里先看应用里
有没有认证路由，没有就跳过登录，不让夹具替别人做决定。

`login_as(role)` 用来验证权限差异：换成指定角色的账号登录，返回这个账号的信息。
"""

from __future__ import annotations

import os
import tempfile

import pytest
from httpx import ASGITransport, AsyncClient

os.environ["INSPECTOR_DATA_DIR"] = tempfile.mkdtemp(prefix="sbi-test-")
os.environ["INSPECTOR_DATABASE_URL"] = ""
# 测试不算语义向量：模型要下载，测试环境不该依赖它；关键词检索照常
os.environ.setdefault("INSPECTOR_KB_EMBEDDING", "0")

from app.main import app, prepare_database  # noqa: E402

# 测试用的管理员账号：固定下来，别的组写测试时可以直接用它登录
TEST_ADMIN = "test-admin"
TEST_PASSWORD = "test-password-1"


def _auth_ready() -> bool:
    """主程序里有没有认证路由。没合入时不做任何登录动作。

    这一版 FastAPI 把 include_router 的结果存成惰性对象，`app.routes` 里看不到子路由路径，
    所以改从 OpenAPI 表里判断（同一进程内只生成一次，有缓存）。
    """
    return "/api/auth/state" in app.openapi().get("paths", {})


async def _ensure_user(username: str, role: str, display_name: str | None = None):
    """建（或复用）一个测试账号，密码固定成 TEST_PASSWORD。"""
    from app.auth import service
    from app.auth.passwords import hash_password
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        await service.seed_builtin_roles(session)
        user = await service.create_user(session, username, display_name or username, TEST_PASSWORD, role)
        # 别的用例可能改过这个账号的密码：测试里要能稳定登录，统一重置
        user.password_hash = hash_password(TEST_PASSWORD)
        user.disabled = False
        await session.commit()
        return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role}


async def _login(http: AsyncClient, username: str, password: str = TEST_PASSWORD) -> dict:
    response = await http.post("/api/auth/login", json={"username": username, "password": password})
    if response.status_code != 200:
        raise RuntimeError(f"测试登录失败（{response.status_code}）：{response.text}")
    return response.json()["user"]


@pytest.fixture
async def client():
    await prepare_database()
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as async_client:
        if _auth_ready():
            await _ensure_user(TEST_ADMIN, "admin", "测试管理员")
            await _login(async_client, TEST_ADMIN)
        yield async_client


@pytest.fixture
def login_as(client):
    """换成指定角色登录，返回该账号的信息。

    用法：`user = await login_as("reviewer")`；也可以传自己的客户端 `await login_as("guest", http=other)`。
    """

    async def _login_as(role: str, *, http: AsyncClient | None = None, username: str | None = None) -> dict:
        target = http or client
        account = await _ensure_user(username or f"test-{role}", role, f"测试{role}")
        return await _login(target, account["username"])

    return _login_as


def _auth_app():
    """只挂平台组路由的测试应用：装了登录与响应脱敏两个中间件。

    主程序的路由由协调者统一挂载，平台组的用例不依赖它合入。
    """
    from fastapi import FastAPI

    from app.api import admin, auth, members
    from app.auth.middleware import install_auth
    from app.core.errors import install_handlers
    from app.security.middleware import install_redaction

    test_app = FastAPI()
    install_handlers(test_app)
    for router in (auth.router, admin.router, members.router):
        test_app.include_router(router, prefix="/api")
    # 先装脱敏、再装认证：认证在最外层，request.state.user 写好之后脱敏才认得出导出凭证
    install_redaction(test_app)
    install_auth(test_app)
    return test_app


@pytest.fixture
async def auth_client():
    """平台组的客户端：未登录状态，用例里自己调 login_as 换角色。"""
    await prepare_database()
    async with AsyncClient(transport=ASGITransport(app=_auth_app()), base_url="http://test") as async_client:
        yield async_client


@pytest.fixture
async def clean_users():
    """清掉用户相关的表：让“尚未初始化”“首次登录”这类用例从零开始。"""
    from sqlalchemy import delete

    from app.auth.models import Approval, ProjectMember, Session, User
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        for model in (Session, ProjectMember, Approval, User):
            await session.execute(delete(model))
        await session.commit()
    yield
