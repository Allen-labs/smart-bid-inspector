"""报价统计筛查：前两名异常接近、报价离散度过低。

这两条只看开标记录里的数字，不读标书正文，所以必须经得起“真实竞争也会这样”的检验：
- 前两名只差不到 0.5% 时提示；
- 三家以上报价变异系数不到 1% 时提示；
- 报价完全相同、只有两家、或价格正常分散时不提示；
- 两条都只是“一般关注”，不能把项目推到最高档。
"""

from __future__ import annotations

from app.inspection import mid
from app.inspection.common import Loaded


def _platform() -> Loaded:
    return Loaded(
        document_id="doc-platform",
        file_name="开标一览表.xlsx",
        title="开标一览表.xlsx",
        role="platform",
        path="开标一览表.xlsx",
    )


def _prices(pairs: list[tuple[str, float]]) -> dict[str, tuple[str, float]]:
    """按投标人去重的报价表，与 _analyse_platform_group 里的结构一致。"""
    return {name: (name, value) for name, value in pairs}


def _rules(drafts) -> list[str]:
    return [draft.rule_id for draft in drafts]


def test_close_top_two_is_flagged():
    drafts = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_040_000), ("丙公司", 11_800_000)]), _platform()
    )
    assert _rules(drafts) == ["B3-07"]
    draft = drafts[0]
    assert draft.grade == "一般关注"
    assert "0.4%" in draft.reason or "不到最低报价的 0.5%" in draft.reason
    assert {item.bidder_name for item in draft.evidence} == {"甲公司", "乙公司"}
    # 报价线索要写自己的“其他解释”，不能沿用文档属性的那套说法
    assert "市场竞争" in draft.other_explanations


def test_normal_spread_is_not_flagged():
    # 常见竞争格局：各家报价差 1% 以上，离散度也正常
    drafts = mid._price_statistics(
        _prices([("甲公司", 9_800_000), ("乙公司", 10_150_000), ("丙公司", 10_600_000), ("丁公司", 11_200_000)]),
        _platform(),
    )
    assert drafts == []


def test_identical_prices_are_not_dispersion_cases():
    """三家报价一模一样：同价有大量正当解释（定额计价、框架协议），不能当成“离散度过低”报出。"""
    drafts = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_000_000), ("丙公司", 10_000_000)]), _platform()
    )
    assert "B3-08" not in _rules(drafts)


def test_low_dispersion_needs_three_bidders():
    """只有两家时不算离散度：两家的“离散度”没有统计意义。"""
    drafts = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_010_000)]), _platform()
    )
    assert "B3-08" not in _rules(drafts)


def test_low_dispersion_is_flagged_with_three_rows():
    drafts = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_020_000), ("丙公司", 10_040_000), ("丁公司", 10_060_000)]),
        _platform(),
    )
    assert "B3-08" in _rules(drafts)
    draft = next(item for item in drafts if item.rule_id == "B3-08")
    assert draft.grade == "一般关注"
    assert "变异系数只有" in draft.reason
    assert len(draft.evidence) == 4


def test_statistics_only_ever_give_a_watch_level():
    """只有统计线索时只到“一般关注”：报价分布值得看，但不足以推断协同。"""
    drafts = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_010_000), ("丙公司", 10_020_000)]), _platform()
    )
    assert {"B3-07", "B3-08"} <= set(_rules(drafts))
    assert all(draft.rule_strength == "weak" for draft in drafts)
    rating, reason = mid._rate(drafts, bidders=3)
    assert rating == "一般关注", (rating, reason)
    assert "报价分布" in reason


def test_statistics_do_not_raise_a_project_with_clean_documents():
    """一份内容干净的标书，不能因为报价分布异常就长出更高等级。

    回归：办公终端项目四家报价区间很窄，统计筛查报了 B3-08；但它同时有主体关联 3 项，
    评级被推到“疑似异常”里多算了一条行为线索。统计线索现在不并入行为线索。
    """
    statistical = mid._price_statistics(
        _prices([("甲公司", 10_000_000), ("乙公司", 10_010_000), ("丙公司", 10_020_000)]), _platform()
    )
    strong = [
        mid.Draft("B6-01", "B6", "股东关联", "三家股东交叉", "重点核查", "", "", rule_strength="weak")
    ]
    with_statistics = mid._rate(strong + statistical, bidders=3)
    without = mid._rate(strong, bidders=3)
    assert with_statistics[0] == without[0] == "一般关注"
    assert with_statistics[1] == without[1]


def test_single_bidder_has_nothing_to_compare():
    assert mid._price_statistics(_prices([("甲公司", 10_000_000)]), _platform()) == []
