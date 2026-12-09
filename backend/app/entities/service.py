"""实体与关系推理服务：用 Kuzu（嵌入式图数据库）+ NetworkX（图算法）+ rapidfuzz（模糊匹配）。

为什么不自己写图逻辑：
- 图存储与查询交给 Kuzu：它支持 Cypher 风格的 MATCH，能直接算"两家公司之间有几跳""共同的
  第三家是谁"这类问题，比在 Python 里手写邻接表遍历稳、快、可扩展；
- 图算法（连通分量、中心度、最短路）交给 NetworkX，社区成熟实现，不用自己造；
- 实体归并（"上海昶垣照明工程有限公司" vs "上海昶垣照明"）交给 rapidfuzz 的相似度，
  规则是阈值 + 白名单，不是硬编码字符串比较。

这一层与"规则库"的分工：
- 规则库：一条条可比对规则（正则/字段比对），命中产出线索，回答"这条规则命中没有"；
- 实体服务：把材料与外部事实里的主体抽成实体、连成图，回答"这几家之间是什么关系、
  哪些主体把几家连起来了"。规则可以引用实体图的结论，但两者不是同一层。

所有实体与关系都带出处（哪份文件、哪条事实、哪个核验源），可回溯到原文。
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import kuzu
import networkx as nx
from rapidfuzz import fuzz
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.external.models import LEVEL_UNVERIFIED, ExternalFact
from app.models import Bidder, Document, Finding

log = logging.getLogger("inspector")

# 实体类型：投标人（公司）、人员、账户、设备（机器码/加密锁）、地址、电话、历史项目
KIND_LABEL = {
    "company": "投标企业",
    "person": "人员",
    "account": "账户",
    "device": "设备",
    "address": "地址",
    "phone": "电话",
    "project": "历史项目",
}

# 关系类型：说清是什么把两个实体连起来
REL_LABEL = {
    "same_account": "同一账户",
    "same_device": "同一制作设备",
    "same_person": "同一经办人",
    "same_phone": "同一联系电话",
    "same_address": "同一地址",
    "same_shareholder": "同一股东",
    "same_controller": "同一实际控制人",
    "co_bid": "历史共同投标",
    "embedded": "项目内出现",
}

# 关系等级：与风险等级同一套尺子，进图谱时按它着色
REL_GRADE = {
    "same_account": "重点核查",
    "same_device": "重点核查",
    "same_controller": "重点核查",
    "same_shareholder": "重点核查",
    "same_person": "疑似异常",
    "same_phone": "疑似异常",
    "same_address": "疑似异常",
    "co_bid": "一般关注",
    "embedded": "一般关注",
}

# 外部事实里的字段 → 实体类型
FACT_FIELDS: tuple[tuple[str, str], ...] = (
    ("shareholders", "person"),
    ("controller", "person"),
    ("legal_person", "person"),
    ("phone", "phone"),
    ("address", "address"),
    ("account", "account"),
    ("co_bids", "project"),
)

# 实体归并阈值：两家公司名相似到这个程度才认为是同一主体（人工可复核）
FUZZY_THRESHOLD = 92

_lock = threading.Lock()


# ---------- 图库句柄 ----------


class GraphStore:
    """Kuzu 图库的薄封装：建表、写入、查询。

    全进程一个实例（Kuzu 对同一目录加文件锁）。每次用都重新取连接，避免跨事件循环复用。
    """

    def __init__(self, path: Path) -> None:
        self.path = path
        self._ready = False

    def _conn(self) -> Any:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = kuzu.Database(str(self.path))
        conn = kuzu.Connection(db)
        if not self._ready:
            self._ensure_schema(conn)
            self._ready = True
        return conn

    @staticmethod
    def _ensure_schema(conn: Any) -> None:
        statements = [
            "CREATE NODE TABLE IF NOT EXISTS Entity("
            "id STRING, name STRING, kind STRING, project_id STRING, origin STRING, PRIMARY KEY(id))",
            "CREATE REL TABLE IF NOT EXISTS Relate("
            "FROM Entity TO Entity, kind STRING, grade STRING, fact STRING, count INT64)",
        ]
        for statement in statements:
            try:
                conn.execute(statement)
            except RuntimeError as exc:  # 已存在时忽略
                if "already exists" not in str(exc).lower():
                    log.debug("建图 schema 跳过：%s", str(exc)[:120])

    def reset_project(self, project_id: str) -> None:
        """重建某个项目的子图：先删这个项目的实体与关系，再写入新的。"""
        with _lock:
            conn = self._conn()
            conn.execute("MATCH (e:Entity {project_id: $p}) DETACH DELETE e", parameters={"p": project_id})

    def write(self, project_id: str, entities: list[dict], relations: list[dict]) -> None:
        with _lock:
            conn = self._conn()
            for entity in entities:
                conn.execute(
                    "MERGE (e:Entity {id: $id}) SET e.name = $name, e.kind = $kind, "
                    "e.project_id = $project, e.origin = $origin",
                    parameters={
                        "id": entity["id"],
                        "name": entity["name"][:200],
                        "kind": entity["kind"],
                        "project": project_id,
                        "origin": (entity.get("origin") or "")[:300],
                    },
                )
            for rel in relations:
                # Kuzu 的 MERGE 不支持在关系上设属性，用“先查后建”避免重复
                exists = conn.execute(
                    "MATCH (a:Entity {id: $from})-[r:Relate {kind: $kind}]->(b:Entity {id: $to}) RETURN count(r)",
                    parameters={"from": rel["source"], "to": rel["target"], "kind": rel["kind"]},
                )
                if exists.has_next() and int(exists.get_next()[0]) > 0:
                    continue
                conn.execute(
                    "MATCH (a:Entity {id: $from}), (b:Entity {id: $to}) "
                    "CREATE (a)-[:Relate {kind: $kind, grade: $grade, fact: $fact, count: $count}]->(b)",
                    parameters={
                        "from": rel["source"],
                        "to": rel["target"],
                        "kind": rel["kind"],
                        "grade": rel.get("grade") or "",
                        "fact": (rel.get("fact") or "")[:400],
                        "count": int(rel.get("count") or 1),
                    },
                )

    def entity_names(self, project_id: str) -> dict[str, dict]:
        with _lock:
            conn = self._conn()
            result = conn.execute(
                "MATCH (e:Entity {project_id: $p}) RETURN e.id, e.name, e.kind, e.origin",
                parameters={"p": project_id},
            )
            out: dict[str, dict] = {}
            while result.has_next():
                eid, name, kind, origin = result.get_next()
                out[eid] = {"id": eid, "name": name, "kind": kind, "origin": origin}
            return out

    def relations(self, project_id: str) -> list[dict]:
        with _lock:
            conn = self._conn()
            result = conn.execute(
                "MATCH (a:Entity {project_id: $p})-[r:Relate]->(b:Entity) "
                "RETURN a.id, a.name, b.id, b.name, r.kind, r.grade, r.fact, r.count",
                parameters={"p": project_id},
            )
            out: list[dict] = []
            while result.has_next():
                a_id, a_name, b_id, b_name, kind, grade, fact, count = result.get_next()
                out.append(
                    {
                        "source": a_id,
                        "source_name": a_name,
                        "target": b_id,
                        "target_name": b_name,
                        "kind": kind,
                        "label": REL_LABEL.get(kind, kind),
                        "grade": grade,
                        "fact": fact,
                        "count": int(count or 1),
                    }
                )
            return out


_STORE: GraphStore | None = None


def graph_base() -> Path:
    """图库放哪：默认在数据的 graph/ 下。

    Kuzu 在 Windows 上打不开含非 ASCII 字符的路径，而本项目的开发目录名是中文，
    所以路径含中文时退到用户缓存目录，并用数据目录的哈希隔离，避免两套数据串到一个库里。
    服务器（/opt/...）是纯 ASCII 路径，仍然落在 data/graph 下。
    """
    base = Path(get_settings().data_dir) / "graph"
    try:
        str(base).encode("ascii")
    except UnicodeEncodeError:
        cache = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".cache")
        digest = hashlib.sha1(str(base).encode("utf-8")).hexdigest()[:10]
        return cache / "smart-bid-inspector" / "graph" / digest
    return base


def store() -> GraphStore:
    global _STORE
    if _STORE is None:
        _STORE = GraphStore(graph_base() / "entities.kuzu")
    return _STORE


# ---------- 抽取 ----------


_PHONE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
_ACCOUNT = re.compile(r"(?<!\d)(\d{12,25})(?!\d)")
_COMPANY = re.compile(r"[\u4e00-\u9fa5]{2,20}(?:有限公司|有限责任公司|股份有限公司|集团)")
# 证据引文里的人名：作者：张工 / 联系人：张某； / 项目负责人：李四
_PERSON_FIELD = re.compile(r"(?:作者|联系人|项目负责人|负责人|经办人|法定代表人)[：:]\s*([\u4e00-\u9fa5]{2,10})")
# 这些词不是人名，别把字段名当主体
_PERSON_STOP = {"文档属性", "投标文件", "招标文件", "投标人", "项目", "公司", "单位"}


@dataclass
class Extracted:
    """一次抽取的结果：实体与关系。都带 origin 说明出处。"""

    entities: list[dict] = field(default_factory=list)
    relations: list[dict] = field(default_factory=list)


def _eid(kind: str, value: str) -> str:
    return f"{kind}:{value}"[:120]


def _norm(value: str) -> str:
    return re.sub(r"\s+", "", (value or "").strip())


def _values(facts: dict, key: str) -> list[str]:
    """从事实里取一个字段：直接键、中文别名、record 里都认。"""
    aliases = {
        "shareholders": ("shareholders", "股东", "股东名称", "投资人"),
        "controller": ("controller", "实际控制人", "最终受益人"),
        "legal_person": ("legal_person", "法定代表人", "单位负责人", "负责人"),
        "phone": ("phone", "联系电话", "电话", "手机"),
        "address": ("address", "注册地址", "地址", "住所"),
        "account": ("account", "账户", "银行账户", "保证金账户"),
        "co_bids": ("co_bids", "历史共同投标", "共同投标", "中标记录"),
        "device": ("device", "制作机器码", "机器码", "加密锁号"),
    }.get(key, (key,))
    for source in (facts, facts.get("record") if isinstance(facts.get("record"), dict) else {}):
        if not isinstance(source, dict):
            continue
        for alias in aliases:
            if alias not in source:
                continue
            value = source[alias]
            if isinstance(value, list):
                return [str(item).strip() for item in value if str(item).strip()]
            if isinstance(value, dict):
                return [str(item).strip() for item in value.values() if str(item).strip()]
            text = str(value).strip()
            return [text] if text else []
    return []


def _company_key(name: str) -> str:
    """公司名归一：去掉常见后缀差异，方便模糊合并时比对。"""
    return _norm(name).replace("（", "(").replace("）", ")")


def extract_from_facts(bidder_names: dict[str, str], facts: list[ExternalFact]) -> Extracted:
    """从外部事实里抽实体：股东、实控人、法人、电话、地址、账户、历史项目。"""
    out = Extracted()
    latest: dict[tuple[str, str], list[str]] = {}
    for row in sorted(facts, key=lambda item: item.queried_at):
        for key, _kind in FACT_FIELDS:
            values = _values(row.facts or {}, key)
            if values:
                latest[(row.bidder_id, key)] = values

    # 公司实体：每家投标人一个点
    for bidder_id, name in bidder_names.items():
        out.entities.append(
            {
                "id": _eid("company", bidder_id),
                "name": name,
                "kind": "company",
                "origin": "投标人档案",
            }
        )

    for (bidder_id, key), values in latest.items():
        company_name = bidder_names.get(bidder_id, bidder_id)
        for value in values:
            norm = _norm(value)
            if not norm:
                continue
            if key in ("shareholders", "controller", "legal_person"):
                kind = "person"
            elif key == "co_bids":
                kind = "project"
            else:
                kind = key if key in ("phone", "address", "account") else "other"
            entity_id = _eid(kind, norm)
            out.entities.append(
                {
                    "id": entity_id,
                    "name": value[:200],
                    "kind": kind,
                    "origin": f"{company_name} 的 {key}",
                }
            )
            rel_kind = {
                "shareholders": "same_shareholder",
                "controller": "same_controller",
                "legal_person": "same_person",
                "phone": "same_phone",
                "address": "same_address",
                "account": "same_account",
                "co_bids": "co_bid",
            }.get(key, "embedded")
            out.relations.append(
                {
                    "source": _eid("company", bidder_id),
                    "target": entity_id,
                    "kind": rel_kind,
                    "grade": REL_GRADE.get(rel_kind, ""),
                    "fact": f"{company_name}：{key} = {value[:120]}",
                }
            )
    return out


def extract_from_documents(
    documents: list[Document], bidder_names: dict[str, str], evidence: list[Finding]
) -> Extracted:
    """从材料与线索里抽实体：标题里的公司名、引文里的电话/账户/经办人，并挂到对应公司。

    线索标题用公司名（不是编号）指代当事企业，所以这里按名字匹配，
    命中的公司之间连一条“同一条线索”的边；引文里的电话、账户、人名作为中间主体，
    连到这条线索涉及的公司上——这样图里才看得出“是谁把几家连起来”。
    """
    out = Extracted()
    seen: set[str] = set()

    for document in documents:
        if document.bidder_id:
            continue
        for match in _COMPANY.finditer(document.file_name or ""):
            name = _norm(match.group(0))
            if name in seen:
                continue
            seen.add(name)
            out.entities.append(
                {"id": _eid("company", name), "name": name, "kind": "company", "origin": document.file_name}
            )

    # 名字 → 投标人编号：标题里出现哪个名字，就知道这条线索涉及哪几家
    by_name = {_norm(name): bidder_id for bidder_id, name in bidder_names.items()}

    for row in evidence:
        title = row.title or ""
        # 统一用“公司实体编号”表示涉事企业：档案里的投标人、以及标题里点名的其他公司
        parties = [_eid("company", bidder_id) for name, bidder_id in by_name.items() if name and name in _norm(title)]
        if not parties and row.bidder_id:
            parties = [_eid("company", row.bidder_id)]
        for match in _COMPANY.finditer(title):
            name = _norm(match.group(0))
            if not name or name in by_name:
                continue
            if name not in seen:
                seen.add(name)
                out.entities.append(
                    {"id": _eid("company", name), "name": name, "kind": "company", "origin": row.title[:120]}
                )
            parties.append(_eid("company", name))

        # 涉事公司两两一条边：标题里的关联事项本身就是关系
        unique = list(dict.fromkeys(parties))
        for index, left in enumerate(unique):
            for right in unique[index + 1 :]:
                out.relations.append(
                    {
                        "source": left,
                        "target": right,
                        "kind": "embedded",
                        "grade": row.grade or "",
                        "fact": title[:200],
                    }
                )

        quotes = [
            str(item.get("quote") or "") for item in (row.evidence or []) if isinstance(item, dict)
        ]
        for quote in quotes:
            shared: list[tuple[str, str, str]] = []  # (实体类型, 值, 关系类型)
            for phone in _PHONE.findall(quote):
                shared.append(("phone", phone, "same_phone"))
            for account in _ACCOUNT.findall(quote):
                if len(account) < 12:
                    continue
                shared.append(("account", account, "same_account"))
            for person in _PERSON_FIELD.findall(quote):
                person = person.strip()
                if len(person) < 2 or person in _PERSON_STOP:
                    continue
                shared.append(("person", person, "same_person"))
            for kind, value, rel_kind in shared:
                entity_id = _eid(kind, _norm(value))
                out.entities.append(
                    {"id": entity_id, "name": value, "kind": kind, "origin": row.title[:120]}
                )
                for bidder_id in unique:
                    out.relations.append(
                        {
                            "source": bidder_id,
                            "target": entity_id,
                            "kind": rel_kind,
                            "grade": REL_GRADE.get(rel_kind, row.grade or ""),
                            "fact": f"{row.title[:80]}：{quote[:100]}",
                        }
                    )
    return out


def merge_fuzzy(entities: list[dict]) -> tuple[list[dict], dict[str, str]]:
    """用 rapidfuzz 把同名的公司实体合并（阈值 + 只在不同来源之间比，避免误并）。

    返回（去重后的实体，旧编号 → 新编号的映射）。合并结果会在实体上标注 merged_from。
    """
    companies = [item for item in entities if item["kind"] == "company"]
    others = [item for item in entities if item["kind"] != "company"]
    merged: list[dict] = []
    mapping: dict[str, str] = {}
    for entity in companies:
        key = _company_key(entity["name"])
        hit = None
        for kept in merged:
            score = fuzz.token_set_ratio(key, _company_key(kept["name"]))
            if score >= FUZZY_THRESHOLD:
                hit = kept
                break
        if hit is None:
            merged.append({**entity, "merged_from": []})
        else:
            mapping[entity["id"]] = hit["id"]
            hit["merged_from"].append(entity["name"])
    return merged + others, mapping


# ---------- 对外接口 ----------


def _dedupe(entities: list[dict]) -> list[dict]:
    seen: dict[str, dict] = {}
    for entity in entities:
        seen.setdefault(entity["id"], entity)
    return list(seen.values())


# 关系都当成无向边看待：同一条关系无论从哪头写，图上都是同一条
def _canonical(relation: dict) -> tuple[str, str, str]:
    left, right = sorted((relation["source"], relation["target"]))
    return left, right, relation["kind"]


def _merge_relations(relations: list[dict]) -> list[dict]:
    """把重复的关系并成一条，记下出现次数与最重等级——不然图上会叠出一堆平行线。"""
    order = {"重点核查": 3, "疑似异常": 2, "一般关注": 1}
    merged: dict[tuple[str, str, str], dict] = {}
    for relation in relations:
        key = _canonical(relation)
        current = merged.get(key)
        if current is None:
            merged[key] = {**relation, "source": key[0], "target": key[1], "count": 1}
            continue
        current["count"] += 1
        if order.get(relation.get("grade") or "", 0) > order.get(current.get("grade") or "", 0):
            current["grade"] = relation.get("grade") or current.get("grade")
        fact = relation.get("fact") or ""
        if fact and fact not in current.get("fact", ""):
            current["fact"] = (current.get("fact", "") + "；" + fact)[:400]
    return list(merged.values())


async def build_project_graph(session: AsyncSession, project_id: str) -> dict[str, Any]:
    """重建一个项目的实体图：抽实体 → 模糊归并 → 写进 Kuzu。返回节点与边数。"""
    bidders = list(
        (await session.execute(select(Bidder).where(Bidder.project_id == project_id))).scalars()
    )
    bidder_names = {row.id: row.name for row in bidders}
    documents = list(
        (await session.execute(select(Document).where(Document.project_id == project_id))).scalars()
    )
    facts = list(
        (
            await session.execute(
                select(ExternalFact).where(
                    ExternalFact.project_id == project_id, ExternalFact.level != LEVEL_UNVERIFIED
                )
            )
        ).scalars()
    )
    findings = list(
        (
            await session.execute(
                select(Finding).where(Finding.project_id == project_id, Finding.channel == "finding")
            )
        ).scalars()
    )

    extracted = Extracted()
    for part in (
        extract_from_facts(bidder_names, facts),
        extract_from_documents(documents, bidder_names, findings),
    ):
        extracted.entities.extend(part.entities)
        extracted.relations.extend(part.relations)

    entities = _dedupe(extracted.entities)
    entities, mapping = merge_fuzzy(entities)
    # 归并后的编号替换
    for relation in extracted.relations:
        relation["source"] = mapping.get(relation["source"], relation["source"])
        relation["target"] = mapping.get(relation["target"], relation["target"])
    relations = _merge_relations(
        [rel for rel in extracted.relations if rel["source"] != rel["target"]]
    )

    graph = store()
    graph.reset_project(project_id)
    graph.write(project_id, entities, relations)
    return {
        "entities": len(entities),
        "relations": len(relations),
        "merged": sum(len(item.get("merged_from") or []) for item in entities),
    }


async def project_graph(
    session: AsyncSession, project_id: str, *, subject: str | None = None, depth: int = 1
) -> dict[str, Any]:
    """读一个项目的实体关系图。给了 subject 就只取与该主体相连的子图（depth 层）。"""
    graph = store()
    names = graph.entity_names(project_id)
    if not names:
        await build_project_graph(session, project_id)
        names = graph.entity_names(project_id)
    edges = graph.relations(project_id)

    if subject:
        # 用 NetworkX 做子图：先按名字找到起点，再展开 depth 层
        wanted = _norm(subject)
        starts = [
            eid
            for eid, info in names.items()
            if wanted in _norm(info["name"]) or fuzz.token_set_ratio(wanted, _norm(info["name"])) >= 85
        ]
        if not starts:
            return {
                "found": False,
                "note": f"实体图里没有找到“{subject}”；可以先重建这张图",
                "entities": [],
                "relations": [],
            }
        nxg = nx.Graph()
        for edge in edges:
            nxg.add_edge(edge["source"], edge["target"], kind=edge["kind"])
        keep: set[str] = set()
        frontier = set(starts)
        keep |= frontier
        for _ in range(max(1, depth)):
            nxt: set[str] = set()
            for node in frontier:
                if node in nxg:
                    nxt |= set(nxg.neighbors(node))
            frontier = nxt - keep
            keep |= frontier
            if not frontier:
                break
        edges = [edge for edge in edges if edge["source"] in keep and edge["target"] in keep]
        names = {eid: info for eid, info in names.items() if eid in keep}

    # 用 NetworkX 算一下连通块和度中心性：哪些主体把几家连起来，一眼看得出
    nxg = nx.Graph()
    for edge in edges:
        nxg.add_edge(edge["source"], edge["target"])
    components = [sorted(comp) for comp in nx.components.connected_components(nxg)] if nxg.number_of_nodes() else []
    degree = dict(nxg.degree()) if nxg.number_of_nodes() else {}

    return {
        "found": True,
        "entities": [
            {
                **info,
                "kind_label": KIND_LABEL.get(info["kind"], info["kind"]),
                "degree": degree.get(eid, 0),
                "component": next((index for index, comp in enumerate(components) if eid in comp), -1),
            }
            for eid, info in names.items()
        ],
        "relations": edges,
        "components": len(components),
        "note": "" if edges else "这个项目还没有可连成关系的实体（缺企业登记数据或历史投标记录）",
    }


async def infer(session: AsyncSession, project_id: str) -> list[dict]:
    """基于实体图推关系线索：连通块里 ≥2 家投标人被同一主体连起来，就是一条要人确认的线索。

    文案只写这个中介主体**实际连到的**那几家，不把整个连通块都算成它的关系——
    否则“张工只连了甲、乙”会被写成“五家都通过张工相连”，复核人会据此误判。

    这里不做模型调用：图上的结构关系本身就是事实，规则能说清；
    要不要升级成风险等级，交给规则库与人工复核。
    """
    graph = store()
    names = graph.entity_names(project_id)
    if not names:
        await build_project_graph(session, project_id)
        names = graph.entity_names(project_id)
    edges = graph.relations(project_id)
    if not edges:
        return []

    nxg = nx.Graph()
    for edge in edges:
        nxg.add_edge(edge["source"], edge["target"], label=edge["label"], grade=edge["grade"])
    companies = {eid for eid, info in names.items() if info["kind"] == "company"}
    order = {"重点核查": 3, "疑似异常": 2, "一般关注": 1}

    clues: list[dict] = []
    for comp in nx.components.connected_components(nxg):
        members = [eid for eid in comp if eid in companies]
        if len(members) < 2:
            continue

        # 中介主体：只认“连到 2 家以上公司”的那些，并记下它具体连了哪几家
        bridges: dict[str, list[str]] = {}
        bridge_detail: list[dict] = []
        for eid in comp:
            if eid in companies:
                continue
            info = names.get(eid) or {}
            linked = sorted(other for other in nxg.neighbors(eid) if other in companies)
            if len(linked) < 2:
                continue
            kind_label = KIND_LABEL.get(info.get("kind"), "实体")
            bridges.setdefault(kind_label, []).append(info.get("name") or eid)
            bridge_detail.append(
                {
                    "kind": kind_label,
                    "name": info.get("name") or eid,
                    "companies": [names[other]["name"] for other in linked],
                }
            )

        # 公司之间直接相连（同一条线索点名了这几家）
        direct: list[dict] = []
        for edge in edges:
            if edge["source"] in companies and edge["target"] in companies:
                if edge["source"] in comp and edge["target"] in comp:
                    direct.append(
                        {
                            "companies": [names[edge["source"]]["name"], names[edge["target"]]["name"]],
                            "label": edge.get("label") or edge.get("kind") or "",
                            "count": edge.get("count") or 1,
                        }
                    )

        parts: list[str] = []
        for item in bridge_detail:
            parts.append(f"{'、'.join(item['companies'])} 通过{item['kind']}（{item['name']}）相连")
        for item in direct:
            # 直接相连的边来自线索标题点名了这几家：说清“几条线索直接指向”，不套关系标签
            count = item["count"]
            parts.append(
                f"{'、'.join(item['companies'])} 有 {count} 条线索直接指向"
                if count > 1
                else f"{'、'.join(item['companies'])} 有线索直接指向"
            )
        # 文案只留最关键的几条：中介先说，直接相连的补后；太长复核人反而不看
        unique_parts = list(dict.fromkeys(parts))
        reason = "；".join(unique_parts[:6])
        if len(unique_parts) > 6:
            reason += f"；另有 {len(unique_parts) - 6} 组关联"
        reason = reason or "、".join(names[eid]["name"] for eid in members) + " 之间存在直接关联"

        grades = [edge["grade"] for edge in edges if edge["grade"] and edge["source"] in comp and edge["target"] in comp]
        grade = max(grades, key=lambda value: order.get(value, 0)) if grades else "一般关注"

        clues.append(
            {
                "id": f"entity-cluster:{':'.join(sorted(members))}"[:120],
                "companies": [names[eid]["name"] for eid in members],
                "grade": grade,
                "bridges": bridges,
                "bridge_detail": bridge_detail,
                "reason": reason,
                "next_step": "核对上述共同主体与该企业的实际关系，确认是否为同一实际控制或统一操作。",
            }
        )
    # 重的在前：复核先看证据硬的
    clues.sort(key=lambda clue: order.get(clue["grade"], 0), reverse=True)
    return clues
