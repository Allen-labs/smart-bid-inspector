"""取消与重新运行、关联图谱、问题清单、响应矩阵、数据源取数与存证。"""

from __future__ import annotations

import asyncio
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from sqlalchemy import select

from app.audit.models import AuditLog
from app.core import db
from app.inspection import engine, graph, issues, matrix
from app.models import Run, RunStep

REPO = Path(__file__).resolve().parents[2]
FILES = REPO / "testdata" / "files"


def _finding(id_, rule_id, title, grade, evidence, review_status="pending"):
    return SimpleNamespace(
        id=id_,
        rule_id=rule_id,
        category_name="同人编制",
        title=title,
        grade=grade,
        evidence=evidence,
        review_status=review_status,
    )


def _ev(bidder_id, name):
    return {"bidder_id": bidder_id, "bidder_name": name, "quote": "作者 张三", "page_no": 1, "bbox": [0, 0, 1, 1]}


# ---------- 关联图谱 ----------


def test_graph_builds_nodes_and_edges_with_evidence():
    findings = [
        _finding("f1", "B1-01", "文档作者或最后保存者相同（甲、乙）", "重点核查", [_ev("a", "甲"), _ev("b", "乙")]),
        _finding("f2", "B1-04", "编辑会话标识重合度 100%（甲、乙）", "重点核查", [_ev("a", "甲"), _ev("b", "乙")]),
        _finding("f3", "B1-07", "投标文件上传 IP 相同（甲、丙）", "疑似异常", [_ev(None, "甲"), _ev(None, "丙")]),
        _finding("f4", "B3-01", "文本雷同（甲、乙）", "重点核查", [_ev("a", "甲"), _ev("b", "乙")], "rejected"),
    ]
    data = graph.build(findings, {"甲": "a", "丙": "c"})
    assert [node["id"] for node in data["nodes"]] == ["a", "b", "c"]
    assert data["nodes"][0]["findings"] == 3 and data["nodes"][0]["grade"] == "重点核查"
    # 一条边对应一种关系（同规则、同主体对）；同一对之间有几条规则就有几条边
    triples = sorted((edge["rule_id"], edge["source"], edge["target"]) for edge in data["edges"])
    assert triples == [("B1-01", "a", "b"), ("B1-04", "a", "b"), ("B1-07", "a", "c")]
    first = next(edge for edge in data["edges"] if edge["rule_id"] == "B1-01")
    assert first["count"] == 1 and first["evidence"] == ["f1"]
    assert first["label"] == "文档作者或最后保存者相同"
    # 平台数据里的线索只有投标人名称：靠名称对照表连成边；被驳回的线索不进图谱
    cross = next(edge for edge in data["edges"] if edge["rule_id"] == "B1-07")
    assert cross["evidence"] == ["f3"] and cross["grade"] == "疑似异常"


# ---------- 问题清单 ----------


def test_issues_cover_material_external_scan_and_failures():
    run = SimpleNamespace(project_id="p1")
    summary = {
        "notes": [
            "缺平台数据：上传 IP、制作机器码、加密锁号未核。",
            "未接入外部企业数据：股东、高管、关联关系未核。",
            "有 3 页扫描件已自动做文字识别（OCR），识别结果可能有误，相关线索请对照原件复核。",
        ],
        "rating_reason": "独立线索覆盖 5 类特征",
    }
    steps = [
        SimpleNamespace(
            key="parse", name="解析招标资料", status="done", detail={"失败": [{"文件": "a.pdf", "原因": "ValueError"}]}
        ),
        SimpleNamespace(
            key="judge", name="模型研判", status="done", detail={"失败": 2, "未研判": 3, "超上限只出规则结论": 7}
        ),
    ]
    built = issues.build(run, summary, steps)
    assert [item["kind"] for item in built] == ["material", "external", "scanned", "parse", "model", "model", "model"]
    assert built[0]["action"]["to"] == "/projects/p1"
    assert built[1]["action"]["to"] == "/sources?project=p1"
    assert built[2]["action"] is None
    assert any(item["title"].startswith("文件解析失败：a.pdf") for item in built)


def test_issues_report_single_bidder_as_its_own_item():
    built = issues.build(SimpleNamespace(project_id="p2"), {"notes": [], "rating_reason": "只有一家投标文件。"}, [])
    assert [item["kind"] for item in built] == ["single"]


# ---------- 响应矩阵 ----------


def _passage(text, page_no=9, document_id="d1"):
    return {
        "text": text,
        "page_no": page_no,
        "bbox": (1.0, 1.0, 2.0, 2.0),
        "document_id": document_id,
        "file_name": "bid.docx",
        "words": matrix._words(text),
        "numbers": matrix._numbers(text),
    }


def _requirement(text, values):
    return SimpleNamespace(
        kind="商务要求",
        text=text,
        clause_no="3.2",
        marker="★",
        marker_meaning="实质性要求",
        consequence=None,
        page_no=4,
        bbox=(0.0, 0.0, 100.0, 20.0),
        values=values,
    )


def test_matrix_judges_numbers_inside_the_related_passage_only():
    requirement = _requirement("质保期不低于 3 年，保修响应时间不超过 2 小时", ["不低于 3 年", "不超过 2 小时"])
    related = _passage("本项目质保期５年，接到报修后 1 小时内响应")
    unrelated = _passage("公司成立 20 年，现有员工 300 人", page_no=12, document_id="d2")
    row = matrix._row(requirement, "tender.docx", [unrelated, related])
    assert [check["verdict"] for check in row["checks"]] == ["正偏离", "正偏离"]
    assert row["verdict"] == "正偏离"
    assert row["match"]["page_no"] == 9 and row["match"]["document_id"] == "d1"

    # 只有别处的数字、主题不相关：不拿它顶替，如实写未响应
    row = matrix._row(requirement, "tender.docx", [unrelated])
    assert row["verdict"] == "未响应" and row["match"] is None
    assert all(check["verdict"] == "无法判断" for check in row["checks"])


def test_matrix_negative_deviation_and_qualitative_rows():
    weak = _requirement("灯具功率不低于 100 W", ["不低于 100 W"])
    row = matrix._row(weak, "t.docx", [_passage("灯具功率 80 W，光通量 8000 lm", page_no=2)])
    assert row["verdict"] == "负偏离" and row["checks"][0]["found"] == "80 W"

    # 没有可核对的数值：找到相关段落也只是“无法判断”，不替人下结论
    quality = _requirement("灯具光源须采用知名品牌芯片，并提供检测报告", [])
    row = matrix._row(quality, "t.docx", [_passage("灯具光源采用某某品牌芯片，检测报告见附件三")])
    assert row["verdict"] == "无法判断" and row["match"] is not None


# ---------- 接口 ----------


async def _settle(client, run_id):
    for _ in range(100):
        current = (await client.get(f"/api/runs/{run_id}")).json()
        if current["status"] in {"succeeded", "failed", "cancelled"}:
            return current
        await asyncio.sleep(0.2)
    raise AssertionError("运行没有结束")


async def _project_with_materials(client, name="运行操作"):
    project = (await client.post("/api/projects", json={"name": name})).json()
    a = (await client.post(f"/api/projects/{project['id']}/bidders", json={"name": "甲公司"})).json()
    for file_name, role, bidder in (("tender_test.docx", "tender", None), ("bid_A.docx", "bid", a["id"])):
        with (FILES / file_name).open("rb") as handle:
            response = await client.post(
                f"/api/projects/{project['id']}/documents",
                files={"file": (file_name, handle)},
                data={"role": role, **({"bidder_id": bidder} if bidder else {})},
            )
        assert response.status_code in (200, 201)
    return project, a


async def test_cancel_retry_and_graph_through_the_api(client, monkeypatch):
    monkeypatch.setattr(engine, "first_provider", lambda: None)  # 测试里不调用真实模型
    project, _ = await _project_with_materials(client)
    run_id = (await client.post(f"/api/projects/{project['id']}/runs", json={"stage": "pre"})).json()["id"]
    current = await _settle(client, run_id)
    assert current["status"] == "succeeded" and current["mode"] == "rule"
    assert isinstance(current["issues"], list)

    # 已结束的运行不能再取消；标前运行没有图谱
    assert (await client.post(f"/api/runs/{run_id}/cancel")).status_code == 409
    assert (await client.get(f"/api/runs/{run_id}/graph")).json() == {"nodes": [], "edges": []}

    # 重新运行：同一项目、同一阶段，原记录保留
    again = await client.post(f"/api/runs/{run_id}/retry")
    assert again.status_code == 201
    assert again.json()["project_id"] == project["id"] and again.json()["stage"] == "pre"
    assert (await _settle(client, again.json()["id"]))["status"] == "succeeded"
    assert len((await client.get(f"/api/projects/{project['id']}/runs")).json()) == 2


async def test_evaluation_documents_get_their_real_parse_status(client, monkeypatch):
    """评标打分表不走统一解析器：能读的标“已解析”，读不出的才标“解析失败”。

    以前评标资料一律被标成解析失败；更早的写法还引用了数据库行上不存在的 error 属性，
    会让带评标资料的整次运行崩掉。这里用两种评标资料各验证一次。
    """
    monkeypatch.setattr(engine, "first_provider", lambda: None)  # 测试里不调用真实模型
    project, _ = await _project_with_materials(client, "评标资料状态")
    # xlsx 打分表能正常读取；csv 不是 openpyxl 能打开的格式，读取会失败
    for file_name in ("evaluation_scores.xlsx", "external_company_snapshot.csv"):
        with (FILES / file_name).open("rb") as handle:
            response = await client.post(
                f"/api/projects/{project['id']}/documents",
                files={"file": (file_name, handle)},
                data={"role": "evaluation"},
            )
        assert response.status_code in (200, 201), response.text

    run_id = (await client.post(f"/api/projects/{project['id']}/runs", json={"stage": "mid"})).json()["id"]
    current = await _settle(client, run_id)
    assert current["status"] == "succeeded", current["error"]

    docs = (await client.get(f"/api/projects/{project['id']}/documents")).json()["items"]
    status = {doc["file_name"]: doc["parse_status"] for doc in docs}
    assert status["evaluation_scores.xlsx"] == "parsed"
    assert status["external_company_snapshot.csv"] == "failed"
    assert status["tender_test.docx"] == "parsed" and status["bid_A.docx"] == "parsed"


async def test_run_fails_when_every_document_fails_parsing(client):
    """所有材料都解析失败时运行必须如实记为失败，写明中文原因，并保留已记录的过程。"""
    project = (await client.post("/api/projects", json={"name": "全部解析失败"})).json()
    response = await client.post(
        f"/api/projects/{project['id']}/documents",
        files={"file": ("broken.docx", BytesIO(b"not a real docx file"), "application/octet-stream")},
        data={"role": "tender"},
    )
    assert response.status_code in (200, 201), response.text

    run_id = (await client.post(f"/api/projects/{project['id']}/runs", json={"stage": "pre"})).json()["id"]
    current = await _settle(client, run_id)
    assert current["status"] == "failed"
    assert "解析失败" in (current["error"] or "")
    assert "AttributeError" not in (current["error"] or "")
    # 解析这一步的记录还在：失败也要能看到失败在哪一步
    assert any(step["key"] == "parse" and step["status"] == "failed" for step in current["steps"])


async def test_cancel_closes_a_run_left_running_by_a_dead_process(client):
    project = (await client.post("/api/projects", json={"name": "残留运行"})).json()
    factory = db.session_factory()
    async with factory() as session:
        run = Run(project_id=project["id"], stage="pre", status="running")
        session.add(run)
        await session.flush()
        step = RunStep(run_id=run.id, seq=1, key="parse", name="解析招标资料", status="running")
        session.add(step)
        await session.commit()
        run_id, step_id = run.id, step.id

    response = await client.post(f"/api/runs/{run_id}/cancel")
    assert response.status_code == 200 and response.json()["status"] == "cancelled"
    async with factory() as session:
        assert (await session.get(RunStep, step_id)).status == "skipped"
        # 取消要留审计：谁、什么时候、取消了哪次审查
        entry = (
            await session.execute(
                select(AuditLog).where(AuditLog.action == "run.cancel", AuditLog.object_id == run_id)
            )
        ).scalars().first()
        assert entry is not None and entry.before == {"status": "running"}


async def test_events_stream_closes_when_run_is_cancelled(client):
    """取消也是终态：事件流推送一次已取消的状态后必须关闭，不能挂着长连接一直查库。

    用 wait_for 包住消费过程：如果流不关闭，测试会超时失败，而不是把整个测试套件卡死。
    """
    project = (await client.post("/api/projects", json={"name": "取消后事件流"})).json()
    factory = db.session_factory()
    async with factory() as session:
        run = Run(project_id=project["id"], stage="pre", status="running")
        session.add(run)
        await session.flush()
        step = RunStep(run_id=run.id, seq=1, key="parse", name="解析招标资料", status="running")
        session.add(step)
        await session.commit()
        run_id = run.id

    cancelled = await client.post(f"/api/runs/{run_id}/cancel")
    assert cancelled.status_code == 200 and cancelled.json()["status"] == "cancelled"

    async def consume():
        lines: list[str] = []
        async with client.stream("GET", f"/api/runs/{run_id}/events") as response:
            assert response.status_code == 200
            async for line in response.aiter_lines():
                lines.append(line)
        return lines

    lines = await asyncio.wait_for(consume(), timeout=20)
    payloads = [json.loads(line[len("data: ") :]) for line in lines if line.startswith("data: ")]
    assert payloads and payloads[-1]["status"] == "cancelled"


async def test_response_matrix_endpoint(client):
    project, bidder = await _project_with_materials(client, "响应矩阵")
    response = await client.get(f"/api/projects/{project['id']}/matrix", params={"bidder": bidder["id"]})
    assert response.status_code == 200
    body = response.json()
    assert body["bidder"]["name"] == "甲公司"
    assert set(body["counts"]) == set(matrix.VERDICTS)
    assert body["shown"] <= body["limit"] and body["errors"] == []
    # 不属于这个项目的投标人：说清楚，不返回空矩阵装作没问题
    other = (await client.post("/api/projects", json={"name": "别的项目"})).json()
    assert (await client.get(f"/api/projects/{other['id']}/matrix", params={"bidder": bidder["id"]})).status_code == 422


async def test_provider_query_and_verification_evidence(client, monkeypatch):
    from app.core.config import get_settings
    from app.providers import registry

    config = Path(get_settings().data_dir) / "providers-test.yaml"
    monkeypatch.setenv("INSPECTOR_PROVIDERS_CONFIG", str(config))
    registry.reset_state()
    config.write_text(
        "providers:\n"
        "  - name: mock\n    kind: mock\n    mode: mock\n    enabled: true\n"
        "  - name: snap\n    kind: snapshot\n    mode: snapshot\n    enabled: true\n",
        encoding="utf-8",
    )

    mock = next(item for item in (await client.get("/api/providers")).json() if item["name"] == "mock")
    assert mock["label"] == "演示数据" and mock["kind_label"] == "演示数据"

    queried = (await client.post("/api/providers/mock/query", json={"subject": "某某公司"})).json()
    assert queried["mode"] == "mock" and queried["payload"]["demo"] is True
    assert "演示数据" in queried["payload"]["notice"]
    # 快照模式但没有导入快照：不报错也不假装查到了，把原因写在结果里
    degraded = (await client.post("/api/providers/snap/query", json={"subject": "某某公司"})).json()
    assert "没有离线快照" in degraded["payload"]["error"]
    assert (await client.post("/api/providers/nope/query", json={"subject": "x"})).status_code == 404

    project = (await client.post("/api/projects", json={"name": "存证"})).json()
    task = (
        await client.post(
            f"/api/projects/{project['id']}/verifications",
            json={"subject": "某某公司", "item": "股东是否交叉", "official_source": "https://www.gsxt.gov.cn/"},
        )
    ).json()
    saved = await client.put(
        f"/api/verifications/{task['id']}",
        data={"status": "verified", "conclusion": "无交叉持股", "verifier": "张工"},
        files={"evidence": ("截图.png", b"\x89PNG\r\n\x1a\nfake", "image/png")},
    )
    assert saved.status_code == 200 and saved.json()["evidence_name"] == "截图.png"
    evidence = await client.get(f"/api/verifications/{task['id']}/evidence")
    assert evidence.status_code == 200 and evidence.content.startswith(b"\x89PNG")
    assert "inline" in evidence.headers["content-disposition"]

    assert (await client.delete(f"/api/verifications/{task['id']}")).status_code == 204
    assert (await client.get(f"/api/verifications/{task['id']}/evidence")).status_code == 404
    config.unlink(missing_ok=True)


async def test_knowledge_seed_reports_added_count_and_health_has_ocr(client):
    seeded = await client.post("/api/kb/seed")
    assert seeded.status_code == 200 and seeded.json()["added"] > 0
    assert (await client.post("/api/kb/seed")).json()["added"] == 0
    health = (await client.get("/api/health")).json()
    assert health["checks"]["ocr"]["status"] in {"ok", "degraded"}
