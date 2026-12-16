"""复核可追溯与报告章节：采纳/驳回/改判、复核历史、封面与附录、关联四列表格、逐次调用留痕。"""

from __future__ import annotations

import io
import json
from datetime import UTC, datetime
from pathlib import Path

from docx import Document as Docx
from openpyxl import load_workbook

from app.core import db
from app.inspection import judge as judge_module
from app.inspection import pre, report, report_pdf
from app.inspection.common import Loaded
from app.inspection.judge import Judgement
from app.models import Finding, Project, Run

NO_RELATIONS = "已查范围内未发现关联关系"
RELATION_HEADERS = ["主体", "关系", "对象", "证据", "关系类型"]
REVIEW_HEADERS = ["时间", "线索", "动作", "原等级", "新等级", "复核人", "理由"]
EVIDENCE_HEADERS = ["文件", "页码", "摘录"]
COVER_HEADERS = ["项目名称", "分析阶段", "编制人", "复核人", "报告日期"]


async def _seed(stage: str = "pre", count: int = 1) -> dict:
    """直接落一条运行和若干线索：复核与导出只看库里已有的数据，不必真的跑一遍审查。"""
    async with db.session_factory()() as session:
        project = Project(name="2026 年路灯养护项目", jurisdiction="gov", stage="reviewed", created_by="张工")
        session.add(project)
        await session.flush()
        run = Run(
            project_id=project.id,
            stage=stage,
            status="succeeded",
            mode="rule",
            summary={
                "rating": "重点核查" if stage == "mid" else "重点关注",
                "rating_reason": "已查范围内命中线索。",
                "units": 12,
                "candidates": 2,
                "notes": ["未接入外部企业数据：股东、高管、关联关系未核。"],
            },
            finished_at=datetime.now(UTC),
        )
        session.add(run)
        await session.flush()
        rows: list[Finding] = []
        for index in range(count):
            evidence = (
                [
                    {
                        "document_id": "d1",
                        "file_name": "甲公司技术标.docx",
                        "bidder_id": "b1",
                        "bidder_name": "甲公司",
                        "page_no": 3,
                        "bbox": None,
                        "quote": "投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构。",
                    },
                    {
                        "document_id": "d2",
                        "file_name": "乙公司技术标.docx",
                        "bidder_id": "b2",
                        "bidder_name": "乙公司",
                        "page_no": 5,
                        "bbox": None,
                        "quote": "或浦东新区设有分支机构。",
                    },
                ]
                if index == 0
                else [
                    {
                        "document_id": "d3",
                        "file_name": "招标文件.docx",
                        "bidder_id": None,
                        "bidder_name": None,
                        "page_no": 7,
                        "bbox": None,
                        "quote": "投标人注册资本不少于 5000 万元人民币。",
                    }
                ]
            )
            finding = Finding(
                run_id=run.id,
                project_id=project.id,
                stage=stage,
                rule_id=f"A1-0{index + 1}" if stage == "pre" else f"B1-0{index + 1}",
                category="A1" if stage == "pre" else "B1",
                category_name="设置市场壁垒" if stage == "pre" else "同人编制",
                title="要求投标前已在本地注册或设立分支机构" if index == 0 else "注册资本门槛过高",
                grade="重点关注" if stage == "pre" else "重点核查",
                confidence=0.6,
                reason="条款命中规则信号。",
                other_explanations="未经模型研判。",
                suggestion="请人工确认该条款的必要性。",
                basis="政采条例20(7)、16号令6(2)",
                evidence=evidence,
            )
            session.add(finding)
            rows.append(finding)
        await session.commit()
        return {"project_id": project.id, "run_id": run.id, "finding_ids": [row.id for row in rows]}


def _docx_text(data: bytes) -> str:
    doc = Docx(io.BytesIO(data))
    parts = [paragraph.text for paragraph in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            parts.extend(cell.text for cell in row.cells)
    return "\n".join(parts)


def _docx_tables(data: bytes) -> list[list[list[str]]]:
    doc = Docx(io.BytesIO(data))
    return [[[cell.text for cell in row.cells] for row in table.rows] for table in doc.tables]


def _xlsx(data: bytes) -> dict[str, list[list[str]]]:
    book = load_workbook(io.BytesIO(data))
    return {
        name: [["" if value is None else str(value) for value in row] for row in book[name].iter_rows(values_only=True)]
        for name in book.sheetnames
    }


async def test_accept_reject_and_regrade_each_leave_a_trace(client):
    finding_id = (await _seed(stage="pre"))["finding_ids"][0]

    accepted = await client.post(
        f"/api/findings/{finding_id}/review",
        json={"action": "accept", "note": "证据充分"},
    )
    assert accepted.status_code == 200
    body = accepted.json()
    assert body["review_status"] == "accepted"
    # 复核人必须是真实登录用户，不能再由请求体指定（否则审计链可伪造）
    assert body["reviewer"] == "测试管理员"
    assert [(h["action"], h["old_grade"], h["new_grade"]) for h in body["review_history"]] == [
        ("accept", "重点关注", None)
    ]

    rejected = await client.post(
        f"/api/findings/{finding_id}/review",
        json={"action": "reject", "note": "属于履约必需"},
    )
    assert rejected.status_code == 200
    assert rejected.json()["review_status"] == "rejected"

    regraded = await client.post(
        f"/api/findings/{finding_id}/review",
        json={"action": "regrade", "new_grade": "疑似风险", "note": "必要性不清楚，降一级"},
    )
    assert regraded.status_code == 200
    body = regraded.json()
    assert body["grade"] == "疑似风险"  # 改判真的改了等级
    assert body["review_status"] == "accepted"  # 改判后线索仍然成立
    assert body["review_note"] == "必要性不清楚，降一级"
    assert [(h["action"], h["old_grade"], h["new_grade"]) for h in body["review_history"]] == [
        ("regrade", "重点关注", "疑似风险"),
        ("reject", "重点关注", None),
        ("accept", "重点关注", None),
    ]


async def test_reject_and_regrade_without_reason_are_refused(client):
    seed = await _seed(stage="pre")
    finding_id = seed["finding_ids"][0]

    for payload in (
        {"action": "reject"},
        {"action": "reject", "note": "   "},
        {"action": "regrade", "new_grade": "疑似风险"},
        {"action": "regrade", "new_grade": "疑似风险", "note": "  "},
    ):
        response = await client.post(f"/api/findings/{finding_id}/review", json=payload)
        assert response.status_code == 422, payload
        assert response.json()["code"] == "SYS_INVALID_INPUT"

    # 被拒的复核不留任何痕迹
    run = (await client.get(f"/api/runs/{seed['run_id']}")).json()
    finding = next(item for item in run["findings"] if item["id"] == finding_id)
    assert finding["review_history"] == []
    assert finding["review_status"] == "pending"
    assert finding["review_note"] == ""


async def test_regrade_only_accepts_the_grades_of_its_own_stage(client):
    pre_id = (await _seed(stage="pre"))["finding_ids"][0]
    mid_id = (await _seed(stage="mid"))["finding_ids"][0]

    # 标前只能落在 重点关注 / 疑似风险
    for grade in ("重点核查", "疑似异常", "一般关注"):
        response = await client.post(
            f"/api/findings/{pre_id}/review",
            json={"action": "regrade", "new_grade": grade, "note": "跨阶段等级"},
        )
        assert response.status_code == 422, grade
    # 不给新等级也不行
    response = await client.post(f"/api/findings/{pre_id}/review", json={"action": "regrade", "note": "降一级"})
    assert response.status_code == 422

    for grade in ("重点核查", "疑似异常", "一般关注"):
        response = await client.post(
            f"/api/findings/{mid_id}/review",
            json={"action": "regrade", "new_grade": grade, "note": "按标中等级改判"},
        )
        assert response.status_code == 200, grade
        assert response.json()["grade"] == grade
    for grade in ("重点关注", "疑似风险"):
        response = await client.post(
            f"/api/findings/{mid_id}/review",
            json={"action": "regrade", "new_grade": grade, "note": "跨阶段等级"},
        )
        assert response.status_code == 422, grade


async def test_history_is_newest_first_and_second_review_keeps_the_first(client):
    seed = await _seed(stage="pre")
    finding_id = seed["finding_ids"][0]

    for payload in (
        {"action": "accept", "note": "第一次复核：证据充分"},
        {"action": "regrade", "new_grade": "疑似风险", "note": "第二次复核：必要性不清楚"},
        {"action": "reject", "note": "第三次复核：属于履约必需"},
    ):
        assert (await client.post(f"/api/findings/{finding_id}/review", json=payload)).status_code == 200

    run = (await client.get(f"/api/runs/{seed['run_id']}")).json()
    finding = next(item for item in run["findings"] if item["id"] == finding_id)
    history = finding["review_history"]

    # 时间倒序：最近一次在最前
    assert [item["action"] for item in history] == ["reject", "regrade", "accept"]
    # 三次复核都是同一个登录用户做的，顺序按时间倒序
    assert [item["reviewer"] for item in history] == ["测试管理员", "测试管理员", "测试管理员"]
    assert [item["note"] for item in history] == [
        "第三次复核：属于履约必需",
        "第二次复核：必要性不清楚",
        "第一次复核：证据充分",
    ]
    assert [item["old_grade"] for item in history] == ["疑似风险", "重点关注", "重点关注"]
    stamps = [item["created_at"] for item in history]
    assert stamps == sorted(stamps, reverse=True)

    # 快照是最近一次；第一次复核没有被第二次抹掉
    assert finding["review_status"] == "rejected"
    assert finding["review_note"] == "第三次复核：属于履约必需"
    assert finding["reviewer"] == "测试管理员"
    assert any(item["note"] == "第一次复核：证据充分" for item in history)


async def test_reports_carry_cover_review_records_appendix_and_relation_table(client):
    seed = await _seed(stage="mid", count=2)
    first, second = seed["finding_ids"]
    await client.post(
        f"/api/findings/{first}/review", json={"action": "accept", "note": "证据确凿"}
    )
    await client.post(
        f"/api/findings/{second}/review",
        json={"action": "regrade", "new_grade": "一般关注", "note": "只有单一维度一致"},
    )

    # Word
    docx = (await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "docx"})).content
    text = _docx_text(docx)
    header_rows = [table[0] for table in _docx_tables(docx)]
    for headers in (COVER_HEADERS, RELATION_HEADERS, REVIEW_HEADERS, EVIDENCE_HEADERS):
        assert headers in header_rows, f"Word 里缺一张表：{headers}"
    for needle in (
        "封面",
        "2026 年路灯养护项目",
        "编制人",
        "张工",
        "复核人",
        "测试管理员",
        "报告日期",
        "关联关系",
        "复核记录",
        "附录",
        "证据索引",
        "规则版本",
        "法规版本",
        "证据确凿",
        "只有单一维度一致",
        "甲公司",
        "乙公司",
    ):
        assert needle in text, needle

    # Excel
    book = _xlsx((await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "xlsx"})).content)
    for name in ("封面", "线索清单", "分析摘要", "关联关系", "复核记录", "分析过程", "附录"):
        assert name in book, name
    assert book["封面"][0] == COVER_HEADERS
    cover = dict(zip(book["封面"][0], book["封面"][1], strict=True))
    assert cover["项目名称"] == "2026 年路灯养护项目"
    assert cover["编制人"] == "张工"
    assert "测试管理员" in cover["复核人"]
    assert book["关联关系"][0] == RELATION_HEADERS
    assert ["甲公司", "要求投标前已在本地注册或设立分支机构", "乙公司"] == book["关联关系"][1][:3]
    assert book["复核记录"][0] == REVIEW_HEADERS
    assert any("证据确凿" in " ".join(row) for row in book["复核记录"][1:])
    assert any("只有单一维度一致" in " ".join(row) for row in book["复核记录"][1:])
    assert book["附录"][0] == EVIDENCE_HEADERS
    flat = "\n".join(" ".join(row) for row in book["附录"])
    assert "规则版本" in flat and "法规版本" in flat

    # JSON
    payload = json.loads((await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "json"})).content)
    assert payload["封面"]["项目名称"] == "2026 年路灯养护项目"
    assert payload["封面"]["分析阶段"] == "投标文件分析"
    assert payload["封面"]["编制人"] == "张工"
    assert set(payload["封面"]["复核人"].split("、")) == {"测试管理员"}
    assert payload["封面"]["报告日期"] == datetime.now().strftime("%Y-%m-%d")
    assert payload["关联关系"]["列"] == RELATION_HEADERS
    assert payload["关联关系"]["行"][0]["主体"] == "甲公司"
    assert payload["关联关系"]["行"][0]["对象"] == "乙公司"
    assert "第 3 页" in payload["关联关系"]["行"][0]["证据"]
    assert [row["动作"] for row in payload["复核记录"]] == ["改判", "采纳"]
    assert [row["理由"] for row in payload["复核记录"]] == ["只有单一维度一致", "证据确凿"]
    assert payload["附录"]["证据索引"][0]["文件"] == "甲公司技术标.docx"
    assert payload["附录"]["证据索引"][0]["页码"] == "第 3 页"
    assert payload["附录"]["规则版本"]
    assert "政采条例20(7)" in payload["附录"]["法规版本"]
    assert [row["动作"] for row in payload["线索"][0]["复核历史"]] == ["采纳"]


async def test_report_references_survive_sorting_in_json_word_excel_and_pdf(client, monkeypatch):
    """研判顺序是第二条的 [1]、第一条的 [2]；按等级重排后仍必须指向原 Finding。"""
    seed = await _seed(stage="mid", count=2)
    first, second = seed["finding_ids"]
    response = await client.post(
        f"/api/findings/{second}/review",
        json={"action": "regrade", "new_grade": "一般关注", "note": "让第二条排到清单后面"},
    )
    assert response.status_code == 200
    async with db.session_factory()() as session:
        run = await session.get(Run, seed["run_id"])
        run.summary = {
            **(run.summary or {}),
            "judgement": {
                "available": True,
                "reason": "",
                "headline": "两条线索需合并核查。",
                "clues": [
                    {"n": 1, "finding_id": second, "rule_id": "B1-02", "title": "注册资本门槛过高"},
                    {"n": 2, "finding_id": first, "rule_id": "B1-01", "title": "要求投标前已在本地注册或设立分支机构"},
                ],
                "points": [{"text": "这里引用的是注册资本门槛 [1]", "clues": [1], "finding_ids": [second]}],
                "groups": [],
                "next_steps": [],
                "search_suggestions": [],
            },
        }
        await session.commit()

    payload = (await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "json"})).json()
    assert {row["finding_id"] for row in payload["线索"]} == {first, second}

    docx = (await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "docx"})).content
    text = _docx_text(docx)
    assert "1. [一般关注] 注册资本门槛过高" in text
    assert "2. [重点核查] 要求投标前已在本地注册或设立分支机构" in text
    assert "这里引用的是注册资本门槛" in text
    assert "依据：线索 1" in text

    book = _xlsx((await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "xlsx"})).content)
    number_by_title = {row[4]: row[0] for row in book["线索清单"][1:]}
    assert number_by_title["注册资本门槛过高"] == "1"
    assert number_by_title["要求投标前已在本地注册或设立分支机构"] == "2"
    assert any("这里引用的是注册资本门槛" in " ".join(row) for row in book["分析摘要"])

    captured: list[str] = []
    original = report_pdf._p

    def capture(text, style):
        captured.append(str(text))
        return original(text, style)

    monkeypatch.setattr(report_pdf, "_p", capture)
    pdf_response = await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "pdf"})
    assert pdf_response.headers["content-type"].startswith("application/pdf")
    assert pdf_response.content.startswith(b"%PDF")
    assert any(item.startswith("1. B1-02") and "注册资本门槛过高" in item for item in captured)
    assert "依据：线索 1" in captured


def test_relations_distinguish_registry_from_document_or_behavior_evidence():
    common = {
        "run_id": "run",
        "project_id": "project",
        "stage": "mid",
        "category_name": "关联",
        "grade": "疑似异常",
        "reason": "测试",
        "evidence": [
            {"file_name": "甲.docx", "bidder_name": "甲公司", "page_no": 1, "quote": "相同"},
            {"file_name": "乙.docx", "bidder_name": "乙公司", "page_no": 2, "quote": "相同"},
        ],
    }
    rows = report._relations(
        [
            Finding(id="registry", rule_id="B6-01", category="B6", title="同一股东", **common),
            Finding(id="document", rule_id="B1-01", category="B1", title="同一作者", **common),
        ]
    )
    assert {row["关系类型"] for row in rows} == {"企业登记关联", "文件/行为证据"}


async def test_report_without_findings_says_no_relations(client):
    seed = await _seed(stage="pre", count=0)

    docx = (await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "docx"})).content
    assert NO_RELATIONS in _docx_text(docx)
    assert RELATION_HEADERS not in [table[0] for table in _docx_tables(docx)]

    book = _xlsx((await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "xlsx"})).content)
    assert book["关联关系"][0] == RELATION_HEADERS
    assert book["关联关系"][1][0] == NO_RELATIONS

    payload = json.loads((await client.get(f"/api/runs/{seed['run_id']}/report", params={"format": "json"})).content)
    assert payload["关联关系"]["行"] == []
    assert payload["关联关系"]["说明"] == NO_RELATIONS
    assert payload["复核记录"] == []
    assert payload["封面"]["复核人"] == "尚未复核"


class _Recorder:
    """测试用的过程记录器：记步骤并留下 detail。"""
    async def check(self):
        pass

    async def abort(self, note):
        pass

    def __init__(self) -> None:
        self.steps: list[dict] = []

    async def start(self, key: str, name: str) -> int:
        self.steps.append({"key": key, "name": name, "status": "running", "detail": {}})
        return len(self.steps)

    async def finish(self, step_id: int, detail=None, status: str = "done") -> None:
        self.steps[step_id - 1].update({"status": status, "detail": detail or {}})


async def test_model_calls_are_traced_one_by_one(tmp_path: Path, monkeypatch):
    path = tmp_path / "tender.docx"
    doc = Docx()
    # 一句话超过 30 字：留痕只记前 30 字，不记条款全文
    doc.add_paragraph("投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构，否则视为不符合资格条件。")
    doc.add_paragraph("投标人注册资本不少于 5000 万元人民币。")
    doc.save(str(path))

    calls: list[str] = []

    async def fake_judge(rule, text, provider, model):
        calls.append(rule.id)
        if rule.id == "A3-01":
            return Judgement(ok=False, latency_ms=7, error="HTTP 500")
        return Judgement(
            ok=True,
            grade="疑似风险",
            reason="可能限制竞争",
            quote=text[:20],
            quote_verified=True,
            latency_ms=12,
        )

    monkeypatch.setattr(judge_module, "judge", fake_judge)

    loaded = Loaded(document_id="d1", file_name="tender.docx", title="招标文件", role="tender", path=path)
    recorder = _Recorder()
    provider = {
        "name": "fake",
        "base_url": "http://127.0.0.1:9/v1",
        "api_key": "sk-should-not-leak",
        "models": [{"id": "m", "remote_name": "m"}],
    }
    await pre.inspect_pre([loaded], recorder, provider)

    detail = next(step["detail"] for step in recorder.steps if step["key"] == "judge")
    assert detail["已研判"] == 2
    assert detail["调用明细条数"] == 2
    assert len(detail["调用明细"]) <= 20
    assert sorted(calls) == ["A1-01", "A3-01"]

    ok_call = next(item for item in detail["调用明细"] if not item["失败"])
    assert ok_call["模型等级"] == "疑似风险"
    assert ok_call["耗时毫秒"] == 12
    assert ok_call["摘录逐字校验"] == "通过"
    assert ok_call["失败原因"] == ""
    assert len(ok_call["条款"]) <= 30

    failed = next(item for item in detail["调用明细"] if item["失败"])
    assert failed["失败"] is True
    assert failed["失败原因"] == "HTTP 500"
    assert failed["摘录逐字校验"] == "未通过"

    # 不留原文全文、密钥与完整报文
    serialized = json.dumps(detail, ensure_ascii=False)
    assert "sk-should-not-leak" not in serialized
    assert "http://127.0.0.1:9/v1" not in serialized
    assert "否则视为不符合资格条件" not in serialized  # 30 字之后的原文不落库
    assert "投标人须在上海市浦东新区注册成立，或在浦东新区设有分支机构，否则视为不符合资格条件。" not in serialized
