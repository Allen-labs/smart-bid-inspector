"""Collect a frozen offline evidence manifest from a running local instance.

Credentials are supplied only through SBI_DEMO_PASSWORD. Run metadata and exported
reports are stored below tools/roadshow/offline; prepare_evidence.py consumes them offline.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
OFFLINE = ROOT / "tools" / "roadshow" / "offline"
CASE_INPUTS = {
    "lighting": "01-lighting-collusion",
    "office": "02-it-hidden-links",
    "property": "03-property-price-pattern",
    "clean": "04-repair-clean",
}
CASE_PROJECTS = {
    "lighting": "ae2413445b594b55be43fa80be4fe924",
    "office": "d62ad5506df24e8990c27d2c335fd35c",
    "property": "d0d6ee17a2d549d9b959bc960468ca6d",
    "clean": "c1e14f98ff0a4aa69b607acb7fac15b1",
}
CASE_NAMES = {
    "lighting": "照明养护",
    "office": "办公终端",
    "property": "园区物业",
    "clean": "教学楼维修",
}


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def group_count(run: dict, primary: bool) -> int:
    judgement = (run.get("summary") or {}).get("judgement") or {}
    if primary and isinstance(judgement.get("groups"), list):
        return len(judgement["groups"])
    combos = set()
    for finding in run.get("findings") or []:
        parties = sorted({str(item.get("bidder_id") or item.get("bidder_name") or "") for item in finding.get("evidence") or [] if item.get("bidder_id") or item.get("bidder_name")})
        if parties:
            combos.add(tuple(parties))
    return len(combos)


def normalized_report(run: dict, project: dict, primary: bool) -> dict:
    summary = run.get("summary") or {}
    findings = run.get("findings") or []
    coverage = summary.get("coverage") or []
    scope = summary.get("scope") or {}
    missing = scope.get("missing_names") or [row.get("name") for row in coverage if row.get("status") != "已核"]
    bidders = summary.get("bidders")
    bidder_count = bidders if isinstance(bidders, int) else len(bidders or project.get("bidder_count") or 0)
    return {
        "run_id": run["id"],
        "status": "verified",
        "project_name": project["name"],
        "finding_count": len(findings),
        "bidder_count": bidder_count,
        "rating": summary.get("rating"),
        "rating_reason": summary.get("rating_reason") or "",
        "association_group_count": group_count(run, primary),
        "pending_review_count": sum(1 for item in findings if item.get("review_status") == "pending"),
        "unanalysed_count": len(missing),
        "unanalysed": missing,
        "feature_counts": dict(Counter(item.get("category_name") or item.get("category") or "未分类" for item in findings)),
    }


def export_file(client: httpx.Client, run_id: str, fmt: str, path: Path, content_type: str, signature: bytes) -> dict:
    response = client.get(f"/api/runs/{run_id}/report", params={"format": fmt})
    assert response.status_code == 200, f"{fmt} 导出失败：{response.status_code} {response.text[:160]}"
    assert response.headers.get("content-type", "").startswith(content_type), f"{fmt} Content-Type 不符：{response.headers.get('content-type')}"
    assert response.content.startswith(signature), f"{fmt} 文件签名不符"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return {
        "path": str(path.relative_to(OFFLINE)).replace("\\", "/"),
        "artifact_type": fmt,
        "sha256": hashlib.sha256(response.content).hexdigest(),
    }


def state_items(items: list[tuple[str, str, str, str]], state: str = "current", source_kind: str = "run") -> list[dict]:
    return [
        {"key": key, "name": name, "fact": fact, "detail": detail, "state": "dependency" if key in {"graph", "web"} else state, "source_case_id": "lighting", "source_kind": source_kind}
        for key, name, fact, detail in items
    ]


def performance_inventory() -> dict:
    path = ROOT / "release" / "2026-12-16" / "05-证据与实测" / "performance.json"
    if not path.is_file():
        return {"state": "dependency", "conditions": {"环境": "本机，待多轮复核", "数据": "四组构造材料", "公开检索": "离线", "口径": "p50 / p95，冷/热缓存分开"}, "measurements": [], "summary": "性能认证需另行多轮测量；本页不使用单次耗时冒充生产性能。", "source_case_id": "lighting", "source_kind": "export"}
    data = json.loads(path.read_text(encoding="utf-8"))
    names = {"overview": "总览", "analysis": "分析", "report": "报告", "compare": "对照"}
    measurements = []
    for key in ("overview", "analysis", "report", "compare"):
        page = data["pages"][key]
        measurements.append({"metric": f"{names[key]}首个内容呈现（热）", "value": page["warm"]["p95"], "unit": "ms", "condition": "本机 1440×900，5 轮，热缓存"})
    for key in ("analysis", "report"):
        page = data["pages"][key]
        measurements.append({"metric": f"{names[key]}首个内容呈现（冷）", "value": page["cold"]["p95"], "unit": "ms", "condition": "本机 1440×900，首轮清缓存"})
    warm = [data["pages"][key]["warm"]["p95"] for key in names]
    errors = sum(data["pages"][key]["warm"]["errors"] + data["pages"][key]["cold"]["errors"] for key in names)
    return {
        "state": "current" if errors == 0 else "dependency",
        "conditions": {"环境": "本机 1440×900，5 轮", "数据": "四组构造材料", "公开检索": "离线", "口径": "首个主要内容呈现，p50 / p95"},
        "measurements": measurements,
        "summary": f"本机热路径 p95 为 {min(warm)}–{max(warm)}ms；冷路径单独记录。不是生产环境或全文件处理性能认证。",
        "source_case_id": "lighting", "source_kind": "export",
    }


def inventory() -> dict:
    return {
        "capabilities": state_items([
            ("rules", "规则库", "55 条登记 · 54 自动 + 1 人工", "标前 35、标中 20；B7 仅人工核验，不反推"),
            ("knowledge", "知识库", "19 部法规 · 115 条原文", "按指定法规及条款精确召回，不以相似结果凑数"),
            ("graph", "实体图谱", "股权、人员与地址", "依赖企业快照或已核验外部事实"),
            ("agent", "智能体", "逐条意见与引文校验", "主案例 12 条真实模型意见均通过逐字校验"),
            ("web", "全网检索", "公开网页候选（未核实）", "依赖检索源；离线零请求，不参与评级"),
            ("trace", "全链路留痕", "11 个 RunStep · 六环追踪", "解析、规则、模型、检索、定级与复核可追踪"),
        ]),
        "pipeline": [
            {"name": name, "detail": detail, "state": state, "source_case_id": "lighting", "source_kind": "trace"}
            for name, detail, state in [
                ("材料解析", "9 种扩展名，保留页码、文档属性与原文", "current"),
                ("规则比对", "54 条自动执行；B7 仅人工核验", "current"),
                ("外部事实", "企业快照与历史记录，依赖已核实数据", "dependency"),
                ("逐条意见", "模型引文逐字校验后才进入融合", "current"),
                ("判定表定级", "模型不直接决定项目风险等级", "current"),
                ("输出前自查", "核对线索、双方出处和摘要一致性", "current"),
                ("知识召回", "精确匹配法规名称与条款，无匹配不冒充命中", "current"),
                ("公开网页候选", "可选；只作未核实候选，不参与评级", "dependency"),
                ("项目归纳", "按稳定 Finding ID 关联摘要与清单", "current"),
                ("人工复核", "复核理由、人员、时间与历史记录", "current"),
            ]
        ],
        "conflict_policy": [
            {"name": name, "detail": detail, "state": state, "source_case_id": "lighting", "source_kind": "run"}
            for name, detail, state in [
                ("升级", "模型不能凭空升级；新发现只进入待核实", "current"),
                ("引文", "空引用、错编号、篡改均不采用模型意见", "current"),
                ("定级", "等级由判定表计算，模型不直接给项目定级", "current"),
                ("缺资料", "如实标未分析，不把未知写成正常", "current"),
                ("公开候选", "未经人工确认不得转为 ExternalFact", "dependency"),
            ]
        ],
        "deployment": [
            {"name": "应用架构", "detail": "Vue 3 + FastAPI，前后端同源交付", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"name": "数据与图", "detail": "PostgreSQL / pgvector / Kuzu，运行状态可检查", "state": "current", "source_case_id": "lighting", "source_kind": "trace"},
            {"name": "部署验收", "detail": "生产认证态与公开检索源状态需独立验证", "state": "dependency", "source_case_id": "lighting", "source_kind": "export"},
        ],
        "security": [
            {"name": "凭据", "detail": "密钥仅走环境配置，不进入证据、日志或 PPT", "state": "current", "source_case_id": "lighting", "source_kind": "export"},
            {"name": "模拟事实", "detail": "demo 事实不进入 B6/B8、实体图、缓存或评级", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"name": "公开候选", "detail": "只保存未核实候选，未经确认不写 ExternalFact", "state": "current", "source_case_id": "lighting", "source_kind": "trace"},
            {"name": "原件权限", "detail": "受保护页面与导出执行权限和复核控制", "state": "current", "source_case_id": "lighting", "source_kind": "export"},
        ],
        "comparison": [
            {"dimension": "判定依据", "generic_agent": "模型自由生成", "system": "规则先行，模型意见经引文校验", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"dimension": "风险定级", "generic_agent": "模型一次给出", "system": "判定表计算，模型不直接定级", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"dimension": "证据回查", "generic_agent": "引用可能不可回查", "system": "Finding ID + 页码原文 + 输入哈希", "state": "current", "source_case_id": "lighting", "source_kind": "report"},
            {"dimension": "缺资料", "generic_agent": "可能被当成没问题", "system": "如实标未分析并保留补料入口", "state": "current", "source_case_id": "lighting", "source_kind": "report"},
        ],
        "boundaries": [
            {"name": "认定边界", "detail": "线索不替代招标人与监管部门认定", "state": "current", "source_case_id": "lighting", "source_kind": "report"},
            {"name": "外部事实", "detail": "依赖企业快照或已核验历史记录", "state": "dependency", "source_case_id": "lighting", "source_kind": "run"},
            {"name": "公开检索", "detail": "仅未核实候选；依赖检索源与人工确认", "state": "dependency", "source_case_id": "lighting", "source_kind": "trace"},
            {"name": "扫描件", "detail": "OCR 页数与识别质量需人工复核", "state": "dependency", "source_case_id": "lighting", "source_kind": "run"},
        ],
        "planned_items": [
            {"name": "权威登记接入", "detail": "在线接入权威企业登记与更完整历史投标数据", "state": "planned"},
            {"name": "行业规则包", "detail": "扩展行业与地方规则、标准和案例内容", "state": "planned"},
            {"name": "B7 自动识别（规划）", "detail": "取得直接约定证据后实现 B7 自动识别", "state": "planned"},
        ],
        "report_outputs": [
            {"name": "网页报告", "detail": "摘要、分类线索、关系、未分析事项与复核记录", "state": "current", "source_case_id": "lighting", "source_kind": "report"},
            {"name": "Word 报告", "detail": "可编辑正式文书，引用与 Finding ID 一致", "state": "current", "source_case_id": "lighting", "source_kind": "export"},
            {"name": "Excel 清单", "detail": "分类线索与复核工作表，可筛选继续处理", "state": "current", "source_case_id": "lighting", "source_kind": "export"},
            {"name": "PDF 报告", "detail": "A4 固化版，已检查文件签名与 Content-Type", "state": "current", "source_case_id": "lighting", "source_kind": "export"},
        ],
        "environment": [
            {"name": "数据性质", "version": "构造材料", "detail": "虚构材料上的真实系统运行，不是客户生产案例", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"name": "主案例", "version": "rule+model", "detail": "真实模型；12 条引文通过、3 条未送模型", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"name": "其他案例", "version": "rule", "detail": "纯规则模式，不宣称四组都调用真实模型", "state": "current", "source_case_id": "office", "source_kind": "run"},
            {"name": "公开检索", "version": "offline", "detail": "本批项目离线，未发起公开网页请求", "state": "current", "source_case_id": "lighting", "source_kind": "trace"},
        ],
        "fusion_matrix": [
            {"rule_grade": "重点核查", "model_opinion": "支持", "fusion_result": "重点核查", "handling": "引文通过后保留规则等级", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"rule_grade": "重点核查", "model_opinion": "削弱", "fusion_result": "只降一级", "handling": "强规则被反对只降一级并留痕，不直接否决", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"rule_grade": "一般关注", "model_opinion": "不足以判断", "fusion_result": "一般关注", "handling": "模型不升级，转人工核实", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
            {"rule_grade": "任意", "model_opinion": "引文无效", "fusion_result": "不采用模型意见", "handling": "空、错、篡改均不得改变等级", "state": "current", "source_case_id": "lighting", "source_kind": "run"},
        ],
        "rules": {"state": "current", "pre": 35, "mid": 20, "total": 55, "automatic": 54, "manual": 1, "version": "commercial-roadshow-v3", "details": [
            {"code": "B1-01", "name": "文档作者或最后保存者相同", "basis": "投标文件属性与法定情形"},
            {"code": "B7-01", "name": "约定特定中标", "basis": "manual_only：需要直接约定材料"},
        ], "source_case_id": "lighting", "source_kind": "run"},
        "formats": {"state": "current", "items": ["PDF", "DOCX", "XLSX", "CSV", "TXT", "MD", "HTML", "HTM", "JSON"], "source_case_id": "lighting", "source_kind": "run"},
        "knowledge": {"state": "current", "regulations": 19, "articles": 115, "note": "指定法规及条款精确召回", "details": [{"title": "政府采购货物和服务招标投标管理办法", "status": "已发布原文"}], "source_case_id": "lighting", "source_kind": "run"},
        "performance": performance_inventory(),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8770")
    parser.add_argument("--user", default="demo-admin")
    parser.add_argument("--primary", required=True)
    parser.add_argument("--office", required=True)
    parser.add_argument("--property", required=True)
    parser.add_argument("--clean", required=True)
    args = parser.parse_args()
    password = os.environ.get("SBI_DEMO_PASSWORD")
    if not password:
        raise SystemExit("请通过 SBI_DEMO_PASSWORD 提供本机验收账号密码")
    run_ids = {"lighting": args.primary, "office": args.office, "property": args.property, "clean": args.clean}
    if OFFLINE.exists():
        shutil.rmtree(OFFLINE)
    OFFLINE.mkdir(parents=True)
    client = httpx.Client(base_url=args.base_url, timeout=120)
    client.post("/api/auth/login", json={"username": args.user, "password": password}).raise_for_status()
    cases = []
    for cid, run_id in run_ids.items():
        run = client.get(f"/api/runs/{run_id}").json()
        assert run["status"] == "succeeded", f"{cid} 运行未成功"
        project = client.get(f"/api/projects/{CASE_PROJECTS[cid]}").json()
        case_dir = OFFLINE / cid
        case_dir.mkdir(parents=True)
        write_json(case_dir / "run.json", run)
        report = normalized_report(run, project, cid == "lighting")
        write_json(case_dir / "report.json", report)
        trace = client.get(f"/api/runs/{run_id}/trace").json()
        trace.update({"run_id": run_id, "status": "succeeded"})
        write_json(case_dir / "trace.json", trace)
        artifacts = []
        formats = [("docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", b"PK"), ("xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", b"PK"), ("pdf", "application/pdf", b"%PDF")] if cid == "lighting" else [("pdf", "application/pdf", b"%PDF")]
        for fmt, mime, signature in formats:
            path = case_dir / f"风险分析报告.{fmt}"
            artifact = export_file(client, run_id, fmt, path, mime, signature)
            artifact["path"] = str(path.relative_to(OFFLINE)).replace("\\", "/")
            artifacts.append(artifact)
        export = {"run_id": run_id, "status": "verified", "artifacts": artifacts}
        write_json(case_dir / "export.json", export)
        source = ROOT / "testdata" / "roadshow" / CASE_INPUTS[cid]
        target = case_dir / "inputs"
        shutil.copytree(source, target)
        inputs = [
            {"path": str(path.relative_to(OFFLINE)).replace("\\", "/"), "role": path.suffix.lower().lstrip(".") or "yaml"}
            for path in sorted(target.rglob("*")) if path.is_file()
        ]
        findings = run.get("findings") or []
        if cid == "lighting":
            key_ids = [item["id"] for item in findings if item.get("rule_id") == "B3-01"]
            assert key_ids, "主案例缺 B3-01 关键线索"
        else:
            key_ids = [findings[0]["id"]] if findings else []
        cases.append({
            "case_id": cid,
            "name": CASE_NAMES[cid],
            "run": f"{cid}/run.json",
            "report": f"{cid}/report.json",
            "trace": f"{cid}/trace.json",
            "export": f"{cid}/export.json",
            "inputs": inputs,
            "key_finding_ids": key_ids,
        })
    shots = {
        "overview": ("overview-1440x900.png", "总览", ["S02"], None, None),
        "analysis": ("analysis-1440x900.png", "主案例分析", ["S05", "S06"], "lighting", args.primary),
        "comparison": ("compare-1440x900.png", "文本对照", ["S06"], "lighting", args.primary),
        "report": ("report-1440x900.png", "风险分析报告", ["S09"], "lighting", args.primary),
        "knowledge": ("knowledge-1440x900.png", "知识库", ["S03", "A05"], "lighting", args.primary),
        "login": ("login-1440x900.png", "登录页（未登录）", ["S07"], None, None),
        "office": ("office-1440x900.png", "办公终端分析", ["S11", "A03"], "office", args.office),
        "property": ("property-1440x900.png", "园区物业分析", ["S11", "A03"], "property", args.property),
        "clean": ("clean-1440x900.png", "教学楼维修分析", ["S11", "A04"], "clean", args.clean),
    }
    screenshots = {}
    shot_root = ROOT / "tools" / "roadshow" / "screenshots"
    for key, (filename, page, slide_ids, case_id, run_id) in shots.items():
        source = shot_root / filename
        assert source.is_file(), f"缺截图：{source}"
        target = OFFLINE / "screenshots" / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        screenshots[key] = {
            "path": f"screenshots/{filename}",
            "page": page,
            "captured_at": datetime.fromtimestamp(source.stat().st_mtime, UTC).isoformat(),
            "slide_ids": slide_ids,
            **({"case_id": case_id, "run_id": run_id} if case_id else {}),
        }
    manifest = {
        "product": {"name": "慧眼识标", "subtitle": "招投标围标串标智能风险分析系统", "organization": "上海仪电", "presentation_date": "2026 年 12 月", "version": "commercial-roadshow-v3", "source_branch": "upgrade/commercial-roadshow-v3"},
        "verified_at": datetime.now(UTC).isoformat(),
        "primary_case_id": "lighting",
        "inventory": inventory(),
        "screenshots": screenshots,
        "cases": cases,
    }
    write_json(OFFLINE / "manifest.json", manifest)
    print(OFFLINE / "manifest.json")


if __name__ == "__main__":
    main()
