"""知识库分级接口：状态机、审核权限与起草审核分离、层级加权的检索、沉淀候选、路径穿越。

用例直连主程序（conftest 的 `client` 已按管理员登录），只通过 HTTP 调 /api/knowledge 与
/api/projects/{id}/knowledge，不绕开接口去调业务函数（项目知识的写入没有 HTTP 出口，
按契约 3.6 只有 GET，所以项目知识那一条用例的数据用服务函数准备）。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import delete, select, text, update

# 向量是加分项：测试不联网下载嵌入模型，关掉不影响关键词检索
os.environ.setdefault("INSPECTOR_KB_EMBEDDING", "0")

from conftest import TEST_ADMIN  # noqa: E402

from app.audit.models import AuditLog  # noqa: E402
from app.core import db  # noqa: E402
from app.knowledge.models import (  # noqa: E402
    KnowledgeItem,
    KnowledgePromotion,
    KnowledgeReview,
    KnowledgeVersion,
)
from app.main import prepare_database  # noqa: E402

PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\ntrailer\n<<>>\n%%EOF\n"


@pytest.fixture
async def kb(client):
    """每个用例从空的知识库开始：四张表与挂在新条目下的分段都清掉。"""
    await prepare_database()
    factory = db.session_factory()
    async with factory() as session:
        await session.execute(delete(KnowledgePromotion))
        await session.execute(delete(KnowledgeReview))
        await session.execute(delete(KnowledgeVersion))
        await session.execute(delete(KnowledgeItem))
        await session.execute(text("DELETE FROM kb_chunks WHERE item_id IS NOT NULL"))
        await session.commit()
    yield client


async def _create(client, **fields):
    response = await client.post("/api/knowledge/items", json=fields)
    assert response.status_code == 201, response.text
    return response.json()


async def _login_admin(login_as):
    return await login_as("admin", username=TEST_ADMIN)


async def _publish(client, login_as, **fields):
    """建草稿 → 提交 → 换规则维护人审核通过 → 发布，返回（条目, 发布响应）。

    每次先从管理员登录：上一个用例可能把客户端留在了别的角色上。
    """
    await login_as("admin", username=TEST_ADMIN)
    item = await _create(client, **fields)
    submitted = await client.post(
        f"/api/knowledge/items/{item['id']}/submit", json={"note": "", "scope": "domain"}
    )
    assert submitted.status_code == 200, submitted.text
    await login_as("rule_maintainer")
    reviewed = await client.post(
        f"/api/knowledge/items/{item['id']}/review", json={"decision": "approve", "note": "同意"}
    )
    assert reviewed.status_code == 200, reviewed.text
    # 前端发布时只发 POST、不带请求体
    published = await client.post(f"/api/knowledge/items/{item['id']}/publish")
    assert published.status_code == 200, published.text
    return item, published.json()


async def test_collections_and_state_machine(kb, login_as):
    collections = (await kb.get("/api/knowledge/collections")).json()
    # 九个集合：前三类是本单位持续沉淀的内部知识，后六类是随系统发布的依据与做法
    assert [row["key"] for row in collections] == [
        "document",
        "company",
        "policy",
        "regulation",
        "rule",
        "standard",
        "example",
        "case",
        "term",
    ]
    assert all("layers" in row and "published" in row for row in collections)
    assert all(row["count"] == 0 for row in collections)

    # 新建即为草稿，第一个版本也是草稿
    created = await _create(
        kb,
        collection="standard",
        layer="shared",
        title="投标保证金收取标准",
        content="第一条 投标保证金不得超过采购项目预算金额的百分之二。",
        source="内部规范",
    )
    item_id = created["id"]
    assert created["status"] == "draft"
    assert created["version_no"] == 1
    assert created["created_by"] == TEST_ADMIN

    detail = (await kb.get(f"/api/knowledge/items/{item_id}")).json()
    assert set(detail) == {
        "item",
        "current_version",
        "published_version",
        "versions",
        "reviews",
        "related_rules",
    }
    assert detail["item"]["id"] == item_id
    # 字段与前端 lib/types/knowledge.ts 的 KnowledgeItem 对齐（后端没有的列如实返回 null）
    assert set(detail["item"]) == {
        "id",
        "collection",
        "layer",
        "domain",
        "project_id",
        "title",
        "source",
        "source_url",
        "legal_level",
        "effective_from",
        "effective_to",
        "wording",
        "credibility",
        "status",
        "current_version_id",
        "published_version_id",
        "replaced_by",
        "created_by",
        "reviewed_by",
        "published_at",
        "created_at",
        "updated_at",
        "version_no",
        "project_name",
        "created_by_name",
        "reviewed_by_name",
        "replaced_by_title",
        "strength",
        "enabled",
        "hit_count",
        "project_kind",
        "origin",
        "needs_recheck",
        "recheck_reason",
    }
    assert set(detail["current_version"]) == {
        "id",
        "item_id",
        "version_no",
        "content",
        "file_id",
        "created_by",
        "created_at",
        "created_by_name",
        "note",
        "state",
        "scope",
        "embedding_status",
    }
    # 后端没有版本说明列：如实给 null，不是缺字段
    assert detail["current_version"]["note"] is None
    assert detail["current_version"]["state"] == "draft"
    assert detail["current_version"]["content"].startswith("第一条")
    assert detail["published_version"] is None
    assert len(detail["versions"]) == 1

    # 草稿可以改：生成第二版草稿
    updated = await kb.put(
        f"/api/knowledge/items/{item_id}", json={"content": "第一条 投标保证金不得超过预算金额的百分之二。修订。"}
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version_no"] == 2

    # 提交审核后状态为待审，草稿不能再改
    submitted = await kb.post(
        f"/api/knowledge/items/{item_id}/submit", json={"note": "请审", "scope": "domain"}
    )
    assert submitted.status_code == 200, submitted.text
    assert submitted.json()["status"] == "pending"
    blocked = await kb.put(f"/api/knowledge/items/{item_id}", json={"content": "偷偷改"})
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "SYS_CONFLICT"

    # 起草人不能审自己的条目
    self_review = await kb.post(
        f"/api/knowledge/items/{item_id}/review", json={"decision": "approve", "note": "自己批"}
    )
    assert self_review.status_code == 409
    assert self_review.json()["code"] == "KB_REVIEW_SELF"

    # 待审队列里有这一条，带条目与版本
    queue = (await kb.get("/api/knowledge/review-queue")).json()
    assert queue["total"] == 1
    assert queue["items"][0]["item"]["id"] == item_id
    assert queue["items"][0]["version"]["state"] == "pending"

    # 换规则维护人审核通过，再由他发布
    await login_as("rule_maintainer")
    reviewed = await kb.post(
        f"/api/knowledge/items/{item_id}/review", json={"decision": "approve", "note": "符合要求"}
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["status"] == "pending"  # 审核通过但还没发布

    published = await kb.post(f"/api/knowledge/items/{item_id}/publish", json={"note": "发布"})
    assert published.status_code == 200, published.text
    assert published.json()["item"]["status"] == "published"
    assert published.json()["pending_approval"] is False

    # 已发布不可改
    blocked = await kb.put(f"/api/knowledge/items/{item_id}", json={"content": "发布后再改"})
    assert blocked.status_code == 409

    # 详情里已发布版本与审核记录都在
    detail = (await kb.get(f"/api/knowledge/items/{item_id}")).json()
    assert detail["item"]["status"] == "published"
    assert detail["published_version"]["id"] == detail["current_version"]["id"]
    assert detail["current_version"]["state"] == "published"
    assert [review["decision"] for review in detail["reviews"]] == ["approve"]
    assert detail["reviews"][0]["version_no"] == 2
    assert detail["reviews"][0]["reviewer_name"] == "测试rule_maintainer"

    # 列表按层与状态过滤，带版本号
    listed = (await kb.get("/api/knowledge/items", params={"layer": "shared", "status": "published"})).json()
    assert listed["total"] == 1
    assert listed["items"][0]["version_no"] == 2

    # 废止：只废止不删除
    deprecated = await kb.post(
        f"/api/knowledge/items/{item_id}/deprecate", json={"reason": "已被新标准替代"}
    )
    assert deprecated.status_code == 200, deprecated.text
    assert deprecated.json()["status"] == "deprecated"
    assert (await kb.get(f"/api/knowledge/items/{item_id}")).json()["item"]["status"] == "deprecated"
    # 已废止的不能再提交审核
    again = await kb.post(f"/api/knowledge/items/{item_id}/submit", json={"note": "", "scope": "domain"})
    assert again.status_code == 409

    # 写操作都留了审计
    async with db.session_factory()() as session:
        actions = (
            await session.execute(select(AuditLog.action).where(AuditLog.object_id == item_id))
        ).scalars().all()
    for action in (
        "knowledge.create",
        "knowledge.update",
        "knowledge.submit",
        "knowledge.review",
        "knowledge.publish",
        "knowledge.deprecate",
    ):
        assert action in actions


async def test_permissions_follow_route_table(kb, login_as):
    # 访客：能看列表（登录即可），不能写、不能看待审队列
    await login_as("guest")
    assert (await kb.get("/api/knowledge/items")).status_code == 200
    denied = await kb.post(
        "/api/knowledge/items", json={"collection": "standard", "layer": "shared", "title": "越权新建"}
    )
    assert denied.status_code == 403
    assert denied.json()["code"] == "AUTH_FORBIDDEN"
    assert (await kb.get("/api/knowledge/review-queue")).status_code == 403
    assert (await kb.get("/api/knowledge/promotions", params={"status": "pending"})).status_code == 403

    # 规则维护人：能维护条目，但没有复核权，不能提交沉淀候选
    await login_as("rule_maintainer")
    assert (await kb.get("/api/knowledge/review-queue")).status_code == 200
    promotion = await kb.post(
        "/api/knowledge/promotions",
        json={
            "source_type": "rule_miss",
            "proposed_layer": "domain",
            "proposed_collection": "rule",
            "content": "规则没覆盖的新情形",
        },
    )
    assert promotion.status_code == 403

    # 管理员：能提交沉淀候选（finding.review）
    await _login_admin(login_as)
    assert (
        await kb.post(
            "/api/knowledge/promotions",
            json={
                "source_type": "rule_miss",
                "proposed_layer": "domain",
                "proposed_collection": "rule",
                "content": "规则没覆盖的新情形",
            },
        )
    ).status_code == 201


async def test_search_applies_layer_weights(kb, login_as):
    await _publish(
        kb,
        login_as,
        collection="standard",
        layer="shared",
        title="公用：保证金上限",
        content="投标保证金不得超过采购项目预算金额的百分之二。",
    )
    await _publish(
        kb,
        login_as,
        collection="standard",
        layer="domain",
        domain="lighting-maintenance",
        title="领域：保证金上限",
        content="投标保证金不得超过采购项目预算金额的百分之二。",
    )

    response = await kb.post("/api/knowledge/search", json={"query": "保证金", "top_k": 10})
    assert response.status_code == 200, response.text
    hits = response.json()
    # 字段与前端 KnowledgeSearchHit 对齐，且补上了来源与原件入口
    assert set(hits[0]) == {
        "item_id",
        "version_id",
        "chunk_id",
        "text",
        "page_no",
        "bbox",
        "clause_no",
        "title",
        "collection",
        "layer",
        "score",
        "layer_weight",
        "insufficient",
        "conflicts",
        "source",
        "source_url",
        "file_id",
        "status",
    }
    by_layer = {hit["layer"]: hit for hit in hits}
    assert set(by_layer) == {"shared", "domain"}
    assert by_layer["shared"]["layer_weight"] == 1.0
    assert by_layer["domain"]["layer_weight"] == 1.1
    # 同样的正文，层级高的排前面：项目 > 领域 > 公用
    assert by_layer["domain"]["score"] > by_layer["shared"]["score"]
    assert all(hit["collection"] == "standard" for hit in hits)
    assert all(hit["insufficient"] is False for hit in hits)

    # 层级过滤：只要公用
    only_shared = (
        await kb.post("/api/knowledge/search", json={"query": "保证金", "layers": ["shared"]})
    ).json()
    assert [hit["layer"] for hit in only_shared] == ["shared"]

    # 集合过滤与未知取值
    only_rules = (
        await kb.post(
            "/api/knowledge/search", json={"query": "保证金", "collections": ["rule"]}
        )
    ).json()
    assert only_rules == []
    unknown = await kb.post("/api/knowledge/search", json={"query": "保证金", "collections": ["bogus"]})
    assert unknown.status_code == 422

    # 契约里的 query 与前端可能发的 q 都认；空查询返回空数组
    assert (await kb.post("/api/knowledge/search", json={"q": "保证金"})).status_code == 200
    assert (await kb.post("/api/knowledge/search", json={"query": ""})).json() == []


async def test_promotion_approval_creates_pending_item(kb, login_as):
    await _login_admin(login_as)
    created = await kb.post(
        "/api/knowledge/promotions",
        json={
            "source_type": "finding",
            "source_id": "finding-1",
            "proposed_layer": "domain",
            "proposed_collection": "rule",
            "content": "投标人之间存在关联关系时应单独留痕",
            "note": "复核时发现的漏项",
            "title": "关联关系留痕",
            "source": "项目 P1 的审查发现",
            # 候选表没有领域列，接口把领域记在 extra 里，通过后生成领域知识条目要用
            "domain": "lighting-maintenance",
        },
    )
    assert created.status_code == 201, created.text
    promotion = created.json()
    assert promotion["status"] == "pending"
    assert promotion["title"] == "关联关系留痕"
    assert promotion["source_label"] == "项目 P1 的审查发现"
    assert promotion["extra"]["domain"] == "lighting-maintenance"
    assert set(promotion) == {
        "id",
        "source_type",
        "source_id",
        "project_id",
        "proposed_layer",
        "proposed_collection",
        "content",
        "note",
        "status",
        "created_by",
        "created_at",
        "created_by_name",
        "project_name",
        "source_label",
        "decided_by",
        "decided_by_name",
        "decided_at",
        "decision_note",
        "item_id",
        "title",
        "source",
        "extra",
    }

    listed = (await kb.get("/api/knowledge/promotions", params={"status": "pending"})).json()
    assert listed["total"] == 1

    approved = await kb.post(
        f"/api/knowledge/promotions/{promotion['id']}/review",
        json={"decision": "approve", "note": "可以沉淀"},
    )
    assert approved.status_code == 200, approved.text
    body = approved.json()
    assert body["status"] == "approved"
    assert body["item_id"]

    # 通过后生成的是待审条目，不是直接发布
    detail = (await kb.get(f"/api/knowledge/items/{body['item_id']}")).json()
    assert detail["item"]["status"] == "pending"
    assert detail["item"]["layer"] == "domain"
    assert detail["item"]["domain"] == "lighting-maintenance"
    assert detail["item"]["origin"] == f"promotion:{promotion['id']}"
    queue = (await kb.get("/api/knowledge/review-queue")).json()
    assert any(entry["item"]["id"] == body["item_id"] for entry in queue["items"])

    # 处理过的候选不能再处理
    again = await kb.post(
        f"/api/knowledge/promotions/{promotion['id']}/review",
        json={"decision": "reject", "note": "再退一次"},
    )
    assert again.status_code == 409


async def test_rules_list_and_update(kb, login_as):
    rule_text = (
        "id: TEST-A3-01\n"
        "category: A3\n"
        "category_name: 资质\n"
        "name: 注册资本不得低于一百万元\n"
        "grade: high\n"
        "basis: 招标投标法实施条例\n"
        "patterns:\n"
        "  - 注册资本\n"
        "exclude: []\n"
    )
    item, _ = await _publish(
        kb,
        login_as,
        collection="rule",
        layer="domain",
        domain="lighting-maintenance",
        title="注册资本门槛",
        content=rule_text,
    )

    rules = (await kb.get("/api/knowledge/rules", params={"domain": "lighting-maintenance"})).json()
    assert rules["total"] == 1
    rule = rules["items"][0]
    assert rule["id"] == item["id"]
    assert rule["rule_id"] == "TEST-A3-01"
    assert rule["enabled"] is True
    assert rule["strength"] == "weak"
    assert rule["status"] == "published"

    disabled = await kb.put(f"/api/knowledge/rules/{item['id']}", json={"enabled": False, "strength": "strong"})
    assert disabled.status_code == 200, disabled.text
    assert disabled.json()["enabled"] is False
    assert disabled.json()["strength"] == "strong"

    # 强度取值要合法
    bad = await kb.put(f"/api/knowledge/rules/{item['id']}", json={"strength": "medium"})
    assert bad.status_code == 422


async def test_item_file_download_and_path_traversal(kb):
    created = await kb.post(
        "/api/knowledge/items",
        data={
            "collection": "regulation",
            "layer": "shared",
            "title": "招标投标法实施条例",
            "source": "国务院令第613号",
        },
        files={"file": ("条例.pdf", PDF_BYTES, "application/pdf")},
    )
    assert created.status_code == 201, created.text
    item = created.json()
    detail = (await kb.get(f"/api/knowledge/items/{item['id']}")).json()
    assert detail["current_version"]["file_id"]  # 相对数据目录的路径

    downloaded = await kb.get(f"/api/knowledge/items/{item['id']}/file")
    assert downloaded.status_code == 200
    assert downloaded.headers["content-type"].startswith("application/pdf")
    assert downloaded.content == PDF_BYTES
    assert "inline" in downloaded.headers["content-disposition"]

    # 前端先探原件在不在
    probe = await kb.head(f"/api/knowledge/items/{item['id']}/file")
    assert probe.status_code == 200

    # 草稿换一份原件：生成新版本，原件也换成新的
    replacement = PDF_BYTES + b"% replacement\n"
    updated = await kb.put(
        f"/api/knowledge/items/{item['id']}",
        data={"content": "第一条 以新上传的原件为准。"},
        files={"file": ("条例-修订.pdf", replacement, "application/pdf")},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["version_no"] == 2
    again = await kb.get(f"/api/knowledge/items/{item['id']}/file")
    assert again.status_code == 200 and again.content == replacement

    # 只换原件、不改正文：正文沿用上一版，仍生成新版本
    third = PDF_BYTES + b"% third\n"
    replaced = await kb.put(
        f"/api/knowledge/items/{item['id']}",
        files={"file": ("条例-再版.pdf", third, "application/pdf")},
    )
    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["version_no"] == 3
    detail = (await kb.get(f"/api/knowledge/items/{item['id']}")).json()
    assert detail["current_version"]["content"] == "第一条 以新上传的原件为准。"
    assert (await kb.get(f"/api/knowledge/items/{item['id']}/file")).content == third

    # 没有原件的条目：404 而不是空文件
    plain = await _create(kb, collection="standard", layer="shared", title="没有原件")
    assert (await kb.get(f"/api/knowledge/items/{plain['id']}/file")).status_code == 404

    data_dir = Path(os.environ["INSPECTOR_DATA_DIR"]).resolve()
    outside = data_dir.parent / "sbi-knowledge-outside.txt"
    outside.write_text("top secret", encoding="utf-8")
    try:
        # 当前版本是第 3 版（只换了原件的那一版）；把它的 file_id 改成越界路径
        version_id = (await kb.get(f"/api/knowledge/items/{item['id']}")).json()["current_version"]["id"]
        async with db.session_factory()() as session:
            # 1) 相对路径往上跳：../outside.txt
            await session.execute(
                update(KnowledgeVersion)
                .where(KnowledgeVersion.id == version_id)
                .values(file_id=f"../{outside.name}")
            )
            await session.commit()
        escaped = await kb.get(f"/api/knowledge/items/{item['id']}/file")
        assert escaped.status_code == 404
        assert escaped.json()["code"] == "SYS_NOT_FOUND"

        async with db.session_factory()() as session:
            # 2) 绝对路径：指向数据目录之外
            await session.execute(
                update(KnowledgeVersion).where(KnowledgeVersion.id == version_id).values(file_id=str(outside))
            )
            await session.commit()
        assert (await kb.get(f"/api/knowledge/items/{item['id']}/file")).status_code == 404

        async with db.session_factory()() as session:
            # 3) 多级向上跳
            await session.execute(
                update(KnowledgeVersion)
                .where(KnowledgeVersion.id == version_id)
                .values(file_id="knowledge/uploads/../../../../etc/passwd")
            )
            await session.commit()
        assert (await kb.get(f"/api/knowledge/items/{item['id']}/file")).status_code == 404
    finally:
        outside.unlink(missing_ok=True)


async def test_project_knowledge_grouped_by_kind(kb, login_as):
    await _login_admin(login_as)
    created = await kb.post("/api/projects", json={"name": "知识接口测试项目"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]

    from app.knowledge import project as project_service

    async with db.session_factory()() as session:
        await project_service.add_entry(
            session,
            project_id,
            kind="requirements",
            title="须提供近三年业绩",
            content="要求：须提供近三年同类项目业绩。",
            source="招标文件",
        )
        await project_service.add_entry(
            session,
            project_id,
            kind="suppliers",
            title="某某照明有限公司",
            content="投标人：某某照明有限公司\n统一社会信用代码：91310000XXXXXXXXXX",
            source="投标人档案",
        )

    response = await kb.get(f"/api/projects/{project_id}/knowledge")
    assert response.status_code == 200, response.text
    body = response.json()
    assert isinstance(body["items"], list) and len(body["items"]) == 2
    assert len(body["requirements"]) == 1
    assert len(body["suppliers"]) == 1
    assert body["precedents"] == [] and body["clarifications"] == []
    # 前端类型是 Record<string, unknown[]>：每个值都是数组
    assert all(isinstance(value, list) for value in body.values())

    # 项目不存在：统一 404
    missing = await kb.get("/api/projects/no-such-project/knowledge")
    assert missing.status_code == 404
