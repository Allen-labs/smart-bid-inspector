"""路由与权限点的对应表。

契约 §7：路由与权限点的对应集中在这里。中间件按“方法 + 路径”查这张表：
- 公开接口（契约 §1）不查表，直接放行；
- 表里没有的 /api 路径默认“只要登录”，不给未知接口开口子；
- 表里的权限点可以是多个，表示“满足其一即可”（如复核与改判）。

路径模板里的 `{参数}` 一律匹配一段非斜杠内容。同一路径多个方法时逐条查；
有多条能匹配时取字面量最多的那条，保证 `/projects/{id}/members` 不会被 `/projects/{id}` 抢走。

已有的路由（app/api/*.py）与契约里各组的新路由都登记在这里；各组新增路由时，
在交付说明里给出“方法、路径、权限点”，由平台组合入本表。
"""

from __future__ import annotations

import re

from app.auth.permissions import (
    AUDIT_VIEW,
    EXTERNAL_CONFIGURE,
    FINDING_REGRADE,
    FINDING_REVIEW,
    FINDING_VIEW,
    MATERIAL_UPLOAD,
    MEMBER_MANAGE,
    NOTIFICATION_CONFIGURE,
    PROJECT_CONFIGURE,
    PROJECT_CREATE,
    REPORT_EXPORT,
    REPORT_EXPORT_RAW,
    REQUIREMENT_EDIT,
    RULE_MAINTAIN,
    RUN_START,
    USER_MANAGE,
)

# ---------- 公开接口（契约 §1） ----------

PUBLIC_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/api/health"),
    ("GET", "/api/auth/state"),
    ("POST", "/api/auth/setup"),
    ("POST", "/api/auth/login"),
    # 根路径只回名称与版本号，不含任何数据；前端静态资源也不需要登录
    ("GET", "/api"),
    # 前端启动时读的能力开关（例：是否显示内置项目）。只回布尔值，不含配置与业务数据
    ("GET", "/api/features"),
)
# 不带 /api 前缀的路径（前端静态资源与历史路由）一律放行，认证只管 /api
API_PREFIX = "/api"

# ---------- 路由 -> 权限点 ----------

# (方法, 路径模板, 权限点或权限点元组)；权限点为 None 表示“只要登录”
ROUTES: tuple[tuple[str, str, str | tuple[str, ...] | None], ...] = (
    # ---- 认证（平台组） ----
    ("POST", "/api/auth/logout", None),
    ("GET", "/api/auth/me", None),
    ("PUT", "/api/auth/me", None),
    ("PUT", "/api/auth/sso", USER_MANAGE),
    ("GET", "/api/auth/sso", USER_MANAGE),
    # ---- 用户与角色（平台组） ----
    ("GET", "/api/users", USER_MANAGE),
    ("POST", "/api/users", USER_MANAGE),
    ("PUT", "/api/users/{user_id}", USER_MANAGE),
    ("GET", "/api/roles", USER_MANAGE),
    ("PUT", "/api/roles/{code}/permissions", USER_MANAGE),
    ("GET", "/api/audit", AUDIT_VIEW),
    # ---- 项目成员、复核申请（平台组） ----
    ("GET", "/api/projects/{project_id}/members", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/members", MEMBER_MANAGE),
    ("DELETE", "/api/projects/{project_id}/members/{user_id}", MEMBER_MANAGE),
    ("PATCH", "/api/projects/{project_id}", PROJECT_CONFIGURE),
    ("GET", "/api/approvals", None),
    # 提交审批是写操作：不校验权限点的话，只有 review 权限的人也能提交“改判”申请
    # 具体权限点由 action_type 决定，在 approvals.submit 内部校验（例如 regrade 要 finding.regrade）；
    # 这里兜一道：至少要能看审查发现，避免纯访客提交审批申请。
    ("POST", "/api/approvals", FINDING_VIEW),
    # 第二人确认本身也是写操作；具体能否确认这个申请由 approvals.decide 校验，
    # 这里至少要求复核权限，避免任何登录用户去点“同意”。
    ("POST", "/api/approvals/{approval_id}/approve", FINDING_REVIEW),
    # 载入示例会重建项目与演示账号，属于写操作
    ("POST", "/api/samples/load", "project.create"),
    # ---- 项目（现有） ----
    ("GET", "/api/projects", None),
    ("GET", "/api/projects/stats", None),
    ("POST", "/api/projects", PROJECT_CREATE),
    ("GET", "/api/projects/{project_id}", None),
    ("DELETE", "/api/projects/{project_id}", PROJECT_CONFIGURE),
    # ---- 投标人（现有） ----
    ("GET", "/api/projects/{project_id}/bidders", None),
    ("POST", "/api/projects/{project_id}/bidders", MATERIAL_UPLOAD),
    ("POST", "/api/projects/{project_id}/bidders/batch", MATERIAL_UPLOAD),
    ("PUT", "/api/bidders/{bidder_id}", MATERIAL_UPLOAD),
    ("DELETE", "/api/bidders/{bidder_id}", MATERIAL_UPLOAD),
    # ---- 材料（现有） ----
    ("GET", "/api/projects/{project_id}/documents", None),
    ("POST", "/api/projects/{project_id}/documents", MATERIAL_UPLOAD),
    ("PATCH", "/api/projects/{project_id}/documents/{document_id}", MATERIAL_UPLOAD),
    ("DELETE", "/api/projects/{project_id}/documents/{document_id}", MATERIAL_UPLOAD),
    ("GET", "/api/documents/{document_id}/file", FINDING_VIEW),
    ("GET", "/api/documents/{document_id}/content", FINDING_VIEW),
    # ---- 审查运行（现有，引擎组） ----
    ("POST", "/api/projects/{project_id}/runs", RUN_START),
    ("GET", "/api/projects/{project_id}/runs", None),
    ("GET", "/api/runs", None),
    ("GET", "/api/runs/{run_id}", FINDING_VIEW),
    ("GET", "/api/runs/{run_id}/graph", FINDING_VIEW),
    ("POST", "/api/runs/{run_id}/cancel", RUN_START),
    ("POST", "/api/runs/{run_id}/retry", RUN_START),
    ("GET", "/api/projects/{project_id}/matrix", FINDING_VIEW),
    ("GET", "/api/runs/{run_id}/events", FINDING_VIEW),
    ("POST", "/api/findings/{finding_id}/review", (FINDING_REVIEW, FINDING_REGRADE)),
    ("GET", "/api/runs/{run_id}/report", REPORT_EXPORT),
    ("GET", "/api/projects/{project_id}/compare", FINDING_VIEW),
    # ---- 审查运行与融合（契约 §3.3，引擎组） ----
    ("POST", "/api/runs/{run_id}/reviews", (FINDING_REVIEW, FINDING_REGRADE)),
    ("GET", "/api/runs/{run_id}/process", FINDING_VIEW),
    ("GET", "/api/runs/{run_id}/process/events/{seq}", FINDING_VIEW),
    ("GET", "/api/runs/{run_id}/trace", FINDING_VIEW),
    ("GET", "/api/runs/{run_id}/excluded", FINDING_VIEW),
    ("POST", "/api/runs/{run_id}/export-raw", REPORT_EXPORT_RAW),
    # ---- 招标要求清单（契约 §3.4，引擎组） ----
    ("GET", "/api/projects/{project_id}/requirements", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/requirements/extract", RUN_START),
    ("PATCH", "/api/requirements/{requirement_id}", REQUIREMENT_EDIT),
    ("GET", "/api/projects/{project_id}/requirement-conflicts", FINDING_VIEW),
    ("POST", "/api/requirements/{requirement_id}/resolve", REQUIREMENT_EDIT),
    # ---- 总览指挥台与智能体研判记录：接口里按数据范围过滤，登录即可看 ----
    ("GET", "/api/overview", None),
    ("GET", "/api/assistant/judgements", None),
    # ---- 规则库：看规则与命中要登录即可；停用、调强度要有规则维护权限 ----
    ("GET", "/api/rules", None),
    ("GET", "/api/rules/templates", None),
    ("POST", "/api/rules/templates/nl", RULE_MAINTAIN),
    ("PUT", "/api/rules/{code}", RULE_MAINTAIN),
    # ---- 知识库（契约 §3.6，知识组） ----
    ("GET", "/api/knowledge/collections", None),
    ("GET", "/api/knowledge/items", None),
    ("POST", "/api/knowledge/company/import", RULE_MAINTAIN),
    ("POST", "/api/knowledge/items", RULE_MAINTAIN),
    ("DELETE", "/api/knowledge/items/{item_id}", RULE_MAINTAIN),
    ("GET", "/api/knowledge/items/{item_id}", None),
    ("GET", "/api/knowledge/items/{item_id}/file", None),
    ("HEAD", "/api/knowledge/items/{item_id}/file", None),
    ("PUT", "/api/knowledge/items/{item_id}", RULE_MAINTAIN),
    ("POST", "/api/knowledge/items/{item_id}/submit", RULE_MAINTAIN),
    ("POST", "/api/knowledge/items/{item_id}/review", RULE_MAINTAIN),
    ("POST", "/api/knowledge/items/{item_id}/publish", RULE_MAINTAIN),
    ("POST", "/api/knowledge/items/{item_id}/deprecate", RULE_MAINTAIN),
    ("GET", "/api/knowledge/review-queue", RULE_MAINTAIN),
    ("POST", "/api/knowledge/search", None),  # 检索是只读语义，登录即可
    ("POST", "/api/knowledge/promotions", FINDING_REVIEW),
    ("GET", "/api/knowledge/promotions", RULE_MAINTAIN),
    ("POST", "/api/knowledge/promotions/{promotion_id}/review", RULE_MAINTAIN),
    ("GET", "/api/projects/{project_id}/knowledge", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/knowledge/ingest", RUN_START),
    ("GET", "/api/knowledge/documents", None),
    ("GET", "/api/knowledge/rules", None),
    ("POST", "/api/knowledge/rules/import", RULE_MAINTAIN),
    ("GET", "/api/knowledge/rules/{rule_id}", None),
    ("PUT", "/api/knowledge/rules/{rule_id}", RULE_MAINTAIN),
    # ---- 旧的知识库接口（批次 2 删除） ----
    ("GET", "/api/kb/collections", None),
    ("GET", "/api/kb/documents", None),
    ("POST", "/api/kb/documents", RULE_MAINTAIN),
    ("DELETE", "/api/kb/documents/{document_id}", RULE_MAINTAIN),
    ("GET", "/api/kb/documents/{document_id}/file", None),
    ("GET", "/api/kb/documents/{document_id}/content", None),
    ("GET", "/api/kb/search", None),
    ("POST", "/api/kb/seed", RULE_MAINTAIN),
    # ---- 外部数据（契约 §3.7，数据组） ----
    ("GET", "/api/verifiers", EXTERNAL_CONFIGURE),
    ("PUT", "/api/verifiers/{verifier_id}", EXTERNAL_CONFIGURE),
    # 这两条以前漏登记：任何登录用户都能导入快照（等于可篡改外部事实）、
    # 还能用系统凭据真实出网。导入快照与演练都是配置动作，要 external.configure。
    ("POST", "/api/verifiers/{verifier_id}/dry-run", EXTERNAL_CONFIGURE),
    ("GET", "/api/verifiers/{verifier_id}/snapshots", EXTERNAL_CONFIGURE),
    ("POST", "/api/verifiers/{verifier_id}/snapshots", EXTERNAL_CONFIGURE),
    ("GET", "/api/providers/{name}/dry-run", EXTERNAL_CONFIGURE),
    ("POST", "/api/verifications", EXTERNAL_CONFIGURE),
    ("GET", "/api/jobs/{job_id}", FINDING_VIEW),
    ("GET", "/api/projects/{project_id}/external/facts", FINDING_VIEW),
    ("GET", "/api/projects/{project_id}/verifications", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/verifications", EXTERNAL_CONFIGURE),
    ("PUT", "/api/verifications/{task_id}", EXTERNAL_CONFIGURE),
    ("GET", "/api/assistance-requests", None),
    ("POST", "/api/assistance-requests/{request_id}/provide", EXTERNAL_CONFIGURE),
    ("POST", "/api/assistance-requests/{request_id}/resolve", EXTERNAL_CONFIGURE),
    ("POST", "/api/assistance-requests/{request_id}/dismiss", EXTERNAL_CONFIGURE),
    ("GET", "/api/credentials", EXTERNAL_CONFIGURE),
    ("POST", "/api/credentials", EXTERNAL_CONFIGURE),
    ("DELETE", "/api/credentials/{credential_id}", EXTERNAL_CONFIGURE),
    ("GET", "/api/refresh-plans", EXTERNAL_CONFIGURE),
    ("POST", "/api/refresh-plans", EXTERNAL_CONFIGURE),
    ("PUT", "/api/refresh-plans/{plan_id}", EXTERNAL_CONFIGURE),
    ("POST", "/api/refresh-plans/{plan_id}/run", EXTERNAL_CONFIGURE),
    ("DELETE", "/api/refresh-plans/{plan_id}", EXTERNAL_CONFIGURE),
    ("GET", "/api/refresh-runs", EXTERNAL_CONFIGURE),
    ("GET", "/api/network/policy", None),
    ("PUT", "/api/network/policy", EXTERNAL_CONFIGURE),
    ("GET", "/api/projects/{project_id}/network-policy", None),
    ("PUT", "/api/projects/{project_id}/network-policy", EXTERNAL_CONFIGURE),
    # ---- 全网检索（公开网页线索）：看状态与单次检索要能看线索；按投标人检索并落事实要能配置检索源 ----
    ("GET", "/api/web-search/status", None),
    ("POST", "/api/web-search", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/web-lookup", EXTERNAL_CONFIGURE),
    # ---- 现有核验源接口（批次 2 由数据组替换） ----
    ("GET", "/api/providers", EXTERNAL_CONFIGURE),
    ("PUT", "/api/providers/{name}", EXTERNAL_CONFIGURE),
    ("POST", "/api/providers/{name}/query", EXTERNAL_CONFIGURE),
    ("GET", "/api/providers/{name}/snapshots", EXTERNAL_CONFIGURE),
    ("POST", "/api/providers/{name}/snapshots", EXTERNAL_CONFIGURE),
    ("GET", "/api/verifications/{task_id}/evidence", FINDING_VIEW),
    ("DELETE", "/api/verifications/{task_id}", EXTERNAL_CONFIGURE),
    # ---- 通知（契约 §3.8，数据组） ----
    ("GET", "/api/notifications", None),
    ("POST", "/api/notifications/read", None),
    ("GET", "/api/notifications/channels", NOTIFICATION_CONFIGURE),
    ("PUT", "/api/notifications/channels/{channel_id}", NOTIFICATION_CONFIGURE),
    ("POST", "/api/notifications/test", NOTIFICATION_CONFIGURE),
    # ---- 智能体助手：登录后可问；能看线索才需要它的解释与概括 ----
    ("POST", "/api/assistant/chat", FINDING_VIEW),
    # 流式问答（SSE）：与整段问答同权，同一道登录与权限校验
    ("POST", "/api/assistant/chat/stream", FINDING_VIEW),
    # 助手会话：自己的会话，登录即可
    ("GET", "/api/assistant/conversations", None),
    ("GET", "/api/assistant/conversations/{conversation_id}", None),
    ("DELETE", "/api/assistant/conversations/{conversation_id}", None),
    # 技能与 MCP 服务：改配置要管理员
    ("GET", "/api/assistant/skills", None),
    ("POST", "/api/assistant/skills", USER_MANAGE),
    ("PUT", "/api/assistant/skills/{key}", USER_MANAGE),
    ("GET", "/api/assistant/mcp", None),
    ("POST", "/api/assistant/mcp", USER_MANAGE),
    ("DELETE", "/api/assistant/mcp/{server_id}", USER_MANAGE),
    ("POST", "/api/assistant/mcp/{server_id}/probe", USER_MANAGE),
    # ---- 模型服务：看谁都能看，改与探测只有系统管理员 ----
    ("GET", "/api/models", None),
    # ---- 会话管理：看自己的会话登录即可；管理员的那份由路由自己按角色收窄 ----
    ("GET", "/api/auth/sessions", None),
    ("DELETE", "/api/auth/sessions/{session_id}", None),
    # ---- 实体关系推理：看图登录即可，重建与写入要能改项目 ----
    ("GET", "/api/projects/{project_id}/entities/graph", FINDING_VIEW),
    ("GET", "/api/projects/{project_id}/entities/clues", FINDING_VIEW),
    ("POST", "/api/projects/{project_id}/entities/rebuild", PROJECT_CONFIGURE),
    ("POST", "/api/models/profiles", USER_MANAGE),
    ("POST", "/api/models/profiles/{name}/activate", USER_MANAGE),
    ("DELETE", "/api/models/profiles/{name}", USER_MANAGE),
    ("POST", "/api/models/providers", USER_MANAGE),
    ("PUT", "/api/models/providers/{name}", USER_MANAGE),
    ("DELETE", "/api/models/providers/{name}", USER_MANAGE),
    ("POST", "/api/models/probe", USER_MANAGE),
    # ---- 分析策略：看谁都能看，改只有能配置项目或维护规则的人 ----
    ("GET", "/api/analysis/policy", None),
    ("PUT", "/api/analysis/policy", PROJECT_CONFIGURE),
    # ---- 示例、系统与运维（契约 §3.9，样例组、运维组） ----
    # 载入示例：公开接口由路由自己判断“仅未初始化时”，登录后需要 project.create。
    # 这条权限在前面“项目”一节已登记为 project.create；这里不能再登记一次 None——
    # 查表取第一条，顺序一变就会退化成“登录即可”。
    ("GET", "/api/system/status", None),
    ("POST", "/api/system/backup", USER_MANAGE),
    ("GET", "/api/system/logs", USER_MANAGE),
    ("POST", "/api/admin/reset-demo", USER_MANAGE),
    # 本机一键停止服务：按系统管理员处理
    ("POST", "/api/admin/shutdown", USER_MANAGE),
)

_PLACEHOLDER = re.compile(r"\{[^/}]+\}")


def _compile(template: str) -> tuple[re.Pattern[str], int]:
    """把路径模板编译成正则，并算出它的具体程度（字面量越多越具体）。"""
    parts: list[str] = []
    literal = 0
    index = 0
    for match in _PLACEHOLDER.finditer(template):
        parts.append(re.escape(template[index : match.start()]))
        parts.append(r"[^/]+")
        literal += match.start() - index
        index = match.end()
    tail = template[index:]
    parts.append(re.escape(tail))
    literal += len(tail)
    return re.compile("^" + "".join(parts) + "$"), literal


_COMPILED: list[tuple[str, re.Pattern[str], int, str | tuple[str, ...] | None]] = [
    (method, *_compile(template), permission) for method, template, permission in ROUTES
]
_PUBLIC: list[tuple[str, re.Pattern[str]]] = [(method, _compile(template)[0]) for method, template in PUBLIC_ROUTES]


def is_api_path(path: str) -> bool:
    return path == API_PREFIX or path.startswith(API_PREFIX + "/")


def is_public(method: str, path: str) -> bool:
    """契约 §1 的公开接口。"""
    upper = method.upper()
    return any(
        (m == upper or m == "*") and pattern.match(path) is not None for m, pattern in _PUBLIC
    )


def is_registered(method: str, path: str) -> bool:
    """这条请求是否在权限表里登记过（无论是不是“仅登录”）。

    和 required_permissions 的区别：那条对“未登记”和“显式仅登录”都返回空元组，
    中间件因此无法区分——新加的路由忘了登记就会被当成“任何登录用户都可用”。
    本函数让中间件能把“未登记”单独拦出来。
    """
    upper = method.upper()
    for route_method, pattern, _literal, _permission in _COMPILED:
        if route_method != upper and route_method != "*":
            continue
        if pattern.match(path) is not None:
            return True
    return False


def required_permissions(method: str, path: str) -> tuple[str, ...] | None:
    """这条请求需要哪些权限点（满足其一即可）；None 表示只要登录。

    表里没有登记的路径返回空元组：仍然要登录，但不做权限点校验。
    """
    upper = method.upper()
    best: tuple[int, str | tuple[str, ...] | None] | None = None
    for route_method, pattern, literal, permission in _COMPILED:
        if route_method != upper and route_method != "*":
            continue
        if pattern.match(path) is None:
            continue
        if best is None or literal > best[0]:
            best = (literal, permission)
    if best is None:
        return ()
    permission = best[1]
    if permission is None:
        return ()
    return (permission,) if isinstance(permission, str) else tuple(permission)
