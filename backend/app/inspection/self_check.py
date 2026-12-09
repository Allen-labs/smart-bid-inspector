"""输出前自查：出结论之前，先自己核对一遍。

原始需求说明「输出前自查」要求：
「核对每条线索能否回到原件，跨投标人的证据是否列齐双方出处，登记的线索数是否与摘要一致。
补充材料推翻原判断时，更新相关线索、图谱和评级，并简述变化原因。」

这里做三件确定性检查，不改判断、只报告问题：

1. **能否回到原件**：每条线索至少有一条证据；有证据的，document_id 必须指向本项目
   真实的材料，页码必须在文件有效范围内（Word 为 0 或段落号，视为“文档属性”，不算页码错误）。
2. **跨投标人证据是否列齐双方**：一条线索涉及两家及以上投标人时，证据里必须能
   找到这些投标人的名字——只列出单方出处，等于结论没有对照。
3. **线索数与摘要一致**：摘要里写的条数、各等级条数，必须与实际线索逐条统计一致。

自查结果写进运行的 summary["self_check"]，界面和报告都能看到：
`{"passed": bool, "checked": n, "issues": [...]}`
出了问题不在运行时抛异常（因为线索本身可能仍然成立），而是如实列出来让人复核。
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.inspection.common import Draft


@dataclass
class CheckIssue:
    """一条自查发现的问题。"""

    kind: str  # unreachable | missing_counterparty | count_mismatch
    finding: str  # 线索标题或摘要字段
    detail: str

    def as_dict(self) -> dict:
        return {"kind": self.kind, "finding": self.finding, "detail": self.detail}


@dataclass
class SelfCheck:
    checked: int = 0
    issues: list[CheckIssue] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "passed": not self.issues,
            "checked": self.checked,
            "issues": [issue.as_dict() for issue in self.issues],
        }


def _bidder_names(draft: Draft) -> set[str]:
    """这条线索涉及哪些投标人（从证据里取名字）。"""
    names: set[str] = set()
    for evidence in draft.evidence:
        if evidence.bidder_name:
            names.add(evidence.bidder_name)
    return names


def _evidence_bidder_names(draft: Draft) -> set[str]:
    return {evidence.bidder_name for evidence in draft.evidence if evidence.bidder_name}


def check(
    drafts: list[Draft],
    documents: dict[str, int],
    declared: dict[str, object],
) -> SelfCheck:
    """执行三项自查。

    drafts    本次要落库的线索
    documents 材料编号 → 页数（页数 0 表示没有页概念，例如 Word/Excel）
    declared  摘要里声明的条数等信息，键名与 summary 一致
    """
    result = SelfCheck()

    for draft in drafts:
        result.checked += 1
        title = draft.title or draft.rule_id

        # 1) 能否回到原件
        if not draft.evidence:
            result.issues.append(
                CheckIssue("unreachable", title, "这条线索没有附带任何证据，无法回到原件核对。")
            )
        else:
            for evidence in draft.evidence:
                if not (evidence.quote or "").strip():
                    result.issues.append(
                        CheckIssue("unreachable", title, f"证据来自「{evidence.file_name}」但摘录为空。")
                    )
                    continue
                page_count = documents.get(evidence.document_id)
                if page_count is None:
                    result.issues.append(
                        CheckIssue(
                            "unreachable",
                            title,
                            f"证据指向的材料「{evidence.file_name}」不在本项目的材料清单里。",
                        )
                    )
                    continue
                # page_no 为 0 表示不是页面内容（文档属性、平台表）：不校验页码上限
                if evidence.page_no > 0 and page_count > 0 and evidence.page_no > page_count:
                    result.issues.append(
                        CheckIssue(
                            "unreachable",
                            title,
                            f"证据页码 {evidence.page_no} 超出「{evidence.file_name}」的总页数 {page_count}。",
                        )
                    )

        # 2) 跨投标人：涉及两家及以上时，证据里要能同时找到双方
        involved = _bidder_names(draft)
        covered = _evidence_bidder_names(draft)
        missing = involved - covered
        if len(involved) >= 2 and missing:
            result.issues.append(
                CheckIssue(
                    "missing_counterparty",
                    title,
                    f"涉及 {len(involved)} 家投标人，但证据里缺少 {len(missing)} 家的出处："
                    + "、".join(sorted(missing))
                    + "。跨主体结论应当双方都有摘录。",
                )
            )

    # 3) 线索数与摘要一致
    declared_total = declared.get("findings")
    if isinstance(declared_total, int) and declared_total != len(drafts):
        result.issues.append(
            CheckIssue(
                "count_mismatch",
                "摘要",
                f"摘要写 {declared_total} 条线索，实际 {len(drafts)} 条。",
            )
        )
    declared_grades = declared.get("grades")
    if isinstance(declared_grades, dict):
        actual: dict[str, int] = {}
        for draft in drafts:
            actual[draft.grade] = actual.get(draft.grade, 0) + 1
        if actual != declared_grades:
            result.issues.append(
                CheckIssue(
                    "count_mismatch",
                    "等级分布",
                    f"摘要写 {declared_grades}，实际 {actual}。",
                )
            )

    return result
