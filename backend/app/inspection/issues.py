"""问题清单：这次审查卡在哪、什么没核、下一步做什么。

数据全部来自已经落库的汇总与步骤明细，不另做判断。每条写清卡在哪、影响什么、去哪里处理；
没有下一步可做的只列出来，让人知道这块没查。
"""

from __future__ import annotations

KIND_LABEL = {
    "material": "材料缺失",
    "external": "需外部核验",
    "scanned": "扫描件",
    "parse": "解析失败",
    "model": "模型研判",
    "single": "只有一家投标",
    "range": "未核事项",
}

IMPACT = {
    "material": "相关比对没有做，结论只覆盖已有材料。",
    "external": "关联关系与历史行为没有核实，不能据此排除围标串标。",
    "scanned": "识别或未识别的页都不在可靠的文字检查范围内。",
    "parse": "这份材料的内容不在已查范围内。",
    "model": "这些条款只有规则结论，没有语义研判。",
    "single": "项目暂无法评级，没有做跨主体判断。",
    "range": "这一块本次没有查，结论不覆盖它。",
}


def _issue(kind: str, title: str, detail: str = "", action: dict | None = None) -> dict:
    return {
        "kind": kind,
        "kind_label": KIND_LABEL.get(kind, kind),
        "title": title[:200],
        "detail": detail[:300],
        "impact": IMPACT.get(kind, ""),
        "action": action,
    }


def build(run, summary: dict, steps) -> list[dict]:
    """run 是运行记录，summary 是它的汇总，steps 是步骤（按顺序）。"""
    to_project = {"label": "回到项目补充材料", "to": f"/projects/{run.project_id}"}
    to_manual = {"label": "转人工核验", "to": f"/sources?project={run.project_id}"}
    issues: list[dict] = []

    for note in summary.get("notes") or []:
        kind, action = "range", None
        if note.startswith("缺平台数据") or note.startswith("缺招标资料"):
            kind, action = "material", to_project
        elif note.startswith("未接入"):
            kind, action = "external", to_manual
        elif "没有文本层" in note or "识别" in note:
            kind = "scanned"
        issues.append(_issue(kind, str(note), action=action))

    if "只有一家" in (summary.get("rating_reason") or ""):
        issues.append(_issue("single", "只有一家投标文件，没有做跨主体判断", summary.get("rating_reason") or ""))

    for step in steps:
        detail = step.detail or {}
        # 解析步骤的“失败”是文件清单；研判步骤的“失败”是次数
        failed = detail.get("失败")
        for item in failed if isinstance(failed, list) else []:
            if isinstance(item, dict) and item.get("文件"):
                issues.append(
                    _issue("parse", f"文件解析失败：{item['文件']}", str(item.get("原因") or ""), to_project)
                )
        not_judged = int(detail.get("未研判") or 0)
        failed = int(failed or 0) if isinstance(failed, int) else 0
        overflow = int(detail.get("超上限只出规则结论") or 0)
        if failed:
            issues.append(
                _issue(
                    "model",
                    f"模型研判有 {failed} 次调用失败",
                    "失败的条款退回规则结论，并在线索里标明“未经模型研判”。",
                )
            )
        if not_judged and step.key == "judge":
            issues.append(
                _issue("model", f"有 {not_judged} 条候选没有送模型研判", "连续失败后模型被停用，或并发中未能完成。")
            )
        if overflow:
            issues.append(
                _issue(
                    "model",
                    f"有 {overflow} 条候选超出单次研判上限",
                    "只给了规则结论。可以缩小材料范围后重新运行，或人工核对这些条款。",
                )
            )
        if step.status == "failed":
            issues.append(_issue("parse", f"步骤“{step.name}”失败", "这次运行没有完成，可以重新运行。", to_project))
    return issues
