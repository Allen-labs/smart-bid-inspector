"""角色、权限点与权限矩阵。

契约 §2.1 与 §2.2 是唯一事实来源；这里把它写成数据，路由校验、单测、角色管理界面都读这一份。
权限点的值是给代码用的标识，界面上一律显示 NAME_OF 里的中文名。
"""

from __future__ import annotations

# ---------- 权限点 ----------

PROJECT_CREATE = "project.create"
PROJECT_CONFIGURE = "project.configure"
MATERIAL_UPLOAD = "material.upload"
RUN_START = "run.start"
FINDING_VIEW = "finding.view"
FINDING_REVIEW = "finding.review"
FINDING_REGRADE = "finding.regrade"
REPORT_EXPORT = "report.export"
REPORT_EXPORT_RAW = "report.export_raw"
REQUIREMENT_EDIT = "requirement.edit"
RULE_MAINTAIN = "rule.maintain"
EXTERNAL_CONFIGURE = "external.configure"
MEMBER_MANAGE = "member.manage"
USER_MANAGE = "user.manage"
AUDIT_VIEW = "audit.view"
NOTIFICATION_CONFIGURE = "notification.configure"

# 权限点中文名：界面上的角色权限矩阵、403 提示都从这里取
PERMISSION_NAMES: dict[str, str] = {
    PROJECT_CREATE: "新建项目",
    PROJECT_CONFIGURE: "配置项目",
    MATERIAL_UPLOAD: "上传材料",
    RUN_START: "开始分析",
    FINDING_VIEW: "查看线索与原文",
    FINDING_REVIEW: "复核（采纳、驳回）",
    FINDING_REGRADE: "改判（需双人复核）",
    REPORT_EXPORT: "导出报告（脱敏）",
    REPORT_EXPORT_RAW: "导出未脱敏报告（需双人复核）",
    REQUIREMENT_EDIT: "编辑招标要求清单",
    RULE_MAINTAIN: "维护规则与法规",
    EXTERNAL_CONFIGURE: "配置检索源与联网策略",
    MEMBER_MANAGE: "管理项目成员",
    USER_MANAGE: "用户与角色管理",
    AUDIT_VIEW: "查看审计记录",
    NOTIFICATION_CONFIGURE: "配置通知渠道",
}

# ---------- 角色 ----------

ROLE_OWNER = "owner"
ROLE_OPERATOR = "operator"
ROLE_REVIEWER = "reviewer"
ROLE_LEGAL = "legal"
ROLE_LEADER = "leader"
ROLE_RULE_MAINTAINER = "rule_maintainer"
ROLE_ADMIN = "admin"
ROLE_GUEST = "guest"

ROLE_NAMES: dict[str, str] = {
    ROLE_OWNER: "项目负责人",
    ROLE_OPERATOR: "经办人",
    ROLE_REVIEWER: "复核人",
    ROLE_LEGAL: "法务",
    ROLE_LEADER: "领导",
    ROLE_RULE_MAINTAINER: "规则维护人",
    ROLE_ADMIN: "系统管理员",
    ROLE_GUEST: "访客",
}

ROLE_DESCRIPTIONS: dict[str, str] = {
    ROLE_OWNER: "建项目、配规格、开始分析、看全部、导出",
    ROLE_OPERATOR: "上传材料、开始分析、看结果、初判",
    ROLE_REVIEWER: "复核线索：采纳、驳回",
    ROLE_LEGAL: "复核与改判；维护规则与法规",
    ROLE_LEADER: "只看总览与报告，数据脱敏",
    ROLE_RULE_MAINTAINER: "规则库、法规库",
    ROLE_ADMIN: "用户、角色、检索源、审计",
    ROLE_GUEST: "只读且脱敏；只能看被授权的项目",
}

ROLE_ORDER: tuple[str, ...] = (
    ROLE_OWNER,
    ROLE_OPERATOR,
    ROLE_REVIEWER,
    ROLE_LEGAL,
    ROLE_LEADER,
    ROLE_RULE_MAINTAINER,
    ROLE_ADMIN,
    ROLE_GUEST,
)

# ---------- 权限矩阵（契约 §2.2） ----------

# “脱敏”表示有这个权限但只能看脱敏后的数据：masked=True，由响应脱敏中间件与各路由共同保证
MATRIX: dict[str, tuple[str, ...]] = {
    ROLE_OWNER: (
        PROJECT_CREATE,
        PROJECT_CONFIGURE,
        MATERIAL_UPLOAD,
        RUN_START,
        FINDING_VIEW,
        FINDING_REVIEW,
        FINDING_REGRADE,
        REPORT_EXPORT,
        REPORT_EXPORT_RAW,
        REQUIREMENT_EDIT,
        EXTERNAL_CONFIGURE,
        MEMBER_MANAGE,
        NOTIFICATION_CONFIGURE,
    ),
    ROLE_OPERATOR: (MATERIAL_UPLOAD, RUN_START, FINDING_VIEW, REPORT_EXPORT, REQUIREMENT_EDIT),
    ROLE_REVIEWER: (FINDING_VIEW, FINDING_REVIEW, REPORT_EXPORT),
    ROLE_LEGAL: (
        PROJECT_CREATE,
        PROJECT_CONFIGURE,
        FINDING_VIEW,
        FINDING_REVIEW,
        FINDING_REGRADE,
        REPORT_EXPORT,
        REPORT_EXPORT_RAW,
        REQUIREMENT_EDIT,
        RULE_MAINTAIN,
        AUDIT_VIEW,
    ),
    ROLE_LEADER: (FINDING_VIEW, REPORT_EXPORT),
    ROLE_RULE_MAINTAINER: (RULE_MAINTAIN,),
    ROLE_ADMIN: (
        PROJECT_CREATE,
        PROJECT_CONFIGURE,
        MATERIAL_UPLOAD,
        RUN_START,
        FINDING_VIEW,
        FINDING_REVIEW,
        FINDING_REGRADE,
        REPORT_EXPORT,
        REPORT_EXPORT_RAW,
        REQUIREMENT_EDIT,
        RULE_MAINTAIN,
        EXTERNAL_CONFIGURE,
        MEMBER_MANAGE,
        USER_MANAGE,
        AUDIT_VIEW,
        NOTIFICATION_CONFIGURE,
    ),
    ROLE_GUEST: (FINDING_VIEW, REPORT_EXPORT),
}

# 只能看脱敏数据的角色：领导与访客（契约 §2.2 的“脱敏”）
MASKED_ROLES: frozenset[str] = frozenset({ROLE_LEADER, ROLE_GUEST})

# 只能看自己成员项目的角色（契约 §2.2 数据范围）
MEMBER_SCOPED_ROLES: frozenset[str] = frozenset({ROLE_OPERATOR, ROLE_REVIEWER})
# 只读且脱敏的角色
SAMPLE_SCOPED_ROLES: frozenset[str] = frozenset({ROLE_GUEST})

ALL_PERMISSIONS: tuple[str, ...] = tuple(PERMISSION_NAMES)


def role_name(code: str) -> str:
    return ROLE_NAMES.get(code, code)


def permission_name(code: str) -> str:
    return PERMISSION_NAMES.get(code, code)


def default_permissions(role: str) -> frozenset[str]:
    return frozenset(MATRIX.get(role, ()))


def is_masked_role(role: str) -> bool:
    return role in MASKED_ROLES


def is_known_role(code: str) -> bool:
    return code in ROLE_NAMES


def is_known_permission(code: str) -> bool:
    return code in PERMISSION_NAMES
