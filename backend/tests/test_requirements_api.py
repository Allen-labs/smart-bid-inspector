"""招标要求清单：抽取、人工修订、冲突检查与处理；权限与数据范围。

抽取走真实路径：上传一份含要求条文的招标资料（Word），再调抽取接口。
冲突五条规则是纯函数（app/inspection/conflicts.py::detect），逐条给正例与反例，不查库。
"""

from __future__ import annotations

import io

from docx import Document as Docx

from app.inspection import conflicts as conflicts_module
from app.inspection import matrix as matrix_module
from app.models import Requirement
from app.pipeline import requirements as req

# 招标文件里常见的要求写法：标记符号、义务词、后果词全部来自领域包词典
TENDER_PARAGRAPHS = [
    "★投标人必须具有有效的营业执照，否则作否决投标处理。",
    "★投标文件应当按照招标文件规定的格式装订并签署，一式叁份。",
    "评审评分标准：照明方案照度不低于 300 lx 的得 40 分。",
    "评审分值：服务承诺完善的得 10 分；没有服务承诺的不得分。",
]

DOCX_MIME = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def _docx(paragraphs: list[str]) -> bytes:
    doc = Docx()
    for text in paragraphs:
        doc.add_paragraph(text)
    buffer = io.BytesIO()
    doc.save(buffer)
    return buffer.getvalue()


async def _project_with_tender(client, paragraphs: list[str] | None = None) -> str:
    """建一个项目并上传一份招标资料，返回项目编号。"""
    created = await client.post("/api/projects", json={"name": "2026 年道路照明养护项目", "jurisdiction": "gov"})
    assert created.status_code == 201, created.text
    project_id = created.json()["id"]
    uploaded = await client.post(
        f"/api/projects/{project_id}/documents",
        files={"file": ("招标文件.docx", _docx(paragraphs or TENDER_PARAGRAPHS), DOCX_MIME)},
        data={"role": "tender", "title": "招标文件"},
    )
    assert uploaded.status_code == 201, uploaded.text
    return project_id


# ---------- 冲突规则（纯函数，正例 + 反例） ----------


def _row(
    row_id: str, text: str, kind: str, marker: str | None = None, consequence: str | None = None
) -> Requirement:
    return Requirement(
        id=row_id, project_id="p1", document_id="d1", kind=kind, marker=marker, text=text, consequence=consequence
    )


def _kinds(found: list[dict]) -> list[str]:
    return [item["kind"] for item in found]


def test_conflict_kind_labels_are_exact():
    assert conflicts_module.KIND_LABELS == {
        "score_sum": "分值合计不等于 100",
        "value_inconsistent": "同一要求的数值前后不一致",
        "no_consequence": "实质性要求未写明后果",
        "qualification_overlap": "资格条件与评分项重叠",
        "unmeasurable": "评分标准不可量化",
    }


def test_score_sum_flags_when_total_is_not_100():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "评审评分标准：技术方案先进的得 40 分。", "评分标准"),
        _row("r2", "评审评分标准：商务部分的得 30 分。", "评分标准"),
    ]
    found = conflicts_module.detect(rows, lex)
    assert _kinds(found) == ["score_sum"]
    assert found[0]["requirement_ids"] == ["r1", "r2"]
    assert "70" in found[0]["detail"]


def test_score_sum_passes_when_total_is_100():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "评审评分标准：技术方案的得 40 分。", "评分标准"),
        _row("r2", "评审评分标准：商务的得 30 分。", "评分标准"),
        _row("r3", "评审评分标准：报价的得 30 分。", "评分标准"),
    ]
    assert conflicts_module.detect(rows, lex) == []


def test_score_sum_needs_scoring_rows():
    """没有评分类要求就不报：数据不够时如实不报。"""
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [_row("r1", "投标人须具有有效的营业执照。", "资格条件")]
    assert conflicts_module.detect(rows, lex) == []


def test_value_inconsistent_flags_differing_numbers():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "质保期为 3 年，须提供原厂质保承诺。", "商务要求"),
        _row("r2", "质保期为 5 年，须提供原厂质保承诺。", "商务要求"),
    ]
    found = conflicts_module.detect(rows, lex)
    assert _kinds(found) == ["value_inconsistent"]
    assert set(found[0]["requirement_ids"]) == {"r1", "r2"}


def test_value_inconsistent_passes_when_numbers_agree():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "质保期为 3 年，须提供原厂质保承诺。", "商务要求"),
        _row("r2", "质保期为 3 年，须提供原厂质保承诺。", "商务要求"),
    ]
    assert conflicts_module.detect(rows, lex) == []


def test_no_consequence_flags_substantive_marker_without_consequence():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [_row("r1", "★投标文件应当按照招标文件规定的格式装订并签署。", "投标文件格式", marker="★")]
    found = conflicts_module.detect(rows, lex)
    assert _kinds(found) == ["no_consequence"]
    assert found[0]["requirement_ids"] == ["r1"]


def test_no_consequence_passes_with_consequence_or_plain_marker():
    """写明了后果的不报；一般标记（●）不算实质性要求，也不报。"""
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "★投标文件应当按照招标文件规定的格式装订并签署，否则否决投标。", "投标文件格式", marker="★", consequence="否决投标"),
        _row("r2", "●投标文件应当按照招标文件规定的格式装订并签署。", "投标文件格式", marker="●"),
    ]
    assert conflicts_module.detect(rows, lex) == []


def test_qualification_overlap_flags_qualification_words_in_scoring():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [_row("r1", "评审评分标准：投标人具有一级资质的得 5 分。", "评分标准")]
    found = conflicts_module.detect(rows, lex)
    assert "qualification_overlap" in _kinds(found)
    overlap = next(item for item in found if item["kind"] == "qualification_overlap")
    assert overlap["requirement_ids"] == ["r1"]


def test_qualification_overlap_passes_for_plain_scoring_item():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [_row("r1", "评审评分标准：照明方案照度达标的得 5 分。", "评分标准")]
    assert "qualification_overlap" not in _kinds(conflicts_module.detect(rows, lex))


def test_unmeasurable_flags_qualitative_scoring_without_numbers():
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [_row("r1", "评审评分标准：技术方案先进合理的得高分。", "评分标准")]
    found = conflicts_module.detect(rows, lex)
    assert _kinds(found) == ["unmeasurable"]


def test_unmeasurable_passes_with_numbers_or_concrete_wording():
    """有数值可核对的不报；没有形容词的也不报。"""
    lex = req.Lexicon.load(matrix_module.LEXICON)
    rows = [
        _row("r1", "评审评分标准：技术方案先进的得 10 分。", "评分标准"),
        _row("r2", "评审评分标准：照度达到设计值的得 5 分。", "评分标准"),
    ]
    assert "unmeasurable" not in _kinds(conflicts_module.detect(rows, lex))


# ---------- 接口行为 ----------


async def test_extract_list_and_conflicts(client):
    project_id = await _project_with_tender(client)

    extracted = await client.post(f"/api/projects/{project_id}/requirements/extract")
    assert extracted.status_code == 200, extracted.text
    body = extracted.json()
    assert body["count"] == len(TENDER_PARAGRAPHS)
    # 分值合计 40 + 10 ≠ 100；★ 标记的装订要求没写后果
    assert body["conflicts"] == 2

    listed = await client.get(f"/api/projects/{project_id}/requirements")
    assert listed.status_code == 200
    page = listed.json()
    assert page["total"] == body["count"]
    assert page["page"] == 1 and page["page_size"] == 100
    items = page["items"]
    assert items and all(
        set(item)
        >= {"id", "kind", "marker", "text", "consequence", "page_no", "bbox", "document_id", "priority", "source", "conflicts"}
        for item in items
    )
    assert all(item["source"] == "extracted" and item["document_id"] for item in items)
    kinds = {item["kind"] for item in items}
    assert {"评分标准", "资格条件", "投标文件格式"} <= kinds

    # 每条要求带上自己涉及的 open 冲突
    labels = {conflict["kind_label"] for item in items for conflict in item["conflicts"]}
    assert labels == {"分值合计不等于 100", "实质性要求未写明后果"}

    conflicts = (await client.get(f"/api/projects/{project_id}/requirement-conflicts")).json()
    assert {row["kind"] for row in conflicts} == {"score_sum", "no_consequence"}
    assert all(row["status"] == "open" for row in conflicts)
    resolved = (
        await client.get(f"/api/projects/{project_id}/requirement-conflicts", params={"status": "resolved"})
    ).json()
    assert resolved == []

    # 筛选：类别、标记、关键词
    scoring = (
        await client.get(f"/api/projects/{project_id}/requirements", params={"kind": "评分标准"})
    ).json()
    assert scoring["total"] == 2 and all(item["kind"] == "评分标准" for item in scoring["items"])
    starred = (
        await client.get(f"/api/projects/{project_id}/requirements", params={"marker": "★"})
    ).json()
    assert starred["total"] == 2 and all(item["marker"] == "★" for item in starred["items"])
    hit = (
        await client.get(f"/api/projects/{project_id}/requirements", params={"q": "营业执照"})
    ).json()
    assert hit["total"] == 1 and "营业执照" in hit["items"][0]["text"]

    # 再抽一次：没有人工改动时原样替换，条数不变
    again = (await client.post(f"/api/projects/{project_id}/requirements/extract")).json()
    assert again["count"] == body["count"] and again["kept"] == 0


async def test_patch_marks_edited_and_survives_reextract(client):
    project_id = await _project_with_tender(client)
    await client.post(f"/api/projects/{project_id}/requirements/extract")
    listed = (await client.get(f"/api/projects/{project_id}/requirements")).json()
    target = next(item for item in listed["items"] if item["conflicts"])
    assert target["source"] == "extracted"

    updated = await client.patch(
        f"/api/requirements/{target['id']}", json={"consequence": "否决投标"}
    )
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["id"] == target["id"]
    assert body["consequence"] == "否决投标"
    assert body["source"] == "extracted"  # 来源不变，改没改看 edited 标记
    # 这行自己的冲突（实质性要求未写明后果）补上后果后消失
    assert body["conflicts"] == []

    again = (await client.post(f"/api/projects/{project_id}/requirements/extract")).json()
    assert again["kept"] == 1  # 改过的行保留

    relisted = (await client.get(f"/api/projects/{project_id}/requirements")).json()
    assert relisted["total"] == listed["total"]
    survivor = next(item for item in relisted["items"] if item["id"] == target["id"])
    assert survivor["consequence"] == "否决投标"

    # 其余行被抽取行替换；冲突清单里只剩分值合计，不会再报未写明后果
    conflicts = (await client.get(f"/api/projects/{project_id}/requirement-conflicts")).json()
    assert {row["kind"] for row in conflicts} == {"score_sum"}

    # 空修改与不存在的编号
    assert (await client.patch(f"/api/requirements/{target['id']}", json={})).status_code == 422
    missing = await client.patch("/api/requirements/no-such-id", json={"text": "改一改"})
    assert missing.status_code == 404


async def test_resolve_conflict(client):
    project_id = await _project_with_tender(client)
    await client.post(f"/api/projects/{project_id}/requirements/extract")
    conflicts = (
        await client.get(f"/api/projects/{project_id}/requirement-conflicts", params={"status": "open"})
    ).json()
    target = next(row for row in conflicts if row["kind"] == "score_sum")
    requirement_id = target["requirement_ids"][0]

    resolved = await client.post(
        f"/api/requirements/{requirement_id}/resolve",
        json={"conflict_id": target["id"], "note": "分值以评标办法最终版为准"},
    )
    assert resolved.status_code == 200, resolved.text
    body = resolved.json()
    assert body["id"] == target["id"] and body["status"] == "resolved"

    # 处理说明与处理人落在库里：谁处理的取当前登录用户，不是请求体指定的
    from app.core import db as db_module
    from app.models import RequirementConflict as ConflictModel

    factory = db_module.session_factory()
    async with factory() as session:
        stored = await session.get(ConflictModel, target["id"])
        assert stored is not None
        assert stored.note == "分值以评标办法最终版为准"
        assert stored.resolved_by == "测试管理员"
        assert stored.resolved_at is not None

    open_now = (
        await client.get(f"/api/projects/{project_id}/requirement-conflicts", params={"status": "open"})
    ).json()
    assert target["id"] not in {row["id"] for row in open_now}
    resolved_now = (
        await client.get(f"/api/projects/{project_id}/requirement-conflicts", params={"status": "resolved"})
    ).json()
    assert {row["id"] for row in resolved_now} == {target["id"]}

    # 已处理过的不重复处理；别的项目的冲突编号对不上（404）
    repeat = await client.post(
        f"/api/requirements/{requirement_id}/resolve", json={"conflict_id": target["id"]}
    )
    assert repeat.status_code == 409

    other_project = await _project_with_tender(client)
    await client.post(f"/api/projects/{other_project}/requirements/extract")
    other_conflicts = (
        await client.get(f"/api/projects/{other_project}/requirement-conflicts", params={"status": "open"})
    ).json()
    cross = await client.post(
        f"/api/requirements/{requirement_id}/resolve", json={"conflict_id": other_conflicts[0]["id"]}
    )
    assert cross.status_code == 404


async def test_reviewer_cannot_read_other_projects_requirements(client, login_as):
    mine = await _project_with_tender(client)
    await client.post(f"/api/projects/{mine}/requirements/extract")
    item = (await client.get(f"/api/projects/{mine}/requirements")).json()["items"][0]
    conflict_row = (await client.get(f"/api/projects/{mine}/requirement-conflicts")).json()[0]

    # 建复核人账号并加入另一个项目：数据范围放行的是另一个项目，不是这个
    reviewer = await login_as("reviewer")
    await login_as("admin")
    other = (await client.post("/api/projects", json={"name": "复核人参与的项目", "jurisdiction": "gov"})).json()
    added = await client.post(
        f"/api/projects/{other['id']}/members",
        json={"user_id": reviewer["id"], "role_in_project": "reviewer"},
    )
    assert added.status_code in (200, 201, 409), added.text
    await login_as("reviewer", username="test-reviewer")

    assert (await client.get(f"/api/projects/{mine}/requirements")).status_code == 403
    assert (await client.get(f"/api/projects/{mine}/requirement-conflicts")).status_code == 403
    assert (
        await client.patch(f"/api/requirements/{item['id']}", json={"consequence": "否决投标"})
    ).status_code == 403
    assert (
        await client.post(
            f"/api/requirements/{item['id']}/resolve", json={"conflict_id": conflict_row["id"]}
        )
    ).status_code == 403
    assert (
        await client.post(f"/api/projects/{mine}/requirements/extract")
    ).status_code == 403  # 复核人也没有发起审查的权限点

    # 自己参与的项目能看（还没有抽取，清单为空）
    ok = await client.get(f"/api/projects/{other['id']}/requirements")
    assert ok.status_code == 200 and ok.json()["total"] == 0
    ok_conflicts = await client.get(f"/api/projects/{other['id']}/requirement-conflicts")
    assert ok_conflicts.status_code == 200 and ok_conflicts.json() == []
