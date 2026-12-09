"""关联图谱：把投标文件审查线索整理成节点与边。

节点是投标人；边是两家投标人之间同一规则下的线索，带证据编号（线索编号），点开能回到线索与原文。
招标文件审查只有一个主体，不出图谱；被驳回的线索不进图谱。
平台数据里的线索（上传 IP、报价规律）证据上只有投标人名称，由调用方给名称到编号的对照表。
"""

from __future__ import annotations

from itertools import combinations

GRADE_RANK = {"重点核查": 0, "重点关注": 0, "疑似异常": 1, "疑似风险": 1, "一般关注": 2}


def _worst(current: str | None, grade: str) -> str:
    if current is None:
        return grade
    return grade if GRADE_RANK.get(grade, 9) < GRADE_RANK.get(current, 9) else current


def build(findings, bidder_ids: dict[str, str] | None = None) -> dict:
    """findings 是一次标中运行的线索；bidder_ids 是投标人名称到编号的对照。"""
    by_name = bidder_ids or {}
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}
    for finding in findings:
        if finding.review_status == "rejected":
            continue
        parties: list[str] = []
        names: dict[str, str] = {}
        for item in finding.evidence or []:
            bidder_id = item.get("bidder_id") or by_name.get(item.get("bidder_name") or "")
            if not bidder_id or bidder_id in parties:
                continue
            parties.append(bidder_id)
            names[bidder_id] = item.get("bidder_name") or bidder_id
        for bidder_id in parties:
            node = nodes.setdefault(
                bidder_id, {"id": bidder_id, "label": names[bidder_id], "findings": 0, "grade": None}
            )
            node["findings"] += 1
            node["grade"] = _worst(node["grade"], finding.grade)
        if len(parties) < 2:
            continue
        label = (finding.title or "").split("（")[0].strip() or finding.category_name
        for a, b in combinations(parties, 2):
            key = (finding.rule_id, a, b)
            edge = edges.get(key)
            if edge is None:
                edge = edges[key] = {
                    "id": f"{finding.rule_id}:{a}:{b}",
                    "source": a,
                    "target": b,
                    "rule_id": finding.rule_id,
                    "category": finding.category_name,
                    "label": label,
                    "grade": None,
                    "count": 0,
                    "evidence": [],
                    "titles": [],
                }
            edge["count"] += 1
            edge["evidence"].append(finding.id)
            edge["titles"].append(finding.title)
            edge["grade"] = _worst(edge["grade"], finding.grade)
    # 线索多的节点排前面；等级重的边排前面
    return {
        "nodes": sorted(nodes.values(), key=lambda node: (-node["findings"], node["label"])),
        "edges": sorted(edges.values(), key=lambda edge: (GRADE_RANK.get(edge["grade"], 9), -edge["count"])),
    }
