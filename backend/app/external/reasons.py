"""受阻九类原因：卡在哪、要什么、有什么替代。

九类来自《通用性设计、要求智能分析与交互式补齐》第 5.1 节。代码里只认这九个代码，
配置与接口返回里也只出现这九个；写错或写新的一律落到 needs_confirmation，
免得界面上出现没人认得的第十类。
"""

from __future__ import annotations

from dataclasses import dataclass

CREDENTIAL_MISSING = "credential_missing"
LOGIN_REQUIRED = "login_required"
CAPTCHA_REQUIRED = "captcha_required"
AUTHORIZATION_REQUIRED = "authorization_required"
ACCOUNT_EXPIRED = "account_expired"
RATE_LIMITED = "rate_limited"
SITE_UNREACHABLE = "site_unreachable"
MATERIAL_MISSING = "material_missing"
NEEDS_CONFIRMATION = "needs_confirmation"


@dataclass(frozen=True)
class Reason:
    code: str
    name: str  # 界面上写的中文说法
    what_is_needed: str  # 具体要什么
    alternatives: tuple[str, ...]  # 替代方案，按推荐顺序
    retryable: bool = False  # 稍后重试有没有可能成功


REASONS: dict[str, Reason] = {
    CREDENTIAL_MISSING: Reason(
        CREDENTIAL_MISSING,
        "缺少凭据",
        "这个核验源的接口密钥",
        ("提供凭据", "改用快照", "转人工核验"),
    ),
    LOGIN_REQUIRED: Reason(
        LOGIN_REQUIRED,
        "需要登录",
        "官方查询入口的账号，由人登录一次",
        ("转人工核验", "标记未核"),
    ),
    CAPTCHA_REQUIRED: Reason(
        CAPTCHA_REQUIRED,
        "需要验证码",
        "由人完成一次验证码；系统不自动绕过",
        ("转人工核验",),
    ),
    AUTHORIZATION_REQUIRED: Reason(
        AUTHORIZATION_REQUIRED,
        "需要授权",
        "接口开通证明或授权书",
        ("转人工核验", "标记未核"),
    ),
    ACCOUNT_EXPIRED: Reason(
        ACCOUNT_EXPIRED,
        "账号过期或余额不足",
        "续期或充值",
        ("改用快照", "转人工核验"),
        retryable=True,
    ),
    RATE_LIMITED: Reason(
        RATE_LIMITED,
        "限流",
        "等待或提高配额",
        ("稍后重试", "改用快照"),
        retryable=True,
    ),
    SITE_UNREACHABLE: Reason(
        SITE_UNREACHABLE,
        "站点不可达",
        "稍后重试",
        ("改用快照", "转人工核验"),
        retryable=True,
    ),
    MATERIAL_MISSING: Reason(
        MATERIAL_MISSING,
        "材料缺失",
        "缺的具体文件：快照、证书或存证",
        ("导入快照", "转人工核验", "标记未核"),
    ),
    NEEDS_CONFIRMATION: Reason(
        NEEDS_CONFIRMATION,
        "需人工确认",
        "由人确认或否认",
        ("转人工核验",),
    ),
}

CODES: tuple[str, ...] = tuple(REASONS)


def normalize(code: str | None) -> str | None:
    """把配置或接口里的原因代码收敛到九类；不认得的按需人工确认处理。"""
    if not code:
        return None
    return code if code in REASONS else NEEDS_CONFIRMATION


def reason_of(code: str | None) -> Reason:
    return REASONS[normalize(code) or NEEDS_CONFIRMATION]


def label_of(code: str | None) -> str:
    return reason_of(code).name if code else ""
