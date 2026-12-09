"""路由守护：防止"写了权限点/守卫却没接进路由"这类问题再发生。

这次深度审查发现的横向越权（访客能读任意项目的材料）之所以长期存在，是因为
`ensure_project_access` 写好了却没有任何路由调用它，而测试里没有一条用例检查
"路由与权限/守卫的对应关系"。

**踩过两个坑，都记录在这里**：
1. 第一版遍历 `app.routes` 找 `APIRoute`，但本项目用的 FastAPI 0.165 把 include_router
   的结果存成惰性对象 `_IncludedRouter`，`isinstance(..., APIRoute)` 全为假，
   测试在什么都没检查的情况下"通过"了 —— 最危险的一种绿灯。
2. 第二版改用静态读源码，把 `_to_out`/`_get` 这类内部辅助函数也算进去，
   产生大量误报，会逼着人去加 noqa，最后守护失效。

现在用真实对象：从 `_IncludedRouter.original_router.routes` 取到真正注册的 APIRoute，
读它的 `dependant` 依赖链（这是 FastAPI 运行时真正会执行的东西），
再补上"函数源码里直接调用了 ensure_project_access"这种情况。
"""

from __future__ import annotations

import inspect
import re

from fastapi.routing import APIRoute

from app.auth import route_permissions
from app.main import app

# 数据范围参数 → 认可的守卫（依赖名或源码里的直接调用名）
GUARDS: dict[str, tuple[str, ...]] = {
    "project_id": ("guard_project", "ensure_project_access", "ensure_project"),
    "run_id": ("guard_run", "ensure_project_access"),
    "document_id": ("guard_document", "ensure_project_access"),
    "finding_id": ("guard_finding", "ensure_project_access"),
    "bidder_id": ("guard_bidder", "ensure_project_access"),
    "requirement_id": ("guard_requirement", "ensure_project_access"),
    "task_id": ("ensure_project_access", "ensure_project", "guard_verification"),
}

# 这些写操作只作用于调用者自己，不存在越权对象，因此允许“仅登录”
SELF_SCOPED = {
    ("POST", "/api/auth/logout"),
    ("PUT", "/api/auth/me"),
    ("POST", "/api/notifications/read"),
    # 检索是只读语义
    ("POST", "/api/knowledge/search"),
    # 删自己的助手会话：只影响提问者本人的记录，不需要额外权限点
    ("DELETE", "/api/assistant/conversations/{conversation_id}"),
    # 结束自己的登录会话：与 logout 同类，路由内部再按角色收窄（管理员可结束别人的）
    ("DELETE", "/api/auth/sessions/{session_id}"),
}


class _Prefixed:
    """把“拼好前缀的完整路径”和原始 APIRoute 绑在一起，不改动 FastAPI 对象本身。"""

    def __init__(self, path: str, route: APIRoute) -> None:
        self.path = path
        self.route = route

    @property
    def methods(self):
        return self.route.methods

    @property
    def endpoint(self):
        return self.route.endpoint

    @property
    def dependant(self):
        return self.route.dependant


def _all_api_routes() -> list[APIRoute]:
    """拿到所有真实注册的 /api 路由。惰性 router 的原始路由挂在 original_router.routes。"""
    out: list[APIRoute] = []

    def collect(routes, prefix: str = "", depth: int = 0) -> None:
        # 递归展开：include_router 可以嵌套；子路由的 path 不含 prefix，
        # 前缀在 include_context.prefix 上，必须自己拼回去才能和权限表对齐。
        if depth > 8:
            return
        for route in routes:
            kind = type(route).__name__
            if kind == "APIRoute":
                full = (prefix + route.path) if prefix else route.path
                if full.startswith("/api"):
                    out.append(_Prefixed(full, route))
            elif kind == "_IncludedRouter":
                sub_prefix = prefix + (route.include_context.prefix or "")
                collect(route.original_router.routes, sub_prefix, depth + 1)
            elif hasattr(route, "original_router"):
                collect(route.original_router.routes, prefix, depth + 1)

    collect(app.routes)
    return out


def _dependency_names(route: APIRoute) -> set[str]:
    names: set[str] = set()

    def walk(dependant) -> None:
        call = getattr(dependant, "call", None)
        name = getattr(call, "__name__", "") or ""
        if name:
            names.add(name)
        for child in getattr(dependant, "dependencies", []) or []:
            walk(child)

    walk(route.dependant)
    return names


def _source_calls(route: APIRoute) -> set[str]:
    """处理函数源码里直接调用的函数名（成员路由内部自己调 ensure_project_access）。"""
    try:
        source = inspect.getsource(route.endpoint)
    except (OSError, TypeError):
        return set()
    return set(re.findall(r"\b(?:await\s+)?(\w+)\s*\(", source))


def _is_public(method: str, path: str) -> bool:
    """公开路由按 (方法, 路径) 精确匹配——只用路径前缀会让 `/api` 吞掉一切。"""
    return (method.upper(), path) in {(m.upper(), p) for m, p in route_permissions.PUBLIC_ROUTES}


def test_route_discovery_actually_works():
    """守护测试自身的前提：必须真的枚举到路由，否则下面的断言全是空转。"""
    routes = _all_api_routes()
    assert len(routes) > 60, f"只枚举到 {len(routes)} 条 /api 路由，路由发现逻辑可能失效"
    assert any(route.path == "/api/projects/{project_id}" for route in routes), "没找到项目详情路由"


def test_every_route_declares_a_permission():
    """每条非公开 /api 路由都必须在权限表登记过（允许显式“仅登录”）。"""
    missing: list[str] = []
    for route in _all_api_routes():
        for method in route.methods or {"GET"}:
            if _is_public(method, route.path):
                continue
            if not route_permissions.is_registered(method, route.path):
                missing.append(f"{method} {route.path}")
    assert not missing, "以下路由完全没登记，会被中间件拒绝：\n  " + "\n  ".join(sorted(set(missing)))


def test_write_routes_are_not_login_only():
    """写接口（非只读语义）必须有权限点，不能只要登录。"""
    problems: list[str] = []
    for route in _all_api_routes():
        for method in route.methods or {"GET"}:
            if method in {"GET", "HEAD", "OPTIONS"} or _is_public(method, route.path):
                continue
            if (method, route.path) in SELF_SCOPED:
                continue
            if not route_permissions.required_permissions(method, route.path):
                problems.append(f"{method} {route.path}")
    assert not problems, "以下写接口只要登录就能调用：\n  " + "\n  ".join(sorted(set(problems)))


# 全局资源：知识库文档属于集团/领域知识，不属于任何项目，因此不需要项目级守卫。
# 它们的权限点在权限表里已声明（读=登录，写=rule.maintain）。
GLOBAL_RESOURCES = ("/api/kb/documents/",)


def test_scoped_routes_have_a_data_scope_guard():
    """带资源编号的路由，必须真正执行数据范围校验（依赖链或源码内调用）。"""
    problems: list[str] = []
    for route in _all_api_routes():
        if any(route.path.startswith(prefix) for prefix in GLOBAL_RESOURCES):
            continue
        params = set(re.findall(r"\{(\w+)\}", route.path))
        checked = {p for p in params if p in GUARDS}
        if not checked:
            continue
        available = _dependency_names(route) | _source_calls(route)
        for param in checked:
            allowed = GUARDS[param]
            if not (available & set(allowed)):
                problems.append(
                    f"{sorted(route.methods)} {route.path} 缺 {param} 的数据范围校验（应有 {'/'.join(allowed)}）"
                )
    assert not problems, "以下路由可被横向越权访问：\n  " + "\n  ".join(sorted(set(problems)))


async def _ensure_reviewer_user() -> dict:
    """建（或复用）一个 reviewer 账号，直接写库，避免依赖管理员接口。"""
    from app.auth import service
    from app.auth.passwords import hash_password
    from app.core import db

    factory = db.session_factory()
    async with factory() as session:
        user = await service.create_user(session, "router-guard-reviewer", "越权测试复核人", "Guard@2026", "reviewer")
        user.password_hash = hash_password("Guard@2026")
        user.disabled = False
        await session.commit()
        return {"id": user.id, "username": user.username}


async def test_reviewer_cannot_read_other_projects(client, login_as):
    """横向越权的回归测试：限成员角色的用户不能读写别人的项目。

    修复前 `ensure_project_access` 没有任何路由调用，reviewer 能列出并读取全部项目。
    这里通过 API 建数据（不用硬编码主键），避免与其它用例的残留冲突。
    """
    # 先用管理员建两个项目、一个投标人、一份材料
    mine = (await client.post("/api/projects", json={"name": "我参与的项目", "jurisdiction": "gov"})).json()
    other = (await client.post("/api/projects", json={"name": "别人的项目", "jurisdiction": "gov"})).json()
    bidder = (
        await client.post(f"/api/projects/{other['id']}/bidders", json={"name": "对手公司"})
    ).json()
    assert bidder["id"]

    # 建账号 + 加成员都必须在管理员身份下做（login_as 会切换整个 client 的身份）
    reviewer = await _ensure_reviewer_user()
    added = await client.post(
        f"/api/projects/{mine['id']}/members",
        json={"user_id": reviewer["id"], "role_in_project": "reviewer"},
    )
    assert added.status_code in (200, 201, 409), added.text

    # 再切成 reviewer 身份验证越权
    reviewer = await login_as("reviewer", username="router-guard-reviewer")

    listed = await client.get("/api/projects", params={"size": 100})
    assert listed.status_code == 200
    ids = {item["id"] for item in listed.json()["items"]}
    assert mine["id"] in ids, "自己参与的项目应当可见"
    assert other["id"] not in ids, "限成员角色不该看到未参与的项目"

    assert (await client.get(f"/api/projects/{other['id']}")).status_code == 403
    assert (await client.get(f"/api/projects/{other['id']}/documents")).status_code == 403
    assert (await client.get(f"/api/projects/{other['id']}/bidders")).status_code == 403
    assert (await client.get(f"/api/projects/{other['id']}/runs")).status_code == 403
