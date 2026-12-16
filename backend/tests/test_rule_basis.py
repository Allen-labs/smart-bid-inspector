"""规则依据与法规库的一致性：每条规则引用的法规、条文，都要在法规种子里找到对应的原文。

依据是写给复核人员看的，也是模型意见的落点。规则包与法规种子分别维护，靠这条测试对齐：
法规改名、条文调整、规则换依据，任何一边动了而另一边没跟上，测试就过不了。
"""

from __future__ import annotations

import re

from app.inspection.mid import MID
from app.inspection.rules import load_mid_config, load_pre_rules
from app.knowledge import seeds as knowledge_seeds
from app.knowledge.basis import ARTICLE, DOCUMENT_NO, ITEM, TITLE, clause_text, parse_articles, split_basis
from app.knowledge.items import REGULATION_ALIASES

# 没有法规依据的三条规则：判断靠合理性（既有系统、接口兼容、兼投兼中），不对应某一条条文。
# 新增没有依据的规则时要进来登记，逼着写规则的人想清楚依据在哪里。
NO_BASIS = {"A1-06", "A5-06", "A7-02"}
# 原文还没核对、暂时不能装进法规库的文件：规则可以引用，但必须写明“原文待核对”。
UNVERIFIED = {"A1-03": "沪建建管〔2020〕384 号"}


def _regulations() -> dict[str, dict]:
    """法规名称（全称、去掉国名前缀的简称、文号别名）→ 种子条目。"""
    index: dict[str, dict] = {}
    for regulation in knowledge_seeds.load_regulations():
        title = regulation["title"]
        names = {title, title.removeprefix("中华人民共和国")}
        names.update(REGULATION_ALIASES.get(title, ()))
        for name in names:
            if len(name) >= 4:
                index[name] = regulation
    return index


def _check(rule_id: str, basis: str, statutory: bool) -> None:
    index = _regulations()
    unverified = UNVERIFIED.get(rule_id)
    if basis == "—":
        assert rule_id in NO_BASIS, f"{rule_id} 没写法规依据"
        return
    texts: list[str] = []
    for title, _number, articles in split_basis(basis):
        regulation = index.get(title)
        assert regulation is not None, f"{rule_id} 引用的法规不在法规种子里：《{title}》"
        refs = parse_articles(articles)
        assert refs, f"{rule_id} 引用《{title}》时没有写到条文"
        for article, item in refs:
            text = clause_text(regulation, article, item)
            where = f"第{article or ''}条{f'第（{item}）项' if item else ''}"
            assert text is not None, f"{rule_id} 引用的条文在《{title}》里找不到：{where}"
            texts.append(text)
    # 依据里除了法规名称、文号、条文和分隔符，不能有别的内容，或者只能是一位明确写着待核对的文件
    rest = basis
    for pattern in (TITLE, ARTICLE, ITEM, DOCUMENT_NO):  # 先摘条文，再摘文号括注，免得括注把“第（七）项”的括号先摘掉
        rest = pattern.sub("", rest)
    if unverified:
        assert unverified in basis and "原文待核对" in basis, f"{rule_id} 引用的文件还没核对原文，依据里要写明"
        rest = rest.replace(unverified, "")
    assert re.fullmatch(r"[、\s]*", rest), f"{rule_id} 的依据里有没被识别的内容：{rest}"
    if statutory:
        # 标成法定情形的规则，引用的条文中至少有一处写明属于串通或者投标无效
        assert any("串通" in text or "无效" in text for text in texts), f"{rule_id} 标为法定情形，但引用的条文讲不到串通或投标无效"


def test_pre_rules_cite_articles_that_exist():
    for rule in load_pre_rules():
        _check(rule.id, rule.basis, statutory=False)


def test_mid_rules_cite_articles_that_exist():
    for code, rule in load_mid_config().rules.items():
        _check(code, rule.basis, statutory=bool(rule.statutory))


def test_category_names_use_the_product_vocabulary():
    """类别名会原样显示在界面上：统一叫投标人，不混用别的称呼。"""
    names = [rule.category_name for rule in load_pre_rules()] + [rule.category_name for rule in load_mid_config().rules.values()]
    rule_names = [rule.name for rule in load_pre_rules()] + [rule.name for rule in load_mid_config().rules.values()]
    assert names and not any("供应商" in name or "投标单位" in name for name in names + rule_names)


def test_scoring_clues_take_basis_from_the_pack():
    """评标打分线索的依据跟着规则包走：评分畸高畸低、分值汇总错误对应的是第六十四条。"""
    for code in ("B5-01", "B5-02"):
        rule = MID.rules[code]
        assert "第六十四条" in rule.basis and "第四十条" not in rule.basis
        assert rule.category_name == "评标打分异常"
