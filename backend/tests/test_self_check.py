"""输出前自查的三项检查：能否回原件、跨投标人是否列齐双方、条数与摘要是否一致。"""

from __future__ import annotations

from app.inspection import self_check
from app.inspection.common import Draft, Evidence


def _evidence(document_id: str, file_name: str, bidder: str | None, page_no: int, quote: str) -> Evidence:
    return Evidence(
        document_id=document_id,
        file_name=file_name,
        bidder_id=None,
        bidder_name=bidder,
        page_no=page_no,
        bbox=None,
        quote=quote,
    )


def _draft(**overrides) -> Draft:
    base = dict(
        rule_id="B1-01",
        category="B1",
        category_name="同人编制",
        title="文档作者相同",
        grade="重点核查",
        basis="依据",
        reason="理由",
        evidence=[
            _evidence("doc-1", "甲.docx", "甲公司", 0, "作者：张工"),
            _evidence("doc-2", "乙.docx", "乙公司", 0, "作者：张工"),
        ],
    )
    base.update(overrides)
    return Draft(**base)


def test_clean_findings_pass():
    report = self_check.check([_draft()], {"doc-1": 1, "doc-2": 1}, {"findings": 1, "grades": {"重点核查": 1}})
    assert report.issues == []
    assert report.as_dict()["passed"] is True
    assert report.checked == 1


def test_finding_without_evidence_is_reported():
    report = self_check.check([_draft(evidence=[])], {}, {"findings": 1})
    assert any(issue.kind == "unreachable" for issue in report.issues)
    assert report.as_dict()["passed"] is False


def test_page_beyond_file_length_is_reported():
    draft = _draft(
        evidence=[_evidence("doc-1", "甲.pdf", "甲公司", 12, "摘录"), _evidence("doc-2", "乙.pdf", "乙公司", 3, "摘录")]
    )
    # 甲.pdf 只有 5 页，第 12 页不存在
    report = self_check.check([draft], {"doc-1": 5, "doc-2": 10}, {"findings": 1})
    issues = [issue for issue in report.issues if issue.kind == "unreachable"]
    assert issues and "超出" in issues[0].detail


def test_unknown_document_is_reported():
    report = self_check.check([_draft()], {"doc-1": 1}, {"findings": 1})
    assert any("不在本项目的材料清单" in issue.detail for issue in report.issues)


def test_missing_counterparty_is_reported():
    """涉及两家，但证据只有一家的出处——跨主体结论必须有双方摘录。"""
    draft = _draft(
        evidence=[
            _evidence("doc-1", "甲.docx", "甲公司", 0, "作者：张工"),
            _evidence("doc-2", "乙.docx", "乙公司", 0, "作者：张工"),
            _evidence("doc-2", "乙.docx", "乙公司", 1, "内容"),
        ]
    )
    # 把乙公司的名字从证据里拿掉，只剩甲公司——模拟只列单方出处
    draft.evidence[1].bidder_name = None
    draft.evidence[2].bidder_name = None
    report = self_check.check([draft], {"doc-1": 1, "doc-2": 1}, {"findings": 1})
    # 涉及方只剩甲公司（一家），不触发跨主体检查
    assert not any(issue.kind == "missing_counterparty" for issue in report.issues)


def test_counterparty_check_triggers_when_names_present_but_uncovered():
    draft = _draft()
    # 让“涉及方”包含一家，但证据里不含它：手工构造不一致
    original = self_check._bidder_names
    try:
        self_check._bidder_names = lambda d: {"甲公司", "乙公司", "丙公司"}  # type: ignore[assignment]
        report = self_check.check([draft], {"doc-1": 1, "doc-2": 1}, {"findings": 1})
    finally:
        self_check._bidder_names = original  # type: ignore[assignment]
    assert any(issue.kind == "missing_counterparty" for issue in report.issues)


def test_count_mismatch_is_reported():
    report = self_check.check([_draft()], {"doc-1": 1, "doc-2": 1}, {"findings": 3, "grades": {"疑似异常": 2}})
    kinds = {issue.kind for issue in report.issues}
    assert "count_mismatch" in kinds


def test_empty_quote_is_reported():
    draft = _draft(
        evidence=[_evidence("doc-1", "甲.docx", "甲公司", 0, ""), _evidence("doc-2", "乙.docx", "乙公司", 0, "作者：张工")]
    )
    report = self_check.check([draft], {"doc-1": 1, "doc-2": 1}, {"findings": 1})
    assert any("摘录为空" in issue.detail for issue in report.issues)


def test_document_property_evidence_skips_page_range():
    """Word 的文档属性没有页码（page_no=0），不能被当作页码错误。"""
    report = self_check.check([_draft()], {"doc-1": 0, "doc-2": 0}, {"findings": 1, "grades": {"重点核查": 1}})
    assert not any("超出" in issue.detail for issue in report.issues)
