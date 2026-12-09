"""精度回归：三条会把结论带偏的情形。

这三条来自一次独立代码评审，都是"真实投标里很常见、但演示数据恰好绕开"的分支：

1. 同一家投标人上传多份文件（技术标 + 商务标 + 报价文件）时，
   不能被当成"两家"互相比对，报出"甲公司与自己串标"；
2. 平台导出表里同一投标人多行（按标段/包件/轮次导出）时，
   不能算成"多家投标人的机器码相同"；
3. 只有"文档创建时间接近"这一个弱信号时，不能凭它把项目定到最高档，
   更不能把它写成"法定视为串通情形的强证据"。
"""

from __future__ import annotations

from app.inspection.common import Draft
from app.inspection import mid


def _file(bidder_id: str, bidder_name: str, *, phones: set[str] | None = None, names: set[str] | None = None):
    """造一个参与比对的投标文件对象（只用到投标人标识与联系方式集合）。"""
    from pathlib import Path

    return mid.BidFile(
        doc=mid.Loaded(
            document_id=f"doc-{bidder_id}-{len(phones or ())}",
            file_name=f"{bidder_name}.docx",
            title=bidder_name,
            role="bid",
            path=Path(f"{bidder_name}.docx"),
            bidder_id=bidder_id,
            bidder_name=bidder_name,
        ),
        units=[],
        grams=[],
        phones=phones or set(),
        emails=set(),
        ids=set(),
        names=names or set(),
        text="",
        images=[],
    )


def test_same_bidder_multi_files_are_not_compared_with_each_other():
    """一家两份文件、联系方式相同：这是同一家的两份材料，不是"两家一致"。"""
    tech = _file("b1", "甲公司", phones={"13800138000"}, names={"张某"})
    biz = _file("b1", "甲公司", phones={"13800138000"}, names={"张某"})
    drafts = mid._compare_contacts(tech, biz)
    assert drafts == [], f"同一投标人的两份文件被互相比对：{[d.title for d in drafts]}"


def test_different_bidders_are_still_compared():
    """反例：不同投标人之间该报的仍然要报——修复不能把真线索一起关掉。"""
    a = _file("b1", "甲公司", phones={"13800138000"}, names={"张某"})
    b = _file("b2", "乙公司", phones={"13800138000"}, names={"张某"})
    drafts = mid._compare_contacts(a, b)
    assert {d.rule_id for d in drafts} >= {"B2-02", "B2-03"}


def test_platform_same_bidder_repeated_rows_are_deduplicated():
    """平台表同一投标人两行（两个包件），不能被算成"两家机器码相同"。"""
    rows = [
        {"投标人": "甲公司", "投标报价（元）": "1000000", "制作机器码": "MACHINE-01", "上传IP": "10.0.0.1"},
        {"投标人": "甲公司", "投标报价（元）": "1200000", "制作机器码": "MACHINE-01", "上传IP": "10.0.0.1"},
        {"投标人": "乙公司", "投标报价（元）": "1100000", "制作机器码": "MACHINE-02", "上传IP": "10.0.0.2"},
    ]
    drafts = mid._analyse_platform_group(rows, [])
    titles = [d.title for d in drafts]
    assert all("甲公司、甲公司" not in title for title in titles), f"同一投标人被当成两家：{titles}"
    machine = [d for d in drafts if d.rule_id == "B1-06"]
    assert machine == [], "同一家两行被报成了机器码相同"


def test_platform_two_real_bidders_same_machine_still_reported():
    """反例：两家真的共用机器码时仍要报出。"""
    rows = [
        {"投标人": "甲公司", "投标报价（元）": "1000000", "制作机器码": "MACHINE-01"},
        {"投标人": "乙公司", "投标报价（元）": "1100000", "制作机器码": "MACHINE-01"},
    ]
    drafts = mid._analyse_platform_group(rows, [])
    assert "B1-06" in {d.rule_id for d in drafts}


def test_lone_time_proximity_does_not_reach_top_grade():
    """只有"时间接近"这一条弱证据时，不能定成重点核查，也不能说法定强证据。

    构造：联系方式相同（疑似异常）+ 创建时间接近（一般关注）+ 报价等差（疑似异常），
    三家指向同一组投标人。时间接近若被当成法定强证据，评级会跳到重点核查。
    """
    def draft(rule_id: str, category: str, grade: str, parties: list[str]) -> Draft:
        return Draft(
            rule_id=rule_id,
            category=category,
            category_name=category,
            title=f"{rule_id} 线索",
            grade=grade,
            basis="",
            reason="",
            evidence=[
                mid.Evidence(f"d{i}", "x.docx", bidder_id=f"b{i}", bidder_name=name, page_no=0, bbox=None, quote="")
                for i, name in enumerate(parties)
            ],
            suggestion="",
            confidence=0.6,
        )

    parties = ["甲公司", "乙公司", "丙公司"]
    drafts = [
        draft("B2-03", "B2", "疑似异常", parties),
        draft("B1-03", "B1", "一般关注", parties[:2]),
        draft("B3-06", "B3", "疑似异常", parties),
    ]
    rating, reason = mid._rate(drafts, 3, True)
    assert rating != "重点核查", f"单一时间信号把项目抬到了最高档：{rating}｜{reason}"
    assert "法定" not in reason, f"把时间接近写成了法定强证据：{reason}"
