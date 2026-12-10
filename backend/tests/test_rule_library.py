"""规则库：规则包里的每一条规则，带上规则库里的启停、强度与真实命中；引擎按规则库执行。"""

from __future__ import annotations

from sqlalchemy import select

from app.core import db
from app.inspection import rule_state
from app.inspection.common import Draft
from app.inspection.rules import Rule
from app.knowledge import rules as rule_service
from app.knowledge.models import KnowledgeItem, KnowledgeVersion
from app.knowledge.rulepack import dump_rule


def _rule(code: str, strength: str = "weak") -> Rule:
    return Rule(id=code, category="A1", category_name="本地化", name=f"规则{code}", grade="重点关注", basis="", patterns=(), strength=strength)


def _draft(code: str, strength: str) -> Draft:
    return Draft(
        rule_id=code, category="B1", category_name="同人编制", title="线索", grade="疑似异常", basis="", reason="", rule_strength=strength
    )


def test_pre_rules_follow_the_library():
    rules = [_rule("A1-01", "strong"), _rule("A1-02", "weak"), _rule("A1-03", "weak")]
    states = rule_state.load({"A1-02": {"enabled": False}, "A1-01": {"strength": "weak"}, "A1-03": {"strength": "乱写"}})
    kept, applied = rule_state.apply_pre(rules, states)
    assert [rule.id for rule in kept] == ["A1-01", "A1-03"]
    assert [rule.strength for rule in kept] == ["weak", "weak"]  # 不认识的强度不采用
    assert rules[0].strength == "strong"  # 规则包原样不动
    assert applied == {"disabled": ["A1-02"], "strength": {"A1-01": "weak"}}
    assert rule_state.note(applied) == "规则库里停用了 1 条规则（A1-02），本次不参与分析；按规则库调整强度的 1 条（A1-01）。"


def test_unchanged_library_changes_nothing():
    drafts = [_draft("B1-01", "strong"), _draft("B3-06", "weak")]
    kept, applied = rule_state.apply_mid(drafts, rule_state.load({"B1-01": {"enabled": True, "strength": "strong"}}))
    assert kept == drafts
    assert applied == {"disabled": [], "strength": {}}
    assert rule_state.note(applied) is None


def test_mid_drafts_follow_the_library():
    drafts = [_draft("B1-01", "strong"), _draft("B3-06", "weak"), _draft("B3-06", "weak"), _draft("B6-01", "weak")]
    kept, applied = rule_state.apply_mid(drafts, rule_state.load({"B1-01": {"enabled": False}, "B3-06": {"strength": "strong"}}))
    assert [draft.rule_id for draft in kept] == ["B3-06", "B3-06", "B6-01"]
    assert [draft.rule_strength for draft in kept] == ["strong", "strong", "weak"]
    assert applied == {"disabled": ["B1-01"], "strength": {"B3-06": "strong"}}


def test_rule_code_comes_from_content_or_pack_name():
    content = dump_rule({"id": "B3-06", "name": "报价呈规律性差异", "grade": "疑似异常", "category": "B3"})
    assert rule_service.code_of("随便写的标题", content) == "B3-06"
    # 早期种进去的招标文件规则是纯文字正文：按名称对回规则包
    assert rule_service.code_of("注册资本门槛", "第三条 不得以注册资本作为门槛") == "A3-01"
    assert rule_service.code_of("对不上的标题", None) is None


async def _seed_rule_item(title: str, content: str, **attributes) -> KnowledgeItem:
    """种一条规则条目。题目已有的（前面的接口用例可能已触发规则包补建）就改那一条，
    不另建同码条目——两条同码条目会让 rule_states 取到哪一条变得不确定。"""
    async with db.session_factory()() as session:
        item = (
            await session.execute(
                select(KnowledgeItem).where(
                    KnowledgeItem.collection == "rule",
                    KnowledgeItem.domain == "lighting-maintenance",
                    KnowledgeItem.title == title,
                )
            )
        ).scalars().first()
        if item is None:
            item = KnowledgeItem(collection="rule", layer="domain", domain="lighting-maintenance", title=title)
            session.add(item)
            await session.flush()
        for key, value in attributes.items():
            setattr(item, key, value)
        # 条目可能已有版本（前一用例种过）：版本号接着往下排，不能撞同一个 (item_id, version_no)
        last = (
            await session.execute(
                select(KnowledgeVersion.version_no)
                .where(KnowledgeVersion.item_id == item.id)
                .order_by(KnowledgeVersion.version_no.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        version = KnowledgeVersion(item_id=item.id, version_no=(last or 0) + 1, content=content, state="published")
        session.add(version)
        await session.flush()
        item.published_version_id = version.id
        await session.commit()
        return item


async def test_rule_states_read_the_published_library(client):
    plain = await _seed_rule_item("成立年限门槛", "纯文字正文")
    structured = await _seed_rule_item(
        "投标文件由同一账户制作",
        dump_rule({"id": "B1-09", "name": "投标文件由同一账户制作", "grade": "重点核查", "category": "B1"}),
        enabled=True,
        strength="strong",
    )
    async with db.session_factory()() as session:
        # 前面的接口用例可能调过 A3-03 的启停与强度：先把这一条摆回要验证的状态，
        # 断言的是“库里的状态被读出来”，不是“上一个用例留下了什么”。
        await rule_service.update_by_code(session, "A3-03", enabled=False, strength="weak", user=None)
        states = await rule_service.rule_states(session, "lighting-maintenance")
        # 停用的、调过强度的才需要引擎照做
        assert states["A3-03"] == {"enabled": False, "strength": "weak"}
        assert states["B1-09"] == {"enabled": True, "strength": "strong"}
        # 改启停要落到规则条目上
        changed = await rule_service.update_by_code(session, "A3-03", enabled=True, strength="strong", user=None)
        assert changed.id == plain.id
        again = await rule_service.rule_states(session, "lighting-maintenance")
        assert again["A3-03"] == {"enabled": True, "strength": "strong"}
        assert structured.id


async def test_rule_library_lists_every_pack_rule_with_real_state(client):
    listed = await client.get("/api/rules")
    assert listed.status_code == 200, listed.text
    body = listed.json()
    codes = {item["code"] for item in body["items"]}
    assert {"A3-01", "B1-01", "B8-01"} <= codes  # 规则包里有几条，规则库就有几条
    first = next(item for item in body["items"] if item["code"] == "B1-01")
    assert first["stage"] == "mid"
    assert first["strength"] in {"strong", "weak"}
    assert isinstance(first["enabled"], bool)
    assert first["hits"] >= 0
    assert first["basis"]

    updated = await client.put("/api/rules/B3-06", json={"strength": "strong"})
    assert updated.status_code == 200, updated.text
    assert updated.json()["strength"] == "strong"
    listed_again = (await client.get("/api/rules")).json()
    assert next(item for item in listed_again["items"] if item["code"] == "B3-06")["strength"] == "strong"
    # 收回改动，不影响其余测试
    restored = await client.put("/api/rules/B3-06", json={"strength": "weak"})
    assert restored.json()["strength"] == "weak"
    assert (await client.put("/api/rules/B9-99", json={"enabled": False})).status_code == 404