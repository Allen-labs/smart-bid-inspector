"""把条目的正文变成可检索的分段，并尽力补上语义检索要用的向量。

分段按条款与句子切，不按固定字数：条款号、页码、坐标都留着，检索结果可以直接回到原文。
向量只是加分项：模型可用时写进 pgvector；不可用就如实跳过，关键词检索照常，接口不会因此报错。
"""

from __future__ import annotations

import asyncio
import logging
import os
import re
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.kb.models import KBChunk

log = logging.getLogger("inspector")

SEGMENT_TARGET = 480  # 拼段时希望每段不超过的字数
SEGMENT_MAX = 800  # 单句超长时按这个长度硬切
EMBED_MODEL = "BAAI/bge-small-zh-v1.5"  # 512 维，与库里的 vector(512) 对应
EMBED_DIM = 512

# 条款号：数字编号、一二三、（一）、第X条。与要求抽取用同一套写法，分段与要求对得上。
CLAUSE_RE = re.compile(
    r"^\s*((?:\d+(?:\.\d+)*)|(?:[一二三四五六七八九十]+[、．.])|(?:（[一二三四五六七八九十]+）)|(?:第[一二三四五六七八九十\d]+[条款]))"
)
_SENTENCE_RE = re.compile(r"[^。！？；!?;\n]+[。！？；!?;\n]*")

_jieba = None
_embedder: dict[str, object] = {"tried": False, "model": None}
_vector_column: dict[int, bool] = {}


@dataclass
class Segment:
    """一个分段：条款号、页码、坐标、原文、分词结果。"""

    clause_no: str | None
    page_no: int
    bbox: list[float] | None
    text: str
    tokens: str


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


def clause_no_of(text_value: str) -> str | None:
    found = CLAUSE_RE.match(text_value)
    return found.group(1).strip() if found else None


# ---------- 分段 ----------


def _group(pieces: list[str]) -> list[str]:
    """把句子拼成段：不超过目标长度就接着拼，超长的单句硬切。"""
    out: list[str] = []
    buf: list[str] = []
    size = 0
    for piece in pieces:
        if len(piece) > SEGMENT_MAX:
            if buf:
                out.append("".join(buf))
                buf, size = [], 0
            out.extend(piece[start : start + SEGMENT_MAX] for start in range(0, len(piece), SEGMENT_MAX))
            continue
        if buf and size + len(piece) > SEGMENT_TARGET:
            out.append("".join(buf))
            buf, size = [], 0
        buf.append(piece)
        size += len(piece)
    if buf:
        out.append("".join(buf))
    return out


def segments_of_text(content: str, *, page_no: int = 0, bbox: list[float] | None = None) -> list[Segment]:
    """正文按句子分段；带条款号的句子自己成段，条款号跟着段走。"""
    pieces = [part.strip() for part in _SENTENCE_RE.findall(content.replace("\r\n", "\n")) if part.strip()]
    out: list[Segment] = []
    for part in _group(pieces):
        out.append(
            Segment(clause_no=clause_no_of(part), page_no=page_no, bbox=bbox, text=part, tokens=index_tokens(part))
        )
    return out


def single_segment(content: str) -> list[Segment]:
    """一条就是一段：规则、术语这类短内容，分开反而丢上下文。"""
    content = content.strip()
    if not content:
        return []
    return [Segment(clause_no=clause_no_of(content), page_no=0, bbox=None, text=content, tokens=index_tokens(content))]


def segments_of_blocks(parsed) -> list[Segment]:
    """上传的文件：按解析出的块与句子分段，保留页码与坐标。"""
    out: list[Segment] = []
    for block in parsed.blocks:
        content = block.text.replace("\r\n", "\n").strip()
        if not content:
            continue
        block_clause = clause_no_of(content)
        if block.kind == "table":
            pieces = [part.strip() for part in content.split(" | ") if part.strip()]
        else:
            pieces = [part.strip() for part in _SENTENCE_RE.findall(content) if part.strip()]
        for part in _group(pieces):
            out.append(
                Segment(
                    # 块内续写的句子沿用所在块的条款号；自己带编号的以自己的为准
                    clause_no=clause_no_of(part) or block_clause,
                    page_no=block.page_no,
                    bbox=_bbox_of(parsed, block),
                    text=part,
                    tokens=index_tokens(part),
                )
            )
    return out


def _bbox_of(parsed, block) -> list[float] | None:
    """PDF 有版面坐标；Word、Excel 没有，置零的框一律返回 None。"""
    if not getattr(parsed, "has_coordinates", False):
        return None
    x0, y0, x1, y1 = (float(v) for v in block.bbox)
    if not (x1 > x0 and y1 > y0):
        return None
    return [x0, y0, x1, y1]


# ---------- 写入 ----------


async def write_segments(
    session: AsyncSession,
    *,
    item_id: str,
    version_id: str,
    layer: str,
    domain: str | None,
    segments: list[Segment],
) -> list[KBChunk]:
    """把分段写进 kb_chunks，并尽力补向量。返回写入的分段。"""
    rows = [
        KBChunk(
            item_id=item_id,
            version_id=version_id,
            layer=layer,
            domain=domain,
            clause_no=segment.clause_no,
            page_no=segment.page_no,
            bbox=segment.bbox,
            text=segment.text,
            tokens=segment.tokens,
        )
        for segment in segments
    ]
    session.add_all(rows)
    await session.flush()
    await write_embeddings(session, [row.id for row in rows], [row.text for row in rows])
    return rows


async def replace_segments(
    session: AsyncSession,
    *,
    item_id: str,
    version_id: str,
    layer: str,
    domain: str | None,
    segments: list[Segment],
) -> list[KBChunk]:
    """一个版本只有一套分段：重写之前先把这一版旧的分段清掉。"""
    await session.execute(
        text("DELETE FROM kb_chunks WHERE item_id = :item_id AND version_id = :version_id"),
        {"item_id": item_id, "version_id": version_id},
    )
    return await write_segments(
        session, item_id=item_id, version_id=version_id, layer=layer, domain=domain, segments=segments
    )


# ---------- 语义检索用的向量（加分项） ----------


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

        from app.core.config import get_settings

        settings = get_settings()
        if settings.hf_endpoint:
            os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)
        _embedder["model"] = TextEmbedding(model_name=EMBED_MODEL, cache_dir=str(settings.data_dir / "models"))
    except Exception as exc:  # noqa: BLE001 - 模型下不来就跳过，不影响入库
        log.warning("语义检索模型不可用，向量跳过（关键词检索照常）：%s %s", type(exc).__name__, exc)
        _embedder["model"] = None
    return _embedder["model"]


def embed_texts(texts: list[str]) -> list[str] | None:
    """把文本转成 pgvector 能直接吃的字面量；模型不可用时返回 None。"""
    model = _load_embedder()
    if model is None or not texts:
        return None
    try:
        vectors = [[float(value) for value in vector] for vector in model.embed(texts)]
    except Exception as exc:  # noqa: BLE001
        log.warning("语义检索向量计算失败，已跳过：%s %s", type(exc).__name__, exc)
        return None
    if any(len(vector) != EMBED_DIM for vector in vectors):
        log.warning("语义检索向量维度与库里的 vector(%s) 不一致，已跳过", EMBED_DIM)
        return None
    return ["[" + ",".join(f"{value:.6f}" for value in vector) + "]" for vector in vectors]


async def vector_ready(session: AsyncSession) -> bool:
    """库里有没有向量列：没有 pgvector 时没有这一列，检索就走关键词一条通道。"""
    key = id(session.bind)
    if key in _vector_column:
        return _vector_column[key]
    row = await session.execute(
        text("SELECT 1 FROM information_schema.columns WHERE table_name = 'kb_chunks' AND column_name = 'embedding'")
    )
    ready = row.first() is not None
    _vector_column[key] = ready
    return ready


async def write_embeddings(session: AsyncSession, chunk_ids: list[str], texts: list[str]) -> bool:
    """尽力写向量：任何一步失败都只记日志，不影响已经入库的知识。返回是否真的写了。"""
    if not chunk_ids or not embedding_enabled() or not await vector_ready(session):
        return False
    vectors = await asyncio.to_thread(embed_texts, texts)
    if vectors is None:
        return False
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
        return False
    return True


async def query_vector(query: str) -> str | None:
    """把查询转成向量字面量；模型不可用时返回 None，检索只走关键词。"""
    if not embedding_enabled():
        return None
    vectors = await asyncio.to_thread(embed_texts, [query])
    return vectors[0] if vectors else None
