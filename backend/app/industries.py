"""项目所属行业：键与展示名。接口两边都给出，前端不必自己另存一张对照表。"""

from __future__ import annotations

INDUSTRIES: dict[str, str] = {
    "lighting": "照明设施养护",
    "it_equipment": "信息技术设备",
    "property_service": "物业服务",
    "repair_works": "工程修缮",
}

# 早期数据里的写法：显示时按对应的行业认
ALIASES: dict[str, str] = {
    "it": "it_equipment",
    "property": "property_service",
    "construction": "repair_works",
}


def industry_name(key: str | None) -> str | None:
    """行业键的展示名；没填或没见过的键返回空，由界面决定怎么显示。"""
    if not key:
        return None
    return INDUSTRIES.get(ALIASES.get(key, key))
