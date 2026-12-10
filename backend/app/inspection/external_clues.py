"""外部事实变成线索：企业关联（B6-01）与历史共同投标（B8-01）。

实体服务回答“谁和谁有关系”；这里把它的答案翻译成一条条能评级、能回到来源的线索，并进项目评级。
在这之前，这两条规则只写在规则包里、从未执行：关系线索单独摆在一边，不参与风险等级。

- 控制关系（同一股东、同一实际控制人、同一负责人）合成一项事实：同一个人往往身兼数职，
  拆开算会把一条依据数成三条；
- 同一联系电话、同一注册地址各算一项；
- 历史共同投标按项目数分档：只共同参投过一次不报（同一区域、同一行业的供应商参加同一批项目很常见），
  多次并存才列为线索，再叠加本次报价有规律才抬到最高档。

每条线索的证据指向它的来源（哪个检索源、数据截至哪天），摘录里写明两家的登记内容。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.external import relations
from app.external.models import LEVEL_UNVERIFIED, ExternalFact
from app.inspection.common import Draft, Evidence
from app.inspection.mid import MID

CONTROL_KINDS = ("shareholder", "controller", "legal_person")
# 事实细类 → 线索标题的说法、等级
SINGLE_KINDS = {"phone": ("联系电话相同", "疑似异常"), "address": ("注册地址相同", "疑似异常")}
REPEAT_PROJECTS = 2  # 共同参投达到几个项目才算“跨项目反复出现”


def _rule(rule_id: str, fallback_category: str, fallback_name: str) -> dict[str, str]:
    rule = MID.rules.get(rule_id)
    if rule is None:
        return {"category": fallback_category, "category_name": fallback_name, "basis": ""}
    return {"category": rule.category, "category_name": rule.category_name, "basis": rule.basis}


def _origin(edge: dict) -> str:
    source = edge["sources"][0] or "企业信息"
    as_of = edge["as_of"][0]
    return f"企业信息（{source}，数据截至 {as_of}）" if as_of else f"企业信息（{source}）"


def _side(names: dict[str, str], bidder_id: str) -> tuple[str, str]:
    return bidder_id, names.get(bidder_id, bidder_id)


def _draft(
    rule_id: str,
    fact_key: str,
    title: str,
    grade: str,
    left: tuple[str, str],
    right: tuple[str, str],
    quotes: tuple[str, str],
    origin: str,
    *,
    fact: str,
    reason: str,
    other: str,
    suggestion: str,
    confidence: float,
) -> tuple[Draft, str]:
    meta = _rule(rule_id, rule_id.split("-")[0], "")
    source_id = f"external:{left[0]}:{right[0]}:{fact_key}"
    def side(bidder: tuple[str, str], quote: str) -> Evidence:
        return Evidence(
            document_id=source_id,
            file_name=origin,
            bidder_id=bidder[0],
            bidder_name=bidder[1],
            page_no=0,
            bbox=None,
            quote=quote,
        )

    draft = Draft(
        rule_id=rule_id,
        category=meta["category"],
        category_name=meta["category_name"],
        title=title,
        grade=grade,
        basis=meta["basis"],
        reason=reason,
        fact=fact,
        evidence=[side(left, quotes[0]), side(right, quotes[1])],
        other_explanations=other,
        suggestion=suggestion,
        confidence=confidence,
        rule_strength="weak",
        fact_key=fact_key,
        origin="external",
    )
    return draft, source_id


def _control(items: list[dict], left: tuple[str, str], right: tuple[str, str]) -> tuple[Draft, str]:
    labels = "、".join(dict.fromkeys(edge["label"] for edge in items))

    def quote(side: str) -> str:
        parts = []
        for edge in items:
            values = [shared[side] for shared in edge["shared"]]
            parts.append(f"{edge['label']}：{'、'.join(values)}")
        return "；".join(parts)

    people = "、".join(dict.fromkeys(shared["left"] for edge in items for shared in edge["shared"]))
    return _draft(
        "B6-01",
        "control",
        f"{labels}：{left[1]}与{right[1]}",
        "重点核查",
        left,
        right,
        (quote("left"), quote("right")),
        _origin(items[0]),
        fact=f"{left[1]}与{right[1]}的{labels}相同（{people}）。",
        reason="两家投标人受同一自然人控制，属于主体关联；是否在本次投标中协同，还要看行为线索。",
        other="同一集团下的成员企业分别投标并不当然违规；关联关系本身不等于串通，需结合本次投标行为判断。",
        suggestion="核对两家本次投标的报价、编制人与方案有无协同；必要时请两家说明关联关系，以及是否属同一集团成员企业投标。",
        confidence=0.8,
    )


def _single(edge: dict, kind: str, left: tuple[str, str], right: tuple[str, str]) -> tuple[Draft, str]:
    title, grade = SINGLE_KINDS[kind]
    shown = [shared["left"] for shared in edge["shared"]]
    word = "电话" if kind == "phone" else "地址"
    return _draft(
        "B6-01",
        kind,
        f"{title}：{left[1]}与{right[1]}",
        grade,
        left,
        right,
        (f"{edge['label']}：{'、'.join(shown)}", f"{edge['label']}：{'、'.join(shown)}"),
        _origin(edge),
        fact=f"{left[1]}与{right[1]}登记的{word}相同（{'、'.join(shown)}）。",
        reason="两家投标人登记的联系方式或地址一致，存在关联可能。",
        other="代理记账、工商代办机构共用电话，或集中登记地（园区托管地址）都会造成相同，不必然是关联企业。",
        suggestion=f"核实这个{word}的归属：是投标人自己的，还是代办机构、集中登记地的；再查两家人员与账户有无往来。",
        confidence=0.6,
    )


def _history(edge: dict, left: tuple[str, str], right: tuple[str, str], doc_drafts: list[Draft]) -> tuple[Draft, str] | None:
    projects = [shared["left"] for shared in edge["shared"]]
    if len(projects) < REPEAT_PROJECTS:
        return None
    # 陪标要“跨项目重复”与“异常行为”互证：本次这一对报价有规律，才抬到最高档
    pair = {left[1], right[1]}
    priced = any(
        draft.rule_id == "B3-06" and pair <= {item.bidder_name for item in draft.evidence if item.bidder_name}
        for draft in doc_drafts
    )
    grade = "重点核查" if priced else "疑似异常"
    return _draft(
        "B8-01",
        "co_bid",
        f"跨项目反复共同参投：{left[1]}与{right[1]}",
        grade,
        left,
        right,
        (f"历史共同投标：{'；'.join(projects)}", f"历史共同投标：{'；'.join(projects)}"),
        _origin(edge),
        fact=f"{left[1]}与{right[1]}在 {len(projects)} 个历史项目中共同参投：{'；'.join(projects)}。",
        reason="同一组合跨项目反复出现" + ("，且本次两家报价呈规律性差异，两项互证。" if priced else "。"),
        other="同一区域、同一行业的供应商参加同一批项目很常见；共同参投本身不足以认定陪标。",
        suggestion="调取这些历史项目的中标结果与报价次序，核对是否固定组合、轮流中标；注明可查时段，缺失的记录单列。",
        confidence=0.65 if priced else 0.55,
    )


async def external_drafts(
    session: AsyncSession, project_id: str, names: dict[str, str], doc_drafts: list[Draft]
) -> tuple[list[Draft], dict[str, int]]:
    """项目下投标人之间的企业关联与历史共同投标，转成线索。

    names 是投标人编号到名称的对照；doc_drafts 是本次文档比对已有的线索，用来判断历史组合是否伴随报价规律。
    返回线索，以及这些线索证据指向的来源编号（页数 0，输出前自查据此放行）。
    """
    edges = await relations.project_relations(session, project_id)
    if not edges:
        return [], {}
    by_pair: dict[tuple[str, str], list[dict]] = {}
    for edge in edges:
        by_pair.setdefault((edge["source"], edge["target"]), []).append(edge)
    drafts: list[Draft] = []
    sources: dict[str, int] = {}
    for (left_id, right_id), items in sorted(by_pair.items()):
        if left_id not in names or right_id not in names:
            continue  # 事实对应的投标人已不在项目里
        left, right = _side(names, left_id), _side(names, right_id)
        control = [edge for edge in items if edge["kind"] in CONTROL_KINDS]
        made: list[tuple[Draft, str] | None] = []
        if control:
            made.append(_control(control, left, right))
        for kind in SINGLE_KINDS:
            edge = next((item for item in items if item["kind"] == kind), None)
            if edge is not None:
                made.append(_single(edge, kind, left, right))
        history = next((item for item in items if item["kind"] == "co_bid"), None)
        if history is not None:
            made.append(_history(history, left, right, doc_drafts))
        for item in made:
            if item is None:
                continue
            draft, source_id = item
            drafts.append(draft)
            sources[source_id] = 0
    return drafts, sources


async def fact_coverage(session: AsyncSession, project_id: str) -> dict[str, bool]:
    """这个项目有哪些外部事实可用：企业登记信息、历史投标记录。

    覆盖表据此决定“供应商关联关系”“陪标”两类是已核还是未核——有数据而没查出线索是“已核、未发现”，
    没数据才是“未核”。网页检索来的公开信息不在此列（等级是未核实，不能当作登记事实）。
    """
    rows = list(
        (
            await session.execute(
                select(ExternalFact).where(
                    ExternalFact.project_id == project_id, ExternalFact.level != LEVEL_UNVERIFIED
                )
            )
        ).scalars()
    )
    enterprise = False
    history = False
    for row in rows:
        facts = row.facts or {}
        if relations._values(facts, "shareholders") or relations._values(facts, "address"):
            enterprise = True
        if relations.split_projects(relations._values(facts, "co_bids")):
            history = True
    return {"enterprise": enterprise, "history": history}
