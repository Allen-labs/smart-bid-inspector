"""知识库与检索：入库、切块、条款号与坐标、检索、集合过滤、规则种子、删除。

测试用只挂知识库路由的应用：主程序的路由由别的模块统一挂载，这里不依赖它。
"""

from __future__ import annotations

import io
import os
import shutil
from pathlib import Path

import pymupdf
import pytest
from docx import Document as DocxDocument
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from sqlalchemy import delete

# 向量是加分项：测试不联网下载嵌入模型，关掉不影响关键词检索
os.environ.setdefault("INSPECTOR_KB_EMBEDDING", "0")

from app.api import kb  # noqa: E402
from app.core import db  # noqa: E402
from app.core.errors import install_handlers  # noqa: E402
from app.inspection.rules import load_mid_config, load_pre_rules  # noqa: E402
from app.kb import service  # noqa: E402
from app.kb.models import KBChunk, KBDocument  # noqa: E402
from app.main import prepare_database  # noqa: E402

CLAUSE_1 = "第三条 投标人应当具备独立承担民事责任的能力。"
CLAUSE_2 = "3.1 投标保证金应当在投标截止时间前递交。"


@pytest.fixture
async def kb_client():
    """每个用例从空知识库开始：清空两张表与上传目录。"""
    await prepare_database()
    async with db.session_factory()() as session:
        await session.execute(delete(KBChunk))
        await session.execute(delete(KBDocument))
        await session.commit()
    shutil.rmtree(Path(os.environ["INSPECTOR_DATA_DIR"]) / "kb", ignore_errors=True)

    app = FastAPI(title="kb-test")
    install_handlers(app)
    app.include_router(kb.router, prefix="/api")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


def _pdf(pages: list[str]) -> bytes:
    """带中文的 PDF：pymupdf 默认字体没有中文字形，必须指定 china-s。"""
    doc = pymupdf.open()
    for text in pages:
        doc.new_page().insert_text((72, 72), text, fontname="china-s", fontsize=12)
    data = doc.tobytes()
    doc.close()
    return data


def _docx(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_paragraph(text)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


async def _upload(client, *, name: str, data: bytes, collection: str = "regulation", **extra):
    return await client.post(
        "/api/kb/documents",
        files={"file": (name, data, "application/octet-stream")},
        data={"collection": collection, **extra},
    )


async def test_pdf_ingest_then_search_returns_clause_page_and_bbox(kb_client):
    created = await _upload(
        kb_client,
        name="招标投标法实施条例.pdf",
        data=_pdf([CLAUSE_1, CLAUSE_2]),
        title="招标投标法实施条例",
        source="国务院令第613号",
        legal_level="行政法规",
        effective_from="2012-02-01",
    )
    assert created.status_code == 201
    document = created.json()
    assert set(document) == {
        "id",
        "collection",
        "title",
        "source",
        "legal_level",
        "effective_from",
        "effective_to",
        "status",
        "chunk_count",
        "created_at",
    }
    assert document["collection"] == "regulation"
    assert document["title"] == "招标投标法实施条例"
    assert document["source"] == "国务院令第613号"
    assert document["legal_level"] == "行政法规"
    assert document["effective_from"] == "2012-02-01"
    assert document["effective_to"] is None
    assert document["status"] == "published"
    assert document["chunk_count"] == 2  # 两页各一块

    # 第二页的条款：条款号、页码、坐标都对得上
    hits = (await kb_client.get("/api/kb/search", params={"q": "投标保证金", "collection": "regulation"})).json()
    assert len(hits) == 1
    hit = hits[0]
    assert set(hit) == {
        "chunk_id",
        "document_id",
        "document_title",
        "collection",
        "clause_no",
        "page_no",
        "bbox",
        "text",
        "score",
        "source",
    }
    assert hit["document_id"] == document["id"]
    assert hit["document_title"] == "招标投标法实施条例"
    assert hit["collection"] == "regulation"
    assert hit["source"] == "国务院令第613号"
    assert hit["clause_no"] == "3.1"
    assert hit["page_no"] == 2
    assert hit["bbox"] and len(hit["bbox"]) == 4
    assert hit["bbox"][2] > hit["bbox"][0] and hit["bbox"][3] > hit["bbox"][1]
    assert "投标保证金" in hit["text"]
    assert hit["score"] > 0

    # 第一页的中文条款号
    hits = (await kb_client.get("/api/kb/search", params={"q": "第三条"})).json()
    assert len(hits) == 1
    assert hits[0]["clause_no"] == "第三条"
    assert hits[0]["page_no"] == 1
    assert "独立承担民事责任" in hits[0]["text"]


async def test_word_document_has_no_coordinates(kb_client):
    created = await _upload(
        kb_client,
        name="政府采购法.docx",
        data=_docx("第五条 供应商应当提供营业执照副本。"),
        title="政府采购法",
    )
    assert created.status_code == 201
    assert created.json()["chunk_count"] == 1

    hits = (await kb_client.get("/api/kb/search", params={"q": "营业执照"})).json()
    assert len(hits) == 1
    assert hits[0]["clause_no"] == "第五条"
    assert hits[0]["page_no"] == 1
    assert hits[0]["bbox"] is None  # Word 没有版面坐标


async def test_seed_writes_every_rule_once(kb_client):
    # 两套规则都要种进知识库：标前（招标文件体检，A 类）与标中（围标串标分析，B 类）。
    # 只种标前规则时，检索“投标保证金同源”这类 B 类规则会查不到任何内容。
    pre_rules = load_pre_rules()
    mid_rules = load_mid_config().rules
    expected = len(pre_rules) + len(mid_rules)
    created = (await kb_client.post("/api/kb/seed")).json()
    assert created == {"added": expected}

    collections = (await kb_client.get("/api/kb/collections")).json()
    assert collections == [
        {"key": "regulation", "label": "法规库", "count": 0},
        {"key": "rule", "label": "规则库", "count": expected},
        {"key": "standard", "label": "标准库", "count": 0},
        {"key": "example", "label": "范例库", "count": 0},
    ]

    # B 类规则能被检索到，且带编号
    hits = (await kb_client.get("/api/kb/search", params={"q": "保证金", "collection": "rule"})).json()
    assert hits and any(str(hit.get("clause_no", "")).startswith("B") for hit in hits)

    # 再写一次：已存在的跳过
    assert (await kb_client.post("/api/kb/seed")).json() == {"added": 0}

    page = (await kb_client.get("/api/kb/documents", params={"collection": "rule", "size": 100})).json()
    assert page["total"] == expected
    assert len(page["items"]) == expected
    assert all(item["collection"] == "rule" and item["chunk_count"] == 1 for item in page["items"])
    # 两套规则各自的来源文件
    sources = {item["source"] for item in page["items"]}
    assert sources == {
        "packs/lighting-maintenance/rules/pre_tender.yaml",
        "packs/lighting-maintenance/rules/mid_bid.yaml",
    }

    # 分页
    second = (await kb_client.get("/api/kb/documents", params={"collection": "rule", "page": 2, "size": 10})).json()
    assert second["total"] == expected
    assert len(second["items"]) == max(0, min(10, expected - 10))

    # 规则可检索：条款号是规则编号，没有页码与坐标
    hits = (await kb_client.get("/api/kb/search", params={"q": "注册资本", "collection": "rule"})).json()
    assert hits
    by_clause = {hit["clause_no"]: hit for hit in hits}
    assert "A3-01" in by_clause
    hit = by_clause["A3-01"]
    assert hit["collection"] == "rule"
    assert hit["page_no"] == 0
    assert hit["bbox"] is None
    assert "注册资本" in hit["text"]
    assert "第十七条" in hit["text"]  # 依据也在可检索的正文里


async def test_deleted_document_is_not_searchable(kb_client):
    created = await _upload(
        kb_client,
        name="招标投标法.pdf",
        data=_pdf([CLAUSE_1]),
        title="招标投标法",
    )
    assert created.status_code == 201
    document_id = created.json()["id"]
    assert (await kb_client.get("/api/kb/search", params={"q": "独立承担民事责任"})).json()

    response = await kb_client.delete(f"/api/kb/documents/{document_id}")
    assert response.status_code == 204
    assert (await kb_client.get("/api/kb/search", params={"q": "独立承担民事责任"})).json() == []
    assert (await kb_client.get("/api/kb/documents")).json()["total"] == 0
    # 原文件一并清掉
    uploads = Path(os.environ["INSPECTOR_DATA_DIR"]) / "kb" / "uploads"
    assert list(uploads.glob("*")) == []

    # 删不存在的：统一错误结构
    response = await kb_client.delete(f"/api/kb/documents/{document_id}")
    assert response.status_code == 404
    assert response.json()["code"] == "SYS_NOT_FOUND"


async def test_collection_filter_and_empty_result(kb_client):
    await kb_client.post("/api/kb/seed")
    await _upload(kb_client, name="招标投标法.pdf", data=_pdf([CLAUSE_1]), title="招标投标法")

    everything = (await kb_client.get("/api/kb/search", params={"q": "独立承担民事责任"})).json()
    assert everything
    assert all(hit["collection"] == "regulation" for hit in everything)

    # 集合过滤：规则库里没有这条法规
    assert (await kb_client.get("/api/kb/search", params={"q": "独立承担民事责任", "collection": "rule"})).json() == []
    only_regulation = (
        await kb_client.get("/api/kb/search", params={"q": "独立承担民事责任", "collection": "regulation"})
    ).json()
    assert len(only_regulation) == len(everything)

    # 反过来：规则库的词在法规库里查不到
    assert (await kb_client.get("/api/kb/search", params={"q": "注册资本", "collection": "rule"})).json()
    assert (await kb_client.get("/api/kb/search", params={"q": "注册资本", "collection": "regulation"})).json() == []

    # limit 生效
    assert (
        len((await kb_client.get("/api/kb/search", params={"q": "投标", "collection": "rule", "limit": 1})).json()) == 1
    )

    # 查不到的词、空查询：空数组，不报错
    assert (await kb_client.get("/api/kb/search", params={"q": "量子纠缠暗物质"})).json() == []
    assert (await kb_client.get("/api/kb/search", params={"q": ""})).json() == []

    # 未知集合
    response = await kb_client.get("/api/kb/search", params={"q": "注册资本", "collection": "unknown"})
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"


async def test_upload_rejects_bad_format_bad_file_and_oversize(kb_client, monkeypatch):
    # 不支持的格式：旧版 Office 与图片
    response = await _upload(kb_client, name="旧表.xls", data=b"hello")
    assert response.status_code == 400
    assert response.json()["code"] == "PARSE_UNSUPPORTED_FORMAT"

    response = await _upload(kb_client, name="照片.png", data=b"PNG")
    assert response.status_code == 400
    assert response.json()["code"] == "PARSE_UNSUPPORTED_FORMAT"

    # 未知集合
    response = await _upload(kb_client, name="law.pdf", data=_pdf([CLAUSE_1]), collection="unknown")
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"

    # 空文件
    response = await _upload(kb_client, name="empty.pdf", data=b"")
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"

    # 损坏的 PDF：解析失败，文件不入库
    response = await _upload(kb_client, name="broken.pdf", data=b"this is not a pdf at all")
    assert response.status_code == 400
    assert response.json()["code"] == "PARSE_CORRUPTED"
    assert (await kb_client.get("/api/kb/documents")).json()["total"] == 0

    # 超过大小上限（把上限调小，免得测试真的传 50 MB）
    monkeypatch.setattr(service, "MAX_BYTES", 16)
    response = await _upload(kb_client, name="law.pdf", data=_pdf([CLAUSE_1]))
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"
    assert (await kb_client.get("/api/kb/documents")).json()["total"] == 0

    # 日期格式不对
    monkeypatch.undo()

    # 已支持的纯文本：能正常入库（放在上限复原之后，否则会撞上临时调小的上限）
    response = await _upload(kb_client, name="说明.txt", data="投标保证金须从基本账户转出。".encode())
    assert response.status_code == 201
    response = await _upload(kb_client, name="law.pdf", data=_pdf([CLAUSE_1]), effective_from="2012/2/1")
    assert response.status_code == 422
    assert response.json()["code"] == "SYS_INVALID_INPUT"
