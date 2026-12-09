"""知识库服务：分段、分词、入库、检索与规则种子。

检索以关键词为主：入库时用 jieba 预分词写进 tokens，查询时同样分词，走
to_tsvector('simple', tokens) @@ plainto_tsquery('simple', 查询分词)，打分用 ts_rank_cd。
向量只是加分项：fastembed 模型可用时把 embedding 写进 pgvector；不可用就如实跳过，
入库与检索都不受影响，接口也不会因此报错。
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from sqlalchemy import case, func, literal_column, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import db
from app.core.config import REPO_DIR, get_settings
from app.core.errors import AppError, invalid, not_found
from app.inspection import packs
from app.inspection.rules import PRE_RULES_PATH, load_mid_config, load_pre_rules
from app.kb.models import COLLECTIONS, KBChunk, KBDocument
from app.kb.schemas import SearchHit
from app.models import Base
from app.pipeline.parsing import REGISTRY, parse
from app.pipeline.requirements import CLAUSE_RE
from app.schemas.document import Block, ParsedDocument

log = logging.getLogger("inspector")

MAX_BYTES = 50 * 1024 * 1024  # 单个知识文件上限 50 MB
CHUNK_TARGET = 480  # 拼块时希望每块不超过的字数
CHUNK_MAX = 800  # 单句超长时按这个长度硬切
SEARCH_LIMIT_MAX = 50
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"  # 512 维，与库里的 vector(512) 对应
EMBED_DIM = 512

# 集合优先级：同分时法规、规则在前，检索结果次序稳定可预期
_COLLECTION_ORDER = {"regulation": 0, "rule": 1, "standard": 2, "example": 3}
_SENTENCE_RE = re.compile(r"[^。！？；!?;\n]+[。！？；!?;\n]*")
SAFE_WORD = re.compile(r"[\w\u4e00-\u9fff-]+")  # 能安全拼进 to_tsquery 的词

_jieba = None
_embedder: dict[str, object] = {"tried": False, "model": None}
_schema_ready: dict[int, dict] = {}  # 引擎编号 -> {"vector": 是否建出向量列}
_schema_lock = asyncio.Lock()


# ---------- 分词 ----------


def _cut(text_value: str, mode: str) -> str:
    """jieba 预分词，空格分隔。首次调用时才加载词典。"""
    global _jieba
    if _jieba is None:
        import jieba

        jieba.setLogLevel(logging.WARNING)  # jieba 默认往标准错误打日志
        _jieba = jieba
    words = _jieba.cut_for_search(text_value) if mode == "index" else _jieba.cut(text_value)
    return " ".join(word for word in words if word.strip())


def index_tokens(text_value: str) -> str:
    """入库用：细粒度切词，长词与其组成部分都进索引，召回更宽。"""
    return _cut(text_value, "index")


def query_tokens(text_value: str) -> str:
    """查询用：粗粒度切词。plainto_tsquery 是“全部命中”语义，词越少召回越高。"""
    return _cut(text_value, "query")


# ---------- 分段 ----------


@dataclass
class Chunk:
    clause_no: str | None
    page_no: int
    bbox: list[float] | None
    text: str
    tokens: str


def clause_no_of(text_value: str) -> str | None:
    """条款号：与要求抽取用同一个正则（数字编号、一二三、（一）、第X条）。"""
    found = CLAUSE_RE.match(text_value)
    return found.group(1).strip() if found else None


def _bbox(parsed: ParsedDocument, block: Block) -> list[float] | None:
    """PDF 有版面坐标；Word、Excel 没有，置零的框一律返回 None。"""
    if not parsed.has_coordinates:
        return None
    x0, y0, x1, y1 = (float(v) for v in block.bbox)
    if not (x1 > x0 and y1 > y0):
        return None
    return [x0, y0, x1, y1]


def _pieces(block: Block) -> list[str]:
    """块内再切：表格按单元格分隔符切，其余按句子切。"""
    if block.kind == "table":
        return [part.strip() for part in block.text.split(" | ") if part.strip()]
    return [part.strip() for part in _SENTENCE_RE.findall(block.text) if part.strip()]


def _group(pieces: list[str]) -> list[str]:
    """把句子拼成块：不超过目标长度就接着拼，超长的单句硬切。"""
    out: list[str] = []
    buf: list[str] = []
    size = 0
    for piece in pieces:
        if len(piece) > CHUNK_MAX:
            if buf:
                out.append("".join(buf))
                buf, size = [], 0
            out.extend(piece[start : start + CHUNK_MAX] for start in range(0, len(piece), CHUNK_MAX))
            continue
        if buf and size + len(piece) > CHUNK_TARGET:
            out.append("".join(buf))
            buf, size = [], 0
        buf.append(piece)
        size += len(piece)
    if buf:
        out.append("".join(buf))
    return out


def chunk_document(parsed: ParsedDocument) -> list[Chunk]:
    """按解析出的块与句子分段，保留页码与坐标。"""
    chunks: list[Chunk] = []
    for block in parsed.blocks:
        content = block.text.replace("\r\n", "\n").strip()
        if not content:
            continue
        block_clause = clause_no_of(content)
        for part in _group(_pieces(block)):
            # 块内续写的句子沿用所在块的条款号；自己带编号的以自己的为准
            chunks.append(
                Chunk(
                    clause_no=clause_no_of(part) or block_clause,
                    page_no=block.page_no,
                    bbox=_bbox(parsed, block),
                    text=part,
                    tokens=index_tokens(part),
                )
            )
    return chunks


# ---------- 建表与索引 ----------


async def ensure_schema() -> None:
    """幂等建表与索引。主程序统一建表时这里只补索引；单独使用时也能自建。"""
    engine = await db.startup()
    key = id(engine)
    if key in _schema_ready:
        return
    async with _schema_lock:
        if key in _schema_ready:
            return
        async with engine.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: Base.metadata.create_all(sync_conn, tables=[KBDocument.__table__, KBChunk.__table__])
            )
            await conn.execute(
                text(
                    "CREATE INDEX IF NOT EXISTS kb_chunks_tokens_gin "
                    "ON kb_chunks USING gin (to_tsvector('simple'::regconfig, tokens))"
                )
            )
        vector = False
        try:  # 单独一个事务：pgvector 不可用时不能连累建表
            async with engine.begin() as conn:
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                await conn.execute(
                    text(f"ALTER TABLE kb_chunks ADD COLUMN IF NOT EXISTS embedding vector({EMBED_DIM})")
                )
            vector = True
        except Exception as exc:  # noqa: BLE001 - 没有 pgvector 也要能用，关键词检索不依赖它
            log.warning("向量列未建，向量召回不可用（关键词检索照常）：%s %s", type(exc).__name__, exc)
        _schema_ready[key] = {"vector": vector}


# ---------- 向量（加分项） ----------


def embedding_enabled() -> bool:
    """INSPECTOR_KB_EMBEDDING=0 可以关掉向量，离线环境与测试用。"""
    return os.environ.get("INSPECTOR_KB_EMBEDDING", "1").strip().lower() not in {"0", "false", "off", "no"}


def _load_embedder():
    """首次使用时加载 fastembed 模型；失败就记下来，之后不再重试。"""
    if _embedder["tried"]:
        return _embedder["model"]
    _embedder["tried"] = True
    if not embedding_enabled():
        return None
    try:
        from fastembed import TextEmbedding

        settings = get_settings()
        if settings.hf_endpoint:
            os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)
        _embedder["model"] = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(settings.data_dir / "models"))
    except Exception as exc:  # noqa: BLE001 - 模型下不来就跳过，不影响入库
        log.warning("语义检索模型不可用，语义检索跳过（关键词检索照常）：%s %s", type(exc).__name__, exc)
        _embedder["model"] = None
    return _embedder["model"]


def _embed(texts: list[str]) -> list[str] | None:
    """把文本转成 pgvector 能直接吃的字面量；模型不可用时返回 None。"""
    model = _load_embedder()
    if model is None or not texts:
        return None
    try:
        vectors = [[float(value) for value in vector] for vector in model.embed(texts)]
    except Exception as exc:  # noqa: BLE001
        log.warning("嵌入计算失败，向量跳过：%s %s", type(exc).__name__, exc)
        return None
    if any(len(vector) != EMBED_DIM for vector in vectors):
        log.warning("嵌入维度与库里的 vector(%s) 不一致，向量跳过", EMBED_DIM)
        return None
    return ["[" + ",".join(f"{value:.6f}" for value in vector) + "]" for vector in vectors]


async def _write_embeddings(session: AsyncSession, chunk_ids: list[str], texts: list[str]) -> None:
    """尽力写向量：任何一步失败都只记日志，不影响已经入库的知识。"""
    if not chunk_ids or not _schema_ready.get(id(session.bind), {}).get("vector"):
        return
    vectors = await asyncio.to_thread(_embed, texts)
    if vectors is None:
        return
    try:
        for chunk_id, vector in zip(chunk_ids, vectors, strict=True):
            await session.execute(
                text("UPDATE kb_chunks SET embedding = CAST(:vector AS vector) WHERE id = :id"),
                {"vector": vector, "id": chunk_id},
            )
        await session.commit()
    except Exception as exc:  # noqa: BLE001
        log.warning("写入向量失败，已跳过：%s %s", type(exc).__name__, exc)
        await session.rollback()


# ---------- 入库 ----------


def _require_collection(collection: str) -> str:
    if collection not in COLLECTIONS:
        raise invalid(f"未知的知识库集合：{collection}", detail="可选：" + "、".join(COLLECTIONS))
    return collection


async def ingest_file(
    session: AsyncSession,
    *,
    path: Path,
    file_name: str,
    collection: str,
    title: str | None = None,
    source: str | None = None,
    legal_level: str | None = None,
    effective_from: date | None = None,
    effective_to: date | None = None,
    size: int = 0,
    sha256: str | None = None,
    mime: str | None = None,
    storage_path: str | None = None,
) -> KBDocument:
    """解析文件、分段、建索引，写成一条知识。文件本身由调用方落盘。"""
    _require_collection(collection)
    suffix = path.suffix.lower()
    if suffix not in REGISTRY:
        raise AppError(
            "PARSE_UNSUPPORTED_FORMAT",
            f"不支持的文件格式：{suffix or '无扩展名'}",
            detail="支持：" + "、".join(sorted(REGISTRY)),
        )
    try:
        parsed = await asyncio.to_thread(parse, path)
        chunks = await asyncio.to_thread(chunk_document, parsed)
    except AppError:
        raise
    except ValueError as exc:  # 解析器对损坏文件抛 ValueError
        raise AppError("PARSE_CORRUPTED", "文件损坏或无法解析，请重新导出后再上传", detail=str(exc)[:300]) from exc
    except Exception as exc:  # noqa: BLE001 - 其余解析异常同样按文件损坏处理
        raise AppError(
            "PARSE_CORRUPTED", "文件损坏或无法解析，请重新导出后再上传", detail=f"{type(exc).__name__}"
        ) from exc

    document = KBDocument(
        collection=collection,
        title=(title or Path(file_name).stem or file_name).strip()[:300],
        source=(source or "").strip()[:300] or None,
        legal_level=(legal_level or "").strip()[:50] or None,
        effective_from=effective_from,
        effective_to=effective_to,
        status="published",
        chunk_count=len(chunks),
        file_name=file_name[:255],
        storage_path=storage_path,
        sha256=sha256,
        mime=mime,
        size=size,
    )
    session.add(document)
    await session.flush()
    rows = [
        KBChunk(
            document_id=document.id,
            clause_no=chunk.clause_no,
            page_no=chunk.page_no,
            bbox=chunk.bbox,
            text=chunk.text,
            tokens=chunk.tokens,
        )
        for chunk in chunks
    ]
    session.add_all(rows)
    await session.commit()
    await session.refresh(document)
    await _write_embeddings(session, [row.id for row in rows], [row.text for row in rows])
    return document


# ---------- 查询 ----------


async def collection_counts(session: AsyncSession) -> list[dict]:
    """四个集合各自的条数；没有数据的集合也返回，条数为 0。"""
    rows = await session.execute(select(KBDocument.collection, func.count()).group_by(KBDocument.collection))
    counts = dict(rows.all())
    return [{"key": key, "label": label, "count": counts.get(key, 0)} for key, label in COLLECTIONS.items()]


async def list_documents(
    session: AsyncSession, *, collection: str | None = None, page: int = 1, size: int = 20
) -> tuple[list[KBDocument], int]:
    """分页列出知识；不传集合则列出全部。"""
    stmt = select(KBDocument)
    count_stmt = select(func.count()).select_from(KBDocument)
    if collection:
        _require_collection(collection)
        stmt = stmt.where(KBDocument.collection == collection)
        count_stmt = count_stmt.where(KBDocument.collection == collection)
    total = int((await session.execute(count_stmt)).scalar_one())
    stmt = stmt.order_by(KBDocument.created_at.desc(), KBDocument.id.desc()).offset((page - 1) * size).limit(size)
    return list((await session.execute(stmt)).scalars()), total


async def delete_document(session: AsyncSession, document_id: str) -> None:
    """删除一条知识：分段随外键级联删除，原文件一并清掉。"""
    document = await session.get(KBDocument, document_id)
    if document is None:
        raise not_found("知识", document_id)
    if document.storage_path:
        try:
            Path(get_settings().data_dir, document.storage_path).unlink(missing_ok=True)
        except OSError as exc:  # 原文件删不掉不能影响删库：检索用的是条目与分段
            log.warning("知识原文件未能删除：%s（%s）", document.storage_path, type(exc).__name__)
    await session.delete(document)
    await session.commit()


async def search(session: AsyncSession, *, q: str, collection: str | None = None, limit: int = 10) -> list[SearchHit]:
    """关键词检索：相关度倒序。先要求每个词都命中；一条都没有时放宽成任一词命中。查询为空或没有命中时返回空数组。"""
    tokens = query_tokens(q)
    if not tokens:
        return []
    if collection:
        _require_collection(collection)
    limit = max(1, min(limit, SEARCH_LIMIT_MAX))
    tsv = func.to_tsvector(literal_column("'simple'::regconfig"), KBChunk.tokens)
    tsquery = func.plainto_tsquery(literal_column("'simple'::regconfig"), tokens)
    order = case(
        (KBDocument.collection == "regulation", _COLLECTION_ORDER["regulation"]),
        (KBDocument.collection == "rule", _COLLECTION_ORDER["rule"]),
        (KBDocument.collection == "standard", _COLLECTION_ORDER["standard"]),
        (KBDocument.collection == "example", _COLLECTION_ORDER["example"]),
        else_=len(_COLLECTION_ORDER),
    )

    def statement(query):
        # 传了集合就只查这个集合；没传时同分按集合优先级排
        stmt = (
            select(
                KBChunk.id.label("chunk_id"),
                KBChunk.document_id.label("document_id"),
                KBDocument.title.label("document_title"),
                KBDocument.collection.label("collection"),
                KBChunk.clause_no.label("clause_no"),
                KBChunk.page_no.label("page_no"),
                KBChunk.bbox.label("bbox"),
                KBChunk.text.label("text"),
                func.ts_rank_cd(tsv, query).label("score"),
                KBDocument.source.label("source"),
            )
            .join(KBDocument, KBDocument.id == KBChunk.document_id)
            .where(tsv.op("@@")(query), KBDocument.status == "published")
            .order_by(func.ts_rank_cd(tsv, query).desc(), order.asc(), KBChunk.id.asc())
            .limit(limit)
        )
        return stmt.where(KBDocument.collection == collection) if collection else stmt

    rows = (await session.execute(statement(tsquery))).all()
    if not rows and len(tokens.split()) > 1:
        # “近三年业绩”里的“近三年”规则里没有：全部命中为空时，任一词命中也算，相关度低的排在后面
        words = [word for word in tokens.split() if len(word) >= 2 and SAFE_WORD.fullmatch(word)]
        if words:
            loose = func.to_tsquery(literal_column("'simple'::regconfig"), " | ".join(words))
            rows = (await session.execute(statement(loose))).all()
    return [SearchHit(**row._mapping) for row in rows]


# ---------- 规则种子 ----------


def rule_text(rule) -> str:
    """一条规则写成可检索的文本：编号、名称、类别、等级、依据与判定信号。"""
    lines = [
        f"规则 {rule.id}：{rule.name}",
        f"类别：{rule.category} {rule.category_name}",
        f"等级：{rule.grade}",
        f"依据：{rule.basis}",
        "判定信号：" + "；".join(pattern.pattern for pattern in rule.patterns),
    ]
    if rule.exclude:
        lines.append("排除情形：" + "、".join(rule.exclude))
    return "\n".join(lines)


async def seed_mid_rules_into_items(session: AsyncSession) -> int:
    """把标中（B 类）规则写进 knowledge_items 并直接发布。

    知识库检索走的是 knowledge_items（按已发布版本关联分段），而 kb_documents 是旧表。
    只往 kb_documents 种规则时，界面上“已导入文档”看得到、但检索检索不到——
    B 类规则必须同时进 knowledge_items，助手才查得到“投标保证金同源”这类规则。
    """
    from app.knowledge import items as item_service
    from app.knowledge.models import KnowledgeItem, KnowledgeVersion

    mid_config = load_mid_config()
    if not mid_config.rules:
        return 0
    mid_file = packs.rule_file("mid_bid")
    source = mid_file.relative_to(REPO_DIR).as_posix() if mid_file else "packs"
    existing = {
        title
        for title in (
            await session.execute(select(KnowledgeItem.title).where(KnowledgeItem.collection == "rule"))
        )
        .scalars()
        .all()
    }
    created = 0
    for rule in mid_config.rules.values():
        if rule.name in existing:
            continue
        # 正文写成与规则包同结构的 YAML：_write_segments 靠 parse_rule 取规则编号写进分段的 clause_no，
        # 写成纯文本时 clause_no 为空，检索结果就无法对上规则编号
        item = await item_service.create_item(
            session,
            collection="rule",
            layer="domain",
            domain="lighting-maintenance",
            title=rule.name,
            content=mid_rule_yaml(rule),
            source=source,
            strength=rule.strength if rule.strength in ("strong", "weak") else "weak",
        )
        version = await session.get(KnowledgeVersion, item.current_version_id)
        if version is not None:
            await item_service.publish_seeded(session, item, version)
        created += 1
    return created


def mid_rule_yaml(rule) -> str:
    """一条投标文件规则写成知识条目正文：与规则包同结构的 YAML。

    parse_rule 认这个结构，才能把规则编号写进分段的 clause_no（检索与命中统计要它）。
    说明性的字段（强度、看的是主体还是行为、法定情形、需要的数据）一并写进去，
    检索文本由 items._search_text 从这些字段拼出来。
    """
    payload = {
        "id": rule.id,
        "category": rule.category,
        "category_name": rule.category_name,
        "name": rule.name,
        "grade": rule.grade,
        "basis": rule.basis,
        "kind": "subject" if rule.kind == "subject" else "behavior",
        "strength": rule.strength,
        "statutory": bool(rule.statutory),
        "model_review": bool(rule.model_review),
        "needs": rule.needs,
        "note": rule.note,
        # 投标文件规则没有正则，判定信号用一句话写清看什么；parse_rule 只保留 patterns 列表
        "patterns": [rule.note or rule.basis or rule.name],
    }
    ordered = {key: value for key, value in payload.items() if value not in (None, "", [])}
    return __import__("yaml").safe_dump(ordered, allow_unicode=True, sort_keys=False)


def mid_rule_text(rule) -> str:
    """一条投标文件规则写成可检索的文本。

    与标前规则用同一套字段（编号、名称、类别、等级、依据、判定信号），
    另外写出强度、看的是主体还是行为、是否属法定“视为串通”、依赖什么资料。
    投标文件规则没有正则，判定信号写它看什么（对字段的比对口径）。
    """
    lines = [
        f"规则 {rule.id}：{rule.name}",
        f"类别：{rule.category} {rule.category_name}",
        f"等级：{rule.grade}",
        f"看的是：{'主体关联' if rule.kind == 'subject' else '行为特征'}",
        f"强度：{'强证据（单独可定档）' if rule.strength == 'strong' else '弱信号（需模型或证据支持）'}",
        f"法定视为串通：{'是' if rule.statutory else '否'}",
        f"依据：{rule.basis}",
    ]
    if rule.needs:
        lines.append("需要的数据：" + rule.needs)
    if rule.note:
        lines.append("使用边界：" + rule.note)
    return "\n".join(lines)


async def seed_rules(session: AsyncSession) -> int:
    """把领域包里的规则逐条写进规则库；已存在的（按规则编号）跳过。返回新增条数。

    两套规则都要进：标前（招标文件体检，A 类）与标中（围标串标分析，B 类）。
    只种子标前规则时，助手检索"投标保证金同源"这类 B 类规则会查不到任何内容。
    """
    rules = load_pre_rules()
    existing = set(
        (
            await session.execute(
                select(KBChunk.clause_no)
                .join(KBDocument, KBDocument.id == KBChunk.document_id)
                .where(KBDocument.collection == "rule")
            )
        )
        .scalars()
        .all()
    )
    source = PRE_RULES_PATH.relative_to(REPO_DIR).as_posix()
    created: list[tuple[str, str]] = []
    for rule in rules:
        if rule.id in existing:
            continue
        content = rule_text(rule)
        document = KBDocument(
            collection="rule",
            title=rule.name,
            source=source,
            status="published",
            chunk_count=1,
        )
        session.add(document)
        await session.flush()
        chunk = KBChunk(
            document_id=document.id,
            clause_no=rule.id,
            page_no=0,
            bbox=None,
            text=content,
            tokens=index_tokens(content),
        )
        session.add(chunk)
        created.append((chunk.id, content))
    await session.commit()
    # 投标文件规则（B 类）：与标前规则同一张知识表，来源标到 mid_bid.yaml
    mid_config = load_mid_config()
    mid_file = packs.rule_file("mid_bid")
    if mid_file is not None and mid_file.is_file():
        mid_source = mid_file.relative_to(REPO_DIR).as_posix()
        for rule in mid_config.rules.values():
            if rule.id in existing:
                continue
            content = mid_rule_text(rule)
            document = KBDocument(
                collection="rule",
                title=rule.name,
                source=mid_source,
                status="published",
                chunk_count=1,
            )
            session.add(document)
            await session.flush()
            chunk = KBChunk(
                document_id=document.id,
                clause_no=rule.id,
                page_no=0,
                bbox=None,
                text=content,
                tokens=index_tokens(content),
            )
            session.add(chunk)
            created.append((chunk.id, content))

    await session.commit()
    await _write_embeddings(session, [item[0] for item in created], [item[1] for item in created])
    # B 类规则同时写进 knowledge_items：知识库检索走那张表，只进 kb_documents 是查不到的
    try:
        await seed_mid_rules_into_items(session)
    except Exception as exc:  # noqa: BLE001 - 知识条目入库失败不影响 kb 规则的种子结果
        log.warning("标中规则写入知识条目失败：%s: %s", type(exc).__name__, str(exc)[:160])

    # 之前模型下不来、没算成向量的规则块，趁这次补上
    # 向量列是建表后补加的，模型类里没有它，这里直接写 SQL
    pending = (
        await session.execute(
            text(
                "SELECT c.id, c.text FROM kb_chunks c JOIN kb_documents d ON d.id = c.document_id "
                "WHERE d.collection = 'rule' AND c.embedding IS NULL LIMIT 500"
            )
        )
    ).all()
    if len(pending) > len(created):
        await _write_embeddings(session, [row[0] for row in pending], [row[1] for row in pending])
    return len(created)
