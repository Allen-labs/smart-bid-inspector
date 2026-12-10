"""内置知识种子：法规随代码装进知识库，一条条文一段，开箱可检索；重复启动不重复装。"""

from __future__ import annotations

import copy
import re
from datetime import date

import pytest
import yaml
from sqlalchemy import select, update

from app.core import db
from app.inspection.tools import ToolRunner
from app.knowledge import items as item_service
from app.knowledge import recall
from app.knowledge import rules as rule_service
from app.knowledge import seeds as knowledge_seeds
from app.knowledge.models import KnowledgeItem, KnowledgeVersion

DIGITS = dict(zip("零一二三四五六七八九", range(10), strict=True))
MANUAL_MARK = "（人工修订）"
SAME = {"created": 0, "updated": 0, "kept": 0, "rules_created": 0, "rules_refreshed": 0}


def _article_number(clause_no: str) -> int | None:
    match = re.fullmatch(r"第([一二三四五六七八九十百零]+)条", clause_no)
    if not match:
        return None
    section = number = 0
    for char in match.group(1):
        if char in DIGITS:
            number = DIGITS[char]
        elif char == "十":
            section += (number or 1) * 10
            number = 0
        elif char == "百":
            section += (number or 1) * 100
            number = 0
    return section + number


async def _seeded(key: str) -> tuple[KnowledgeItem, str]:
    """按来源标识取一部种子法规和它已发布的正文。"""
    async with db.session_factory()() as session:
        item = (
            await session.execute(select(KnowledgeItem).where(KnowledgeItem.origin == knowledge_seeds.origin_of(key)))
        ).scalars().one()
        version = await session.get(KnowledgeVersion, item.published_version_id)
        return item, version.content


def test_only_verified_regulations_with_clauses_are_seeded():
    regulations = knowledge_seeds.load_regulations()
    assert len(regulations) >= 18
    keys = [regulation["key"] for regulation in regulations]
    assert len(keys) == len(set(keys))
    for regulation in regulations:
        key = regulation["key"]
        assert regulation["verified"] and regulation["clauses"], key
        assert str(regulation["source_url"]).startswith("http") and regulation["source"], key
        numbers = [clause["clause_no"] for clause in regulation["clauses"]]
        # 条文编号不重复；只有通知的第三条按段落分成三段，共用一个条号
        assert len(numbers) == len(set(numbers)) or key == "caiku38", key
        text_of = {number: "".join(c["text"] for c in regulation["clauses"] if c["clause_no"] == number) for number in set(numbers)}
        for number, text in text_of.items():
            # 条文里带着自己的条号；通知类文件的条文编号写成“第一条第（八）项”，条文以“（八）”开头
            marker = re.search(r"（[一二三四五六七八九十]+）", number).group(0) if "第（" in number else number
            assert marker in text, f"{key} 的 {number} 条文里没有自己的条号"
        # 只有标题、没有正文的不能算取到了原文
        assert all(len(clause["text"]) >= 20 for clause in regulation["clauses"]), key


def test_law_articles_are_in_order():
    """法律、行政法规、部门规章的条文按条号从小到大排列，读起来跟原文一个顺序。"""
    for regulation in knowledge_seeds.load_regulations():
        if regulation["legal_level"] not in {"法律", "行政法规", "部门规章"}:
            continue
        numbers = [_article_number(clause["clause_no"]) for clause in regulation["clauses"]]
        assert None not in numbers and numbers == sorted(numbers), regulation["key"]


def test_segments_keep_the_article_number():
    """一条条文切成几段时，每一段都带着条号：单独被检索到也知道出自哪一条。"""
    long_article = "第五十五条 评审因素的设定应当与投标人所提供货物服务的质量相关。" + "价格分应当采用低价优先法计算。" * 60
    pieces = knowledge_seeds.clause_segments("第五十五条", long_article)
    assert len(pieces) > 1
    assert pieces[0].startswith("第五十五条 ")
    assert all(piece.startswith("第五十五条（续）") for piece in pieces[1:])
    assert all(len(piece) <= knowledge_seeds.SEGMENT_GOAL + 60 for piece in pieces)
    segments = knowledge_seeds.regulation_segments([{"clause_no": "第三十二条", "text": "第三十二条 投标人不得相互串通投标报价。"}])
    assert len(segments) == 1 and segments[0].clause_no == "第三十二条" and segments[0].text.startswith("第三十二条 ")


async def test_builtin_regulations_are_installed_and_searchable(client):
    expected = {regulation["key"] for regulation in knowledge_seeds.load_regulations()}
    async with db.session_factory()() as session:
        items = list(
            (
                await session.execute(
                    select(KnowledgeItem).where(
                        KnowledgeItem.collection == "regulation", KnowledgeItem.origin.like("seed:regulation:%")
                    )
                )
            ).scalars()
        )
        assert {item.origin.removeprefix("seed:regulation:") for item in items} == expected
        assert all(item.published_version_id and item.layer == "shared" for item in items)
        # 生效期已过的旧规定装进库里是已废止：查得到来龙去脉，但不作为现行依据
        expired = next(item for item in items if item.origin.endswith("jinhu330"))
        assert expired.status == "deprecated" and expired.effective_to is not None
        # 先把缺的补齐（前面的用例可能清过知识库），再跑一次：重复服用什么都不动
        await knowledge_seeds.apply(session)
        assert await knowledge_seeds.apply(session) == SAME
        # 规则包里的每一条规则在规则库里都有已发布的条目
        present = set(await rule_service.library(session))
        assert {"A1-01", "A1-05", "A3-08", "B1-01", "B5-01", "B5-02", "B8-01", "B10-01"} <= present
        # 改过名的规则，老库里的条目标题还是旧名称，也认得
        assert rule_service.code_of("要求进入本地供应商库或名录库", None) == "A1-05"

    async def search(query: str) -> list[dict]:
        response = await client.post("/api/knowledge/search", json={"query": query, "collections": ["regulation"], "limit": 10})
        assert response.status_code == 200, response.text
        return response.json()

    found = await search("投标保证金从同一单位或者个人的账户转出")
    assert any(row["clause_no"] in {"第三十七条", "第四十条"} for row in found), found
    found = await search("评分畸高、畸低")
    assert any(row["clause_no"] == "第六十四条" and "政府采购货物和服务招标投标管理办法" in row["title"] for row in found)
    found = await search("串通投标案 立案追诉标准 中标项目金额 四百万元")
    assert any(row["clause_no"] == "第六十八条" for row in found), [(row["title"], row["clause_no"]) for row in found]


async def test_expired_regulation_is_not_returned_as_current_law(client):
    async with db.session_factory()() as session:
        current = await recall.search(session, query="外省市进沪建设工程企业信息报送", collections=["regulation"], top_k=5)
        assert not any("外省市进沪" in row["title"] for row in current)
        historical = await recall.search(
            session, query="外省市进沪建设工程企业信息报送", collections=["regulation"], top_k=5, at=date(2018, 1, 1)
        )
        assert any("外省市进沪" in row["title"] for row in historical)


async def test_analysis_tool_reads_whole_articles(client):
    """分析时模型检索法规，拿到的是整条条文与出处；检索不到如实说没有。"""
    runner = ToolRunner(session_factory=db.session_factory())
    result = await runner.search_regulation("不同投标人的投标文件由同一单位或者个人编制")
    assert result["insufficient"] is False
    tops = [item for item in result["items"] if item["clause_no"] == "第四十条"]
    assert tops and "视为投标人相互串通投标" in tops[0]["text"] and tops[0]["title"]
    assert (await runner.search_regulation("量子纠缠的烘焙配方"))["insufficient"] is True


async def test_seed_update_republishes_only_untouched_regulations(client, monkeypatch, tmp_path):
    regulations = copy.deepcopy(knowledge_seeds.load_regulations())
    target = next(regulation for regulation in regulations if regulation["key"] == "zfcg_fa")
    changed = tmp_path / "regulations.yaml"

    def write_seed() -> None:
        changed.write_text(yaml.safe_dump({"items": regulations}, allow_unicode=True), encoding="utf-8")

    target["clauses"][0]["text"] += "（测试修订）"
    write_seed()
    monkeypatch.setattr(knowledge_seeds, "SEED_FILE", changed)
    async with db.session_factory()() as session:
        assert await knowledge_seeds.seed_regulations(session) == {"created": 0, "updated": 1, "kept": 0}
        # 再跑一次：内容已经一致，什么都不动
        assert await knowledge_seeds.seed_regulations(session) == {"created": 0, "updated": 0, "kept": 0}
    _item, content = await _seeded("zfcg_fa")
    assert "（测试修订）" in content

    # 有人在库里改过这部法规：种子的更新不覆盖用户的内容
    target["clauses"][0]["text"] += "（第二次修订）"
    write_seed()
    async with db.session_factory()() as session:
        item, content = await _seeded("zfcg_fa")
        await session.execute(
            update(KnowledgeVersion).where(KnowledgeVersion.id == item.published_version_id).values(content=content + MANUAL_MARK)
        )
        await session.commit()
        assert await knowledge_seeds.seed_regulations(session) == {"created": 0, "updated": 0, "kept": 1}
    _item, content = await _seeded("zfcg_fa")
    assert "（第二次修订）" not in content and "（测试修订）" in content



async def test_new_pack_rule_is_created_even_after_a_commit(client):
    """规则包新增一条规则时能补建并发布。

    这条是回归：补建内部会 commit，已加载的条目对象随之过期；若之后还访问它们的属性，
    异步上下文会报 MissingGreenlet，整个知识库种子装载失败（以前 53 条都在库里，从未走到补建分支）。
    """
    async with db.session_factory()() as session:
        library = await rule_service.library(session)
        code = "B3-07"
        if code in library:
            item, _content = library[code]
            await session.execute(
                update(KnowledgeVersion).where(KnowledgeVersion.id == item.published_version_id).values(content="占位")
            )
            await session.delete(item)
            await session.commit()
        result = await rule_service.ensure_pack_rules(session)
        assert result["created"] >= 1
        # 补建后重新读：新规则在库里、已发布、正文是规则包结构
        library = await rule_service.library(session)
        assert "B3-07" in library and "B3-08" in library
        _item, content = library["B3-07"]
        assert "申报" in content or "B3-07" in content
        # 再跑一次不重复建
        again = await rule_service.ensure_pack_rules(session)
        assert again["created"] == 0


async def test_pack_rule_refresh_follows_the_pack_and_respects_user_edits(client, monkeypatch):
    """系统种的规则条目：内容跟规则包不一样就按规则包刷新；用户维护过内容的条目不动。"""
    async with db.session_factory()() as session:
        assert await rule_service.ensure_pack_rules(session) == {"created": 0, "refreshed": 0}
        # 把一条系统种的规则正文改成旧内容：下一次启动按规则包刷新
        code = "B3-06"
        item, _content = (await rule_service.library(session))[code]
        await session.execute(
            update(KnowledgeVersion).where(KnowledgeVersion.id == item.published_version_id).values(content="旧正文")
        )
        await session.commit()
        assert await rule_service.ensure_pack_rules(session) == {"created": 0, "refreshed": 1}
        _item, content = (await rule_service.library(session))[code]
        assert "旧正文" not in content and "第六十四条" not in content and "报价呈规律性差异" in content
        # 标成用户维护过的：规则包再怎么变也不动它
        edited_item, _edited_content = (await rule_service.library(session))["B4-01"]
        await session.execute(
            update(KnowledgeVersion)
            .where(KnowledgeVersion.id == edited_item.published_version_id)
            .values(content="用户维护的正文", created_by="test-admin")
        )
        await session.commit()
        assert await rule_service.ensure_pack_rules(session) == {"created": 0, "refreshed": 0}
        assert (await rule_service.library(session))["B4-01"][1] == "用户维护的正文"


MANUAL_MARK = "（人工修订）"


async def test_regulation_detail_lists_rules_that_cite_it(client):
    """一部法规被哪些规则引用：按规则依据里的法规名称去找。"""
    async with db.session_factory()() as session:
        item, _content = await _seeded("ling87")
        related = {rule.id for rule in await item_service.related_rules(session, item)}
        cited = set()
        for code, (rule_item, _rule_content) in (await rule_service.library(session)).items():
            if rule_item.id in related:
                cited.add(code)
        assert {"A3-01", "A6-05", "B1-01", "B5-01", "B5-02"} <= cited
        # 规则已经换过依据的，不再算到旧依据的法规名下
        assert "B8-01" not in cited


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("不同投标人的投标保证金从同一账户转出，怎么规定", {"第三十七条", "第四十条"}),
        ("评标专家打分畸高畸低", {"第六十四条"}),
        ("单位负责人为同一人或者存在控股、管理关系", {"第三十四条", "第十八条"}),
        ("投标人相互串通投标报价情节严重", {"第二百二十三条", "第三十二条", "第三十九条"}),
    ],
)
async def test_regulation_recall_finds_the_right_article(client, query, expected):
    async with db.session_factory()() as session:
        rows = await recall.recall(session, query, collections=["regulation"], top_k=5)
    assert any(row["clause_no"] in expected for row in rows), (query, [(row["title"], row["clause_no"]) for row in rows])
