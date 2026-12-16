"""项目级研判与关联组评级：把线索连起来看，并且每条推理都要有出处。

对应巡检 SOP 的三条要求：线索要连成关联图谱再评级；同一事实的多处副本只算一条依据；
未经核实的话不能写成结论。
"""

from __future__ import annotations

from app.external import relations
from app.inspection import external_clues, mid, synthesis
from app.inspection.common import Draft
from app.inspection.mid import Evidence


def _clue(rule_id: str, names: list[str], grade: str = "重点核查", *, key: str = "", origin: str = "document") -> Draft:
    category = rule_id.split("-")[0]
    rule = mid.MID.rules.get(rule_id)
    return Draft(
        rule_id=rule_id,
        category=category,
        category_name=category,
        title=f"{rule_id} 线索",
        grade=grade,
        basis="",
        reason="",
        # 引擎出线索时带着规则包里的强度；评级按这个强度认法定强证据
        rule_strength=rule.strength if rule else "weak",
        evidence=[Evidence(f"d{i}", "x.docx", bidder_id=f"b{i}", bidder_name=name, page_no=0, bbox=None, quote="")
                  for i, name in enumerate(names)],
        fact_key=key,
        origin=origin,
    )


def test_clues_are_rated_as_one_group_not_pair_by_pair():
    """甲乙、乙丙、甲丙各有线索：三家是一组。拆成两两一对，每一对都够不上最高档。"""
    drafts = [
        _clue("B1-01", ["甲公司", "乙公司"]),  # 法定强证据
        _clue("B2-03", ["乙公司", "丙公司"]),  # 主体关联
        _clue("B3-06", ["甲公司", "丙公司"], "疑似异常"),
    ]
    rating, reason = mid._rate(drafts, 3, True)
    assert rating == "重点核查"
    assert "甲公司、乙公司、丙公司" in reason


def test_entity_relations_alone_reach_suspected_not_top_grade():
    """文档干净、只有企业关联：多项主体关联并存是疑似异常，没有行为证据就不该到重点核查。"""
    edge = {"kind": "controller", "label": "同一实际控制人", "shared": [{"left": "周某", "right": "周某"}],
            "sources": ["qcc-open", "qcc-open"], "as_of": ["2026-12-01", "2026-12-01"]}
    control, _ = external_clues._control([edge], ("b1", "坤元公司"), ("b2", "鼎立公司"))
    address_edge = {**edge, "kind": "address", "label": "同一注册地址", "shared": [{"left": "宜山路 700 号", "right": "宜山路 700 号"}]}
    address, _ = external_clues._single(address_edge, "address", ("b2", "鼎立公司"), ("b3", "衡通公司"))
    assert control.rule_id == "B6-01" and control.grade == "重点核查"
    assert "周某" in control.evidence[0].quote and control.evidence[1].bidder_name == "鼎立公司"
    assert control.origin == "external" and mid._needs_model(control) is False  # 不逐条送模型

    rating, reason = mid._rate([control, address], 3, True)
    assert rating == "疑似异常"
    assert "法定" not in reason
    assert "坤元公司、鼎立公司、衡通公司" in reason  # 三家连成一组


def test_one_relation_is_only_a_watch_item():
    edge = {"kind": "address", "label": "同一注册地址", "shared": [{"left": "宜山路 700 号", "right": "宜山路 700 号"}],
            "sources": ["qcc-open", "qcc-open"], "as_of": ["2026-12-01", "2026-12-01"]}
    draft, _ = external_clues._single(edge, "address", ("b1", "鼎立公司"), ("b2", "衡通公司"))
    assert mid._rate([draft], 2, True)[0] == "一般关注"


def test_missing_platform_table_no_longer_blocks_rating():
    """缺平台导出表不再拒绝评级：已查范围内没有线索就是未发现异常，并把没核的部分写出来。"""
    rating, reason = mid._rate([], 3, False)
    assert rating == "未发现异常"
    assert "缺平台导出表" in reason
    assert mid._rate([], 1, True)[0] == "暂无法评级"  # 只有一家仍然不做跨主体判断


def test_repeated_co_bidding_needs_a_price_pattern_for_top_grade():
    edge = {"kind": "co_bid", "label": "历史共同投标", "sources": ["qcc-open", "qcc-open"], "as_of": ["2026-12-01", "2026-12-01"],
            "shared": [{"left": "2025年A项目", "right": "2025年A项目"}, {"left": "2025年B项目", "right": "2025年B项目"}]}
    left, right = ("b1", "嘉禾物业"), ("b2", "安泰物业")
    assert external_clues._history({**edge, "shared": edge["shared"][:1]}, left, right, []) is None  # 只共同参投过一次不报
    plain = external_clues._history(edge, left, right, [])
    priced = external_clues._history(edge, left, right, [_clue("B3-06", ["嘉禾物业", "安泰物业"], "疑似异常")])
    assert plain is not None and plain[0].rule_id == "B8-01" and plain[0].grade == "疑似异常"
    assert priced is not None and priced[0].grade == "重点核查" and "报价呈规律性差异" in priced[0].reason


def test_history_projects_are_split_and_blanks_ignored():
    assert relations.split_projects(["2025年A项目；2025年B项目", "无", "—", ""]) == ["2025年A项目", "2025年B项目"]


def test_synthesis_drops_reasoning_without_evidence():
    """模型给的推理：引用对得上的留下，引用越界的剔掉，完全没有依据的不进结论。"""
    drafts = [_clue("B1-01", ["甲公司", "乙公司"]), _clue("B3-06", ["甲公司", "丙公司"], "疑似异常")]
    data = {
        "headline": "甲公司与乙公司疑似协同。",
        "points": [
            {"text": "两家文档作者相同 [1]", "clues": [1]},
            {"text": "报价有规律", "clues": [2, 9]},  # 9 号线索不存在
            {"text": "听起来像是早就商量好的", "clues": []},  # 没有依据
        ],
        "groups": [
            {"parties": ["甲公司", "乙公司"], "chain": "作者相同", "assessment": "", "next": ""},
            {"parties": ["甲公司"], "chain": "只有一方", "assessment": "", "next": ""},  # 不足两方
            {"parties": ["甲公司", "不存在公司"], "chain": "有编造的公司", "assessment": "", "next": ""},
        ],
        "search_suggestions": [
            {"target": "甲公司", "query": "甲公司 中标", "why": "查历史"},
            {"target": "不存在公司", "query": "x", "why": "编造的对象"},
        ],
    }
    cleaned, dropped = synthesis._clean(data, drafts, "mid")
    assert [point["clues"] for point in cleaned["points"]] == [[1], [2]]
    assert dropped == 1
    assert [group["parties"] for group in cleaned["groups"]] == [["甲公司", "乙公司"]]
    assert [item["target"] for item in cleaned["search_suggestions"]] == ["甲公司"]


def test_synthesis_references_use_finding_ids_without_changing_display_numbers():
    """新运行的展示序号仍是模型的 [n]，另存一一对应的 Finding.id；无效序号两边都丢掉。"""
    drafts = [_clue("B1-01", ["甲公司", "乙公司"]), _clue("B1-01", ["甲公司", "丙公司"], "疑似异常")]
    drafts[0].finding_id = "finding-first"
    drafts[1].finding_id = "finding-second"
    # 同规则、同标题也不能靠标题或规则号猜引用目标。
    drafts[1].title = drafts[0].title

    rows = synthesis.describe(drafts)
    assert [row["finding_id"] for row in rows] == ["finding-first", "finding-second"]
    cleaned, dropped = synthesis._clean(
        {
            "headline": "两家需合并核查。",
            "points": [{"text": "第一项与第二项相互印证 [1]", "clues": [2, 99]}],
            "groups": [],
        },
        drafts,
        "mid",
    )

    assert dropped == 0
    assert cleaned["points"] == [
        {"text": "第一项与第二项相互印证 [1]", "clues": [1, 2], "finding_ids": ["finding-first", "finding-second"]}
    ]


def test_synthesis_without_finding_ids_keeps_the_legacy_shape():
    """历史 Draft 没有 finding_id：输出仍只有 text/clues，不能凭空制造 ID。"""
    drafts = [_clue("B1-01", ["甲公司", "乙公司"])]
    drafts[0].finding_id = None  # 显式模拟功能上线前保存的草稿，而不是当前引擎的新默认值
    assert "finding_id" not in synthesis.describe(drafts)[0]
    cleaned, _ = synthesis._clean(
        {"headline": "旧运行", "points": [{"text": "作者相同 [1]", "clues": [1]}], "groups": []},
        drafts,
        "mid",
    )
    assert cleaned["points"] == [{"text": "作者相同 [1]", "clues": [1]}]


def test_synthesis_without_clues_states_the_checked_scope():
    summary = {
        "coverage": [
            {"category": "B1", "name": "同人编制", "status": "已核", "missing": "", "findings": 0},
            {"category": "B6", "name": "股东关联", "status": "未核", "missing": "缺企业登记信息", "findings": 0},
        ],
        "notes": ["缺企业登记信息"],
    }
    result = synthesis._scope_only(summary, {"stage": "mid", "clues": [], "model": None, "latency_ms": 0, "dropped": 0})
    assert result["available"] is False
    assert result["headline"] == "已查范围内未发现围标串标线索。"
    assert "已核：同人编制" in result["points"][0]["text"]
    assert "未核：股东关联（缺企业登记信息）" in result["points"][1]["text"]


def _coverage(analysed: int) -> list[dict]:
    names = ["同人编制", "联系人一致", "文件异常一致", "文件相互混装", "保证金同源", "股东关联", "评标打分异常", "约定特定中标", "陪标"]
    return [
        {"category": f"B{index + 1}", "name": name, "status": "已核" if index < analysed else "未核"}
        for index, name in enumerate(names)
    ]


def test_scope_marks_preliminary_when_several_traits_are_unchecked():
    """只传投标文件：八项里只核得到三项，标为初步分析，并列出没核的那几项。"""
    scope = mid._scope_of(_coverage(3))
    assert scope["level"] == "preliminary"
    assert scope["analysed"] == 3
    assert scope["total"] == 9
    assert "保证金同源" in scope["missing_names"]


def test_scope_is_complete_when_most_traits_are_checked():
    """材料基本齐全（只差一两项）算完整分析，不能把正常项目标成初步分析。"""
    scope = mid._scope_of(_coverage(7))
    assert scope["level"] == "complete"
    assert len(scope["missing_names"]) == 2


def test_clean_verdict_states_the_scope_and_does_not_claim_no_problem():
    """没发现线索时，理由要写清只覆盖哪几项，并说明不代表项目没有问题。

    只传投标文件也能出初步结论（用户要的是这个），但不能让人把“没查”读成“没问题”。
    """
    scope = mid._scope_of(_coverage(3))
    reason = mid._with_scope("未发现异常", "已查范围内未发现围标串标线索。", scope)
    assert "3/9 项已核" in reason
    assert "不代表项目没有问题" in reason
    assert "保证金同源" in reason  # 没核的项要点名


def test_rated_findings_keep_their_conclusion_with_a_short_gap_note():
    """已经有线索、定了级的项目：只在理由后补一句没核项，不冲淡结论。"""
    scope = mid._scope_of(_coverage(4))
    reason = mid._with_scope("疑似异常", "多项线索并存。", scope)
    assert reason.startswith("多项线索并存。")
    assert "因缺资料未核" in reason
