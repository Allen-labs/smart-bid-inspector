"""统一脱敏：手机号、身份证号、邮箱、银行账号打码。

契约 §1：响应里的敏感信息按查看者脱敏，领导与访客一律脱敏，导出默认脱敏。
所有需要脱敏的地方（响应中间件、审计写入、报告导出）都调这里的 `mask_text` 与 `redact`，
不要各自写正则——规则一散就会漏。

两条硬规矩：
- 不误伤编号：32 位十六进制的编号（项目、运行、线索、材料）与 sha256 摘要原样保留；
- 不改编号字段：以 `_id`、`id` 结尾的字段（project_id、run_id……）的值原样保留。
"""

from __future__ import annotations

import re
from typing import Any

# 整串就是一个编号或摘要：直接原样返回，正则再准也不如先看整体
_ID_LIKE = re.compile(r"^[0-9a-fA-F]{32}([0-9a-fA-F]{32})?$")

# 身份证号：18 位（17 位数字加一位校验码，校验码可能是 X）。先于银行账号匹配，否则会被当成账号
_ID_CARD = re.compile(r"(?<![0-9A-Za-z])(\d{6})(\d{8})(\d{3})([0-9Xx])(?![0-9A-Za-z])")
# 手机号：11 位，1 开头，第二位 3 至 9；前后不能再有数字
_PHONE = re.compile(r"(?<![0-9])(1[3-9]\d)(\d{4})(\d{4})(?![0-9])")
# 邮箱：本地部分不含 @ 与空白，域名至少两段
_EMAIL = re.compile(r"([A-Za-z0-9._%+-]{1,64})@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
# 银行账号：12 至 25 位数字，允许用空格或短横分组（6222 0212 3456 7890 123）
_BANK_ACCOUNT = re.compile(r"(?<![0-9])(\d[\d -]{10,23}\d)(?![0-9])")

# 字段名以 _id 或 id 结尾（不区分大小写）时，值原样保留
_ID_FIELD = re.compile(r"(^|_)id$", re.IGNORECASE)


def _mask_id_card(match: re.Match[str]) -> str:
    return f"{match.group(1)}{'*' * len(match.group(2))}{match.group(3)}{match.group(4)}"


def _mask_phone(match: re.Match[str]) -> str:
    return f"{match.group(1)}****{match.group(3)}"


def _mask_email(match: re.Match[str]) -> str:
    local = match.group(1)
    head = local[0] if local else ""
    return f"{head}***@{match.group(2)}"


def _mask_bank(match: re.Match[str]) -> str:
    text = match.group(1)
    digits = [ch for ch in text if ch.isdigit()]
    if not 12 <= len(digits) <= 25:
        return text
    # 分组写的账号保留分组形状，只把中间几位换成星号
    keep = 4
    seen = 0
    out: list[str] = []
    for ch in text:
        if ch.isdigit():
            seen += 1
            out.append(ch if seen > len(digits) - keep else "*")
        else:
            out.append(ch)
    return "".join(out)


def mask_text(text: str) -> str:
    """把一段文字里的手机号、身份证号、邮箱、银行账号打码。"""
    if not isinstance(text, str) or not text:
        return text
    if _ID_LIKE.match(text):
        return text  # 编号与摘要不是敏感信息
    masked = _ID_CARD.sub(_mask_id_card, text)
    masked = _PHONE.sub(_mask_phone, masked)
    masked = _EMAIL.sub(_mask_email, masked)
    masked = _BANK_ACCOUNT.sub(_mask_bank, masked)
    return masked


def redact(obj: Any) -> Any:
    """递归脱敏一个响应体或审计片段：字典按字段名与值处理，列表逐项处理。

    键名以 `_id`、`id` 结尾的字段整值保留（含嵌套结构），编号字段因此不会被改坏。
    """
    if isinstance(obj, str):
        return mask_text(obj)
    if isinstance(obj, dict):
        out: dict[Any, Any] = {}
        for key, value in obj.items():
            if isinstance(key, str) and _ID_FIELD.search(key):
                out[key] = value
            else:
                out[key] = redact(value)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact(item) for item in obj]
    return obj


def has_sensitive(text: str) -> bool:
    """这段文字里是否还有没打码的敏感信息（单测与自检用）。"""
    return mask_text(text) != text
