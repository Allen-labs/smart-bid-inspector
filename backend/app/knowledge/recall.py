"""知识检索：语义检索加关键词检索，RRF 融合。

在《技术架构》9.5 的混合检索 SQL 上加了五件事：
1. 集合过滤：法规、规则、标准、范例、案例、术语。
2. 状态过滤：只返回已发布的；指定历史时间点时，按当时的生效期还原。
3. 生效期过滤：按“行为发生时有效”筛，生效时间之前、失效时间之后的都不算。
4. 层级权重：项目高于领域高于公用（1.3 / 1.1 / 1.0）。
5. 冲突标注与质量门：同级条目互相矛盾、项目覆盖公用都标出来；得分太低标“证据不足”。

向量只是加分项：INSPECTOR_KB_EMBEDDING=0 或模型不可用时只走关键词，接口照常返回。
"""

from __future__ import annotations

import logging
import re
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import invalid
from app.knowledge import basis as basis_parser
from app.knowledge import chunks as chunk_service
from app.knowledge.constants import COLLECTIONS, LAYER_WEIGHTS, LAYERS
from app.knowledge.items import REGULATION_ALIASES

log = logging.getLogger("inspector")

RRF_K = 60  # RRF 的平滑常数，与设计文档里的 SQL 一致
CANDIDATE_LIMIT = 60  # 每条通道最多取多少条参与融合
MAX_TOP_K = 50
# 得分低于这个值标“证据不足”：只在一条通道里排到二十名开外的命中，不足以支撑结论。
INSUFFICIENT_SCORE = 0.012

_SAFE_WORD = re.compile(r"[\w\u4e00-\u9fff-]+")
_TITLE_NOISE = re.compile(r"[\s《》〈〉()（）【】\[\]“”\"'、，,。.：:；;·—-]+")


def _literal_list(values: list[str], allowed: dict[str, str]) -> str:
    """把取值拼进 SQL：先按白名单校验，再拼成带引号的列表，不存在注入的可能。"""
    for value in values:
        if value not in allowed:
            raise invalid(f"未知的取值：{value}", detail="可选：" + "、".join(allowed))
    return ", ".join("'" + value + "'" for value in values)


def _scope_sql(layers: list[str] | None, domain: str | None, project_id: str | None) -> tuple[str, dict]:
    """层级范围：项目高于领域高于公用。没给项目就不查项目知识，没给领域就查全部领域知识。"""
    if project_id:
        parts = ["(i.layer = 'project' AND i.project_id = :project_id)"]
        if domain:
            parts.append("(i.layer = 'domain' AND i.domain = :domain)")
        else:
            parts.append("(i.layer = 'domain')")
        parts.append("(i.layer = 'shared')")
        scope = "(" + " OR ".join(parts) + ")"
    elif domain:
        scope = "((i.layer = 'domain' AND i.domain = :domain) OR i.layer = 'shared')"
    else:
        scope = "(i.layer IN ('shared', 'domain'))"
    if layers:
        scope = f"({scope} AND i.layer IN ({_literal_list(layers, LAYERS)}))"
    return scope, {"project_id": project_id, "domain": domain}


def _validity_sql(at: date | None) -> tuple[str, dict]:
    """生效期：默认按今天；指定历史时间点时按当时的状态还原（已废止的条目在那时可能仍然有效）。"""
    if at is None:
        return (
            "i.status = 'published' AND (i.effective_from IS NULL OR i.effective_from <= :as_of) "
            "AND (i.effective_to IS NULL OR i.effective_to > :as_of)",
            {"as_of": datetime.now(UTC).date()},
        )
    return (
        "i.status IN ('published', 'deprecated', 'replaced') "
        "AND (i.effective_from IS NULL OR i.effective_from <= :as_of) "
        "AND (i.effective_to IS NULL OR i.effective_to > :as_of)",
        {"as_of": at},
    )


async def search(
    session: AsyncSession,
    *,
    query: str,
    collections: list[str] | None = None,
    layers: list[str] | None = None,
    domain: str | None = None,
    project_id: str | None = None,
    at: date | None = None,
    top_k: int = 5,
) -> list[dict]:
    """混合检索，返回带层级权重、冲突标注与“证据不足”标记的结果。"""
    query = (query or "").strip()
    if not query:
        return []
    top_k = max(1, min(int(top_k or 5), MAX_TOP_K))
    collections = [value for value in (collections or []) if value]
    for value in collections:
        if value not in COLLECTIONS:
            raise invalid(f"未知的知识集合：{value}", detail="可选：" + "、".join(COLLECTIONS))

    scope_sql, scope_params = _scope_sql(layers, domain, project_id)
    validity_sql, validity_params = _validity_sql(at)
    collection_sql = f"i.collection IN ({_literal_list(collections, COLLECTIONS)})" if collections else "TRUE"
    qseg = chunk_service.query_tokens(query)
    qvec = await chunk_service.query_vector(query)
    with_vector = qvec is not None and await chunk_service.vector_ready(session)

    # 多取一些候选：冲突要在同一批结果里才看得全
    limit = min(top_k * 3, MAX_TOP_K)
    rows = await _run(
        session,
        qseg=qseg,
        qvec=qvec,
        with_vector=with_vector,
        collection_sql=collection_sql,
        scope_sql=scope_sql,
        validity_sql=validity_sql,
        params={**scope_params, **validity_params},
        limit=limit,
        strict=True,
    )
    if not rows and len(qseg.split()) > 1:
        # “近三年业绩”里的“近三年”库里没有：全部命中为空时，任一词命中也算，相关度低的排在后面
        words = [word for word in qseg.split() if len(word) >= 2 and _SAFE_WORD.fullmatch(word)]
        if words:
            rows = await _run(
                session,
                qseg=" | ".join(words),
                qvec=qvec,
                with_vector=with_vector,
                collection_sql=collection_sql,
                scope_sql=scope_sql,
                validity_sql=validity_sql,
                params={**scope_params, **validity_params},
                limit=limit,
                strict=False,
            )
    hits = [_row_to_hit(row) for row in rows]
    _mark_conflicts(hits)
    return hits[:top_k]


async def _run(
    session: AsyncSession,
    *,
    qseg: str,
    qvec: str | None,
    with_vector: bool,
    collection_sql: str,
    scope_sql: str,
    validity_sql: str,
    params: dict,
    limit: int,
    strict: bool,
) -> list[Any]:
    """跑一次融合检索。strict 为真时关键词走 plainto_tsquery（全部命中），否则走已经拼好的 OR 条件。"""
    keyword_query = (
        "plainto_tsquery('simple'::regconfig, :qseg)"
        if strict
        else "to_tsquery('simple'::regconfig, :qseg)"
    )
    vector_cte = (
        """
        v AS (
            SELECT id, row_number() OVER (ORDER BY embedding <=> CAST(:qvec AS vector)) AS rv
            FROM base WHERE embedding IS NOT NULL LIMIT :candidate
        ),"""
        if with_vector
        else """
        v AS (SELECT NULL::varchar AS id, NULL::bigint AS rv WHERE FALSE),"""
    )
    sql = f"""
    WITH base AS (
        SELECT c.id, c.text, c.page_no, c.bbox, c.clause_no, c.item_id, c.version_id, c.tokens,
               {'c.embedding,' if with_vector else ''}
               i.title, i.collection, i.layer, i.domain, i.project_id, i.replaced_by, i.status
        FROM kb_chunks c
        JOIN knowledge_items i ON i.id = c.item_id AND i.published_version_id = c.version_id
        WHERE {collection_sql} AND {scope_sql} AND {validity_sql}
    ),
    {vector_cte}
    t AS (
        SELECT id, row_number() OVER (
            ORDER BY ts_rank_cd(to_tsvector('simple'::regconfig, tokens),
                                {keyword_query}) DESC) AS rt
        FROM base
        WHERE to_tsvector('simple'::regconfig, tokens) @@ {keyword_query}
        LIMIT :candidate
    )
    SELECT b.id AS chunk_id, b.item_id, b.version_id, b.text, b.page_no, b.bbox, b.clause_no,
           b.title, b.collection, b.layer, b.replaced_by,
           (CASE b.layer WHEN 'project' THEN 1.3 WHEN 'domain' THEN 1.1 ELSE 1.0 END)
           * (coalesce(1.0 / ({RRF_K} + v.rv), 0) + coalesce(1.0 / ({RRF_K} + t.rt), 0)) AS score
    FROM base b
    LEFT JOIN v ON v.id = b.id
    LEFT JOIN t ON t.id = b.id
    WHERE v.id IS NOT NULL OR t.id IS NOT NULL
    ORDER BY score DESC, b.id ASC
    LIMIT :limit
    """
    bind = {"qseg": qseg, "limit": limit, "candidate": CANDIDATE_LIMIT, **params}
    if with_vector:
        bind["qvec"] = qvec
    result = await session.execute(text(sql), bind)
    return list(result.all())


def _row_to_hit(row: Any) -> dict:
    score = float(row.score or 0.0)
    return {
        "item_id": row.item_id,
        "version_id": row.version_id,
        "chunk_id": row.chunk_id,
        "text": row.text,
        "page_no": int(row.page_no or 0),
        "bbox": row.bbox,
        "clause_no": row.clause_no,
        "title": row.title,
        "collection": row.collection,
        "layer": row.layer,
        "score": round(score, 6),
        "layer_weight": LAYER_WEIGHTS.get(row.layer, 1.0),
        "insufficient": score < INSUFFICIENT_SCORE,
        "conflicts": [],
    }


def _conflict_key(hit: dict) -> str:
    """同一件事的不同写法：优先按条款号，条款号不同就按标题的前二十个字。"""
    if hit.get("clause_no"):
        return f"{hit['collection']}|{hit['clause_no']}"
    title = _TITLE_NOISE.sub("", hit.get("title") or "")[:20]
    return f"{hit['collection']}|{title}"


def _mark_conflicts(hits: list[dict]) -> None:
    """冲突标注：
    - 项目条目与公用条目讲同一件事：项目优先，公用条目标“已被项目覆盖”。
    - 同级条目讲同一件事但内容不同：两条都返回，标冲突请人确认。
    - 条目已被另一条替代：标出替代它的是谁。
    """
    groups: dict[str, list[dict]] = {}
    for hit in hits:
        groups.setdefault(_conflict_key(hit), []).append(hit)
    for group in groups.values():
        if len(group) < 2:
            continue
        for hit in group:
            for other in group:
                if other["item_id"] == hit["item_id"]:
                    continue
                mine = LAYER_WEIGHTS.get(hit["layer"], 1.0)
                theirs = LAYER_WEIGHTS.get(other["layer"], 1.0)
                if theirs > mine:
                    hit["conflicts"].append(
                        {
                            "with_item_id": other["item_id"],
                            "relation": "overridden",
                            "note": "已被层级更高的条目覆盖",
                        }
                    )
                elif theirs == mine and hit["item_id"] < other["item_id"]:
                    # 只在编号小的那一条上记一次，免得两条互相都挂同一条冲突
                    hit["conflicts"].append(
                        {
                            "with_item_id": other["item_id"],
                            "relation": "conflict",
                            "note": "同级条目内容不一致，请人工确认",
                        }
                    )
    by_item = {hit["item_id"]: hit for hit in hits}
    for hit in hits:
        replaced_by = hit.pop("replaced_by", None)
        if replaced_by and replaced_by in by_item:
            hit["conflicts"].append(
                {"with_item_id": replaced_by, "relation": "replaced_by", "note": "已被该条目替代"}
            )


_ALIAS_GROUPS = tuple(
    {basis_parser.normalize_title(name) for name in (title, *aliases)}
    for title, aliases in REGULATION_ALIASES.items()
)


def _title_keys(title: str) -> set[str]:
    """一部法规的全称、去国名前缀简称与登记别名，全部映射到同一组匹配键。"""
    keys = {basis_parser.normalize_title(title)}
    for group in _ALIAS_GROUPS:
        if keys & group:
            keys.update(group)
    return keys


def _same_regulation(cited_title: str, stored_title: str) -> bool:
    cited = basis_parser.normalize_title(cited_title)
    return bool(cited) and bool(_title_keys(cited_title) & _title_keys(stored_title))


async def _exact_basis_search(
    session: AsyncSession,
    query: str,
    *,
    collections: list[str] | None,
    layers: list[str] | None,
    domain: str | None,
    project_id: str | None,
    at: date | None,
    top_k: int,
) -> list[dict]:
    """只按明确依据取已发布原文；此路径没有分词、向量或语义检索兜底。"""
    references = basis_parser.parse_basis(query)
    if not references:
        return []
    collections = [value for value in (collections or []) if value]
    for value in collections:
        if value not in COLLECTIONS:
            raise invalid(f"未知的知识集合：{value}", detail="可选：" + "、".join(COLLECTIONS))
    if collections and "regulation" not in collections:
        return []

    scope_sql, scope_params = _scope_sql(layers, domain, project_id)
    validity_sql, validity_params = _validity_sql(at)
    # 先按发布状态、有效范围和知识层级取法规块，再在 Python 中做规范化名称与条款的精确匹配。
    # 不使用标题 LIKE：简称“招标投标法”绝不能误中“招标投标法实施条例”。
    sql = f"""
    SELECT c.id AS chunk_id, c.item_id, c.version_id, c.text, c.page_no, c.bbox, c.clause_no,
           i.title, i.collection, i.layer, i.replaced_by, 1.0 AS score
    FROM kb_chunks c
    JOIN knowledge_items i ON i.id = c.item_id AND i.published_version_id = c.version_id
    WHERE i.collection = 'regulation' AND {scope_sql} AND {validity_sql}
    ORDER BY i.title, c.id
    """
    result = await session.execute(text(sql), {**scope_params, **validity_params})
    rows = list(result.all())
    hits: list[dict] = []
    seen: set[str] = set()
    for reference in references:
        for row in rows:
            if row.chunk_id in seen or not _same_regulation(reference.title, row.title):
                continue
            if basis_parser.clause_matches(row.clause_no, row.text, reference.article, reference.item):
                seen.add(row.chunk_id)
                hits.append(_row_to_hit(row))
    top_k = max(1, min(int(top_k or 5), MAX_TOP_K))
    return hits[:top_k]


async def recall(
    session: AsyncSession,
    query: str,
    collections: list[str] | None = None,
    domain: str | None = None,
    project_id: str | None = None,
    top_k: int = 5,
    *,
    layers: list[str] | None = None,
    at: date | None = None,
    exact_basis: bool = False,
) -> list[dict]:
    """给引擎组用：候选召回、检索法规工具。

    返回 [{text, title, item_id, chunk_id, page_no, bbox, clause_no, score, insufficient}]。
    契约里的参数一个不少；layers 与 at 是补充的可选参数，不传时行为与契约一致。
    exact_basis=True 时只取 query 明确列出的法规名称和条款；无法解析或没有精确结果就是空列表。
    """
    if exact_basis:
        hits = await _exact_basis_search(
            session,
            query,
            collections=collections,
            layers=layers,
            domain=domain,
            project_id=project_id,
            at=at,
            top_k=top_k,
        )
    else:
        hits = await search(
            session,
            query=query,
            collections=collections,
            layers=layers,
            domain=domain,
            project_id=project_id,
            at=at,
            top_k=top_k,
        )
    keys = ("text", "title", "item_id", "chunk_id", "page_no", "bbox", "clause_no", "score", "insufficient")
    return [{key: hit[key] for key in keys} for hit in hits]
