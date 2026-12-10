"""知识库的取值与中文名。界面文案一律按《产品用语表》：集合叫项目文档、企业资料、内部制度、法规、规则、标准、范例、案例、术语，
三层叫公用知识、领域知识、项目知识，状态叫草稿、待审、已发布、已废止、被替代。"""

from __future__ import annotations

# 集合：key 与界面上的名字。检索按集合过滤。
# 法规、规则、术语、案例、范例是随代码发布的依据与做法；项目文档、企业资料、内部制度是业务里持续沉淀的内部知识。
COLLECTIONS: dict[str, str] = {
    "document": "项目文档",
    "company": "企业资料",
    "policy": "内部制度",
    "regulation": "法规",
    "rule": "规则",
    "standard": "标准",
    "example": "范例",
    "case": "案例",
    "term": "术语",
}

# 三层：越具体越优先，项目高于领域高于公用。
LAYERS: dict[str, str] = {"shared": "公用知识", "domain": "领域知识", "project": "项目知识"}

# 层级权重：与《知识库体系设计》6.2 的合并排序一致。
LAYER_WEIGHTS: dict[str, float] = {"project": 1.3, "domain": 1.1, "shared": 1.0}

# 条目状态。检索只返回已发布的；已废止与被替代的条目保留，历史结论才能追溯当时依据的是哪一版。
STATUSES: dict[str, str] = {
    "draft": "草稿",
    "pending": "待审",
    "published": "已发布",
    "deprecated": "已废止",
    "replaced": "被替代",
}

# 措辞强度：决定一条依据能说到什么程度。
WORDINGS: dict[str, str] = {
    "prohibitive": "禁止性",
    "determinative": "认定性",
    "presumptive": "推定性",
    "procedural": "程序性",
}

# 可信度：官方原文、转载、二手、推断。
CREDIBILITIES: dict[str, str] = {
    "official": "官方原文",
    "reprint": "转载",
    "secondary": "二手",
    "inferred": "推断",
}

# 规则强度：强规则单独即可定级，弱规则需要模型或证据支持（线索对象上的 rule_strength）。
STRENGTHS: dict[str, str] = {"strong": "强", "weak": "弱"}

# 项目知识的四类。项目要求清单来自招标文件，复核先例来自复核记录，供应商画像来自外部数据与历史记录，
# 答疑与更正来自招标过程文件。
PROJECT_KINDS: dict[str, str] = {
    "requirements": "项目要求清单",
    "precedents": "复核先例",
    "suppliers": "供应商画像",
    "clarifications": "答疑与更正",
}

# 项目知识的四类落在哪个集合里：六个集合是知识库的分类，四类是项目知识自己的分类。
PROJECT_KIND_COLLECTION: dict[str, str] = {
    "requirements": "standard",
    "precedents": "case",
    "suppliers": "case",
    "clarifications": "case",
}

# 审核决定与沉淀候选的状态。
DECISIONS = ("approve", "reject")
PROMOTION_STATUSES = ("pending", "approved", "rejected")

# 版本的提交范围：global 需要双人复核，domain 不需要。
SCOPES = ("domain", "global")

# 知识库上传文件的上限，与旧接口一致。
MAX_BYTES = 50 * 1024 * 1024


def label_of(mapping: dict[str, str], key: str | None) -> str | None:
    """取中文名；未知取值原样返回，免得界面出现空白。"""
    if key is None:
        return None
    return mapping.get(key, key)
