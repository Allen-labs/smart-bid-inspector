"""TEST FIXTURES ONLY — no value in this directory is delivery evidence."""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

PPT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PPT_DIR))

from prepare_evidence import prepare  # noqa: E402 - 需要先把工具目录加入 sys.path


def _json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def make_fixture(root: Path, *, omit_screenshot: str | None = None, bad_run: bool = False) -> tuple[Path, Path]:
    """Build obviously artificial metadata; no production/demo values are used."""
    source = root / "test-fixture-input"
    out = root / "test-fixture-snapshot"
    source.mkdir(parents=True)
    specs = [
        ("FIXTURE-CASE-A", "夹具案例-甲", 11, 2, 1, "夹具-重点核查"),
        ("FIXTURE-CASE-B", "夹具案例-乙", 12, 1, 0, "夹具-疑似异常"),
        ("FIXTURE-CASE-C", "夹具案例-丙", 13, 3, 2, "夹具-重点关注"),
        ("FIXTURE-CASE-D", "夹具案例-丁", 14, 0, 0, "夹具-未发现异常"),
    ]
    cases = []
    for case_index, (cid, name, bidders, finding_count, groups, rating) in enumerate(specs):
        run_id = f"FIXTURE-RUN-{case_index + 1}"
        inputs = []
        for input_index in range(2):
            path = source / f"{cid}-input-{input_index}.txt"
            path.write_text(f"TEST FIXTURE NOT FOR DELIVERY\n{cid}\ninput {input_index}\n", encoding="utf-8")
            inputs.append({"path": path.name, "role": "fixture-bid-document"})
        findings = []
        for finding_index in range(finding_count):
            fid = f"FIXTURE-F-{case_index + 1}-{finding_index + 1}"
            findings.append({
                "id": fid,
                "run_id": run_id,
                "rule_id": f"FX-{finding_index + 1:02d}",
                "category_name": "夹具类别",
                "title": f"夹具线索-{finding_index + 1}",
                "grade": "fixture-grade",
                "confidence": 0.66,
                "fact": "TEST FIXTURE fact",
                "basis": "TEST FIXTURE basis",
                "evidence": [{"page": finding_index + 3, "quote": "TEST FIXTURE quote", "document_name": "fixture.txt"}],
                "review_status": "fixture-pending-review",
                "model_grade": "fixture-supported",
                "model_confidence": 0.66,
                "model_reason": "TEST FIXTURE model reason",
                "citation_passed": True,
                "fusion_decision": "fixture-fused",
            })
        run = {
            "id": run_id,
            "stage": "mid",
            "status": "failed" if bad_run and case_index == 0 else "succeeded",
            "mode": "offline-fixture",
            "started_at": "2099-01-01T00:00:00+00:00",
            "finished_at": "2099-01-01T00:10:00+00:00",
            "finding_count": finding_count,
            "summary": {"bidders": bidders, "rating": rating, "rating_reason": "TEST FIXTURE rating reason"},
            "findings": findings,
        }
        report = {
            "run_id": run_id,
            "status": "verified",
            "project_name": name,
            "rating": rating,
            "rating_reason": "TEST FIXTURE rating reason",
            "bidder_count": bidders,
            "finding_count": finding_count,
            "association_group_count": groups,
            "pending_review_count": finding_count,
            "unanalysed_count": 1 if case_index < 2 else 0,
            "unanalysed": ["夹具未分析事项"] if case_index < 2 else [],
            "feature_counts": {f"夹具特征-{i + 1}": finding_count - i for i in range(finding_count)},
        }
        links = [
            {"key": f"fixture-link-{i}", "name": f"夹具环-{i + 1}", "status": "done", "summary": "TEST FIXTURE", "count": i}
            for i in range(6)
        ]
        steps = [
            {"seq": i + 1, "key": f"fixture-step-{i}", "name": f"夹具步骤-{i + 1}", "status": "succeeded", "duration_ms": 10 + i, "summary": "TEST FIXTURE", "started_at": "2099-01-01T00:00:00+00:00", "finished_at": "2099-01-01T00:01:00+00:00"}
            for i in range(8)
        ]
        trace = {"run_id": run_id, "status": "succeeded", "links": links, "steps": steps, "clues": []}
        artifact = source / f"{cid}-fixture-export.bin"
        artifact.write_bytes(f"TEST FIXTURE NOT FOR DELIVERY {cid}".encode())
        export = {"run_id": run_id, "status": "verified", "artifacts": [{"path": artifact.name, "sha256": _sha(artifact), "artifact_type": "fixture"}]}
        for kind, value in (("run", run), ("report", report), ("trace", trace), ("export", export)):
            _json(source / f"{cid}-{kind}.json", value)
        cases.append({
            "case_id": cid,
            "name": name,
            "run": f"{cid}-run.json",
            "report": f"{cid}-report.json",
            "trace": f"{cid}-trace.json",
            "export": f"{cid}-export.json",
            "inputs": inputs,
            "key_finding_ids": [findings[0]["id"]] if findings else [],
        })
    shots = {
        "overview": ("总览", ["S02", "A09"], None),
        "knowledge": ("知识库", ["S03"], None),
        "analysis": ("分析", ["S06", "A09"], 0),
        "comparison": ("对照", ["S06", "A09"], 0),
        "login": ("登录", ["S07"], None),
        "report": ("报告", ["S09", "A09"], 0),
    }
    screenshots = {}
    for index, (key, (page, slides, case_index)) in enumerate(shots.items()):
        if key == omit_screenshot:
            continue
        path = source / f"fixture-{key}.png"
        image = Image.new("RGB", (1280, 800), (235 + index, 240, 245))
        draw = ImageDraw.Draw(image)
        draw.rectangle((40, 40, 1240, 760), outline=(20, 60, 120), width=4)
        draw.text((80, 80), f"TEST FIXTURE NOT FOR DELIVERY - {key}", fill=(180, 20, 20))
        image.save(path)
        item = {"path": path.name, "page": f"夹具{page}页", "captured_at": "2099-01-01T01:00:00+00:00", "slide_ids": slides}
        if case_index is not None:
            item.update({"case_id": specs[case_index][0], "run_id": f"FIXTURE-RUN-{case_index + 1}"})
        screenshots[key] = item

    def current(key, name, fact, detail, state="current", **extra):
        return {"key": key, "name": name, "fact": fact, "detail": detail, "state": state, "source_kind": "export", **extra}
    capabilities = [
        current("rules", "规则库", "12 条夹具规则", "TEST FIXTURE 可执行规则"),
        current("knowledge", "知识库", "3 部 / 9 条", "TEST FIXTURE 法规召回"),
        current("entities", "实体图谱", "夹具企业快照", "TEST FIXTURE 实体关系"),
        current("agent", "智能体", "逐条夹具意见", "TEST FIXTURE 引文校验"),
        current("web", "全网检索", "依赖夹具检索源", "TEST FIXTURE 外部条件", "dependency"),
        current("trace", "全链路留痕", "6 环夹具追踪", "TEST FIXTURE 全程留痕"),
    ]
    inventory = {
        "capabilities": capabilities,
        "pipeline": [current(f"p{i}", f"夹具流程{i + 1}", "", f"TEST FIXTURE 流程说明{i + 1}", source_kind="trace") for i in range(8)],
        "conflict_policy": [current(f"c{i}", f"夹具冲突{i + 1}", "", f"TEST FIXTURE 冲突处理{i + 1}", source_kind="trace") for i in range(5)],
        "comparison": [current(f"cmp{i}", f"夹具维度{i + 1}", "", "TEST FIXTURE 系统机制", dimension=f"夹具维度{i + 1}", generic_agent="夹具通用回答", system="夹具可复核机制") for i in range(5)],
        "boundaries": [current(f"b{i}", f"夹具边界{i + 1}", "", "TEST FIXTURE 不替代人工认定") for i in range(3)],
        "planned_items": [current(f"plan{i}", f"夹具规划{i + 1}", "", "TEST FIXTURE 尚未实现", "planned") for i in range(3)],
        "report_outputs": [current(f"out{i}", f"夹具输出{i + 1}", "", "TEST FIXTURE 导出与原件对应") for i in range(3)],
        "environment": [
            current("os", "夹具操作系统", "fixture-os", "TEST FIXTURE 离线环境", version="fixture-os-v0"),
            current("python", "夹具运行时", "fixture-python", "TEST FIXTURE 构建环境", version="fixture-python-v0"),
            current("office", "夹具 PowerPoint", "fixture-office", "TEST FIXTURE 播放环境", version="fixture-office-v0"),
            current("search", "夹具检索源", "fixture-search", "TEST FIXTURE 外部依赖", "dependency", version="not-configured"),
        ],
        "deployment": [
            current("offline", "夹具离线部署", "", "TEST FIXTURE 当前部署"),
            current("external", "夹具企业数据", "", "TEST FIXTURE 依赖导入", "dependency"),
            current("future", "夹具平台画像", "", "TEST FIXTURE 规划能力", "planned"),
        ],
        "security": [
            current("secret", "夹具凭据边界", "", "TEST FIXTURE 不写凭据"),
            current("audit", "夹具审计", "", "TEST FIXTURE 审计记录"),
            current("gateway", "夹具出网闸", "", "TEST FIXTURE 依赖部署", "dependency"),
        ],
        "fusion_matrix": [
            current(f"f{i}", f"夹具融合{i + 1}", "", "TEST FIXTURE 处理原则", rule_grade=f"fixture-g{i}", model_opinion="fixture-supported", fusion_result="fixture-result", handling="TEST FIXTURE 不越权")
            for i in range(4)
        ],
        "rules": {"state": "current", "source_kind": "export", "pre": 7, "mid": 5, "total": 12, "version": "fixture-rules-v0", "details": [{"code": "FX-01", "name": "夹具规则一", "basis": "夹具依据一"}, {"code": "FX-02", "name": "夹具规则二", "basis": "夹具依据二"}]},
        "formats": {"state": "current", "source_kind": "export", "items": ["夹具PDF", "夹具Word", "夹具Excel", "夹具文本"]},
        "knowledge": {"state": "current", "source_kind": "export", "regulations": 3, "articles": 9, "details": [{"title": "夹具法规一", "status": "fixture-published"}, {"title": "夹具法规二", "status": "fixture-published"}, {"title": "夹具法规三", "status": "fixture-deprecated"}]},
        "performance": {"state": "current", "source_kind": "export", "conditions": {"硬件": "TEST FIXTURE CPU", "数据规模": "夹具输入", "并发": "夹具串行", "模型": "fixture-model"}, "measurements": [{"metric": "夹具耗时", "value": 99, "unit": "fixture-ms", "condition": "仅夹具"}, {"metric": "夹具吞吐", "value": 88, "unit": "fixture-unit", "condition": "仅夹具"}], "summary": "TEST FIXTURE 数值不可用于交付或外推"},
    }
    manifest = {
        "test_fixture": True,
        "product": {"name": "TEST FIXTURE 慧眼识标", "subtitle": "TEST FIXTURE 非交付副标题", "organization": "TEST FIXTURE ORG", "presentation_date": "2099 年 1 月（夹具）", "version": "fixture-v0"},
        "verified_at": "2099-01-01T02:00:00+00:00",
        "primary_case_id": "FIXTURE-CASE-A",
        "cases": cases,
        "screenshots": screenshots,
        "inventory": inventory,
    }
    _json(source / "manifest.json", manifest)
    return source, out


@pytest.fixture(scope="session")
def evidence(tmp_path_factory):
    root = tmp_path_factory.mktemp("roadshow-test-fixture")
    source, out = make_fixture(root)
    snapshot, claims = prepare(source, out, allow_test_fixture=True, generated_at="2099-01-01T03:00:00+00:00")
    return {"root": root, "input": source, "snapshot": snapshot, "claims": claims}


@pytest.fixture(scope="session")
def built(evidence, tmp_path_factory):
    from build_deck_final import build
    from build_roadshow_docs import build_documents
    from build_technical_appendix import build_appendix

    root = tmp_path_factory.mktemp("builders-test-fixture")
    main = build(evidence["snapshot"], root / "test-fixture-main.pptx", allow_test_fixture=True)
    appendix = build_appendix(evidence["snapshot"], root / "test-fixture-appendix.pptx", allow_test_fixture=True)
    docs = build_documents(evidence["snapshot"], main, root / "test-fixture-docs", allow_test_fixture=True)
    return {"root": root, "main": main, "appendix": appendix, "docs": docs}
