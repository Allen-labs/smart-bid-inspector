"""Build the independent technical evidence appendix from the same snapshot.

The appendix has its own A00-A10 order and never changes the 12-slide main deck.
Current/dependency/planned states are printed on every relevant row.  No final
PDF is produced and no legacy presentation or legacy case metric is read.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from deck_common import (
    ACCENT,
    CONTENT_W,
    DEEP,
    INK,
    MUTED,
    PRIMARY,
    SOFT,
    M,
    add_fixture_mark,
    clone_cover,
    drop_template_slides,
    footer,
    new_slide,
    open_template,
    rect,
    save_deck,
    set_cover_text,
    state_badge,
    table,
    textbox,
)
from roadshow_content import appendix_titles, primary
from roadshow_evidence import (
    APPENDIX_ORDER,
    MASTER,
    REPO,
    SNAPSHOT,
    STATE_LABELS,
    EvidenceError,
    load_snapshot,
)

DEFAULT_OUTPUT = REPO / "release" / "2026-12-16" / "03-技术附录" / "慧眼识标-技术证据附录.pptx"


def _a01(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    steps = []
    selected = {0, 2, 5, 6, 9, 10}
    for index, step in enumerate(snapshot["run_steps"]):
        if index not in selected:
            continue
        duration = step.get("duration_ms")
        if type(duration) not in (int, float):
            duration = "见起止时间"
        steps.append((step.get("seq", ""), step["name"], step["status"], duration, step.get("summary", "")))
    table(slide, M, 1.43, 7.35, 5.48, ["Seq", "RunStep", "状态", "耗时(ms)", "摘要"], steps, [0.6, 1.65, 1.15, 1.1, 2.85], font_size=14)
    links = [(item["name"], item["status"], item.get("count", "未计数"), item.get("summary", "")) for item in snapshot["trace_links"]]
    table(slide, 8.18, 1.43, 4.52, 5.48, ["六环", "状态", "计数", "摘要"], links, [1.3, 0.9, 0.7, 1.62], font_size=14)
    footer(slide, snapshot, "A01")


def _a02(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    rows = []
    for item in snapshot["fusion_matrix"]:
        rows.append((item["rule_grade"], item["model_opinion"], item["fusion_result"], item["handling"], STATE_LABELS[item["state"]]))
    table(slide, M, 1.48, CONTENT_W, 4.95, ["规则等级", "模型意见", "融合结果", "处理原则", "状态"], rows, [1.4, 1.7, 1.7, 5.6, 1.7], font_size=14)
    finding = primary(snapshot)["key_findings"][0]
    review = {"pending": "待复核", "accepted": "已采纳", "rejected": "已驳回"}.get(finding["review_status"], finding["review_status"])
    textbox(slide, M, 6.58, CONTENT_W, 0.38, f"主案例实例：{finding['rule_id']}｜{finding['model_opinion']}｜{finding['fusion_decision']}｜{review}", size=16, color=DEEP, bold=True)
    footer(slide, snapshot, "A02")


def _case_block(slide, case, y: float):
    rect(slide, M, y, CONTENT_W, 2.48, fill=SOFT)
    textbox(slide, M + 0.2, y + 0.14, 7.7, 0.35, case["name"], size=18, color=DEEP, bold=True)
    textbox(slide, 8.45, y + 0.14, 4.05, 0.35, f"{case['rating']}｜{STATE_LABELS['current']}", size=16, color=PRIMARY, bold=True)
    textbox(slide, M + 0.2, y + 0.58, 12.0, 0.32, f"Run {case['run_id']}｜{case['bidder_count']} 家｜{case['finding_count']} 条｜{case['association_group_count']} 组｜待复核 {case['pending_review_count']}", size=16, color=INK)
    if case["key_findings"]:
        rows = []
        for finding in case["key_findings"][:2]:
            pages = sorted({item["page"] for item in finding["evidence"]})
            page_text = "文档属性" if pages == [0] else "第 " + "、".join(str(item) for item in pages) + " 页"
            review = {"pending": "待复核", "accepted": "已采纳", "rejected": "已驳回"}.get(finding["review_status"], finding["review_status"])
            rows.append((finding["finding_id"], finding["rule_id"], finding["title"], page_text, review))
    else:
        rows = [("无 finding", "—", "本次零线索；不等于永久无风险", "—", case["run_status"])]
    table(slide, M + 0.2, y + 1.02, 11.75, 0.98, ["Finding", "规则", "证据主题", "页码", "复核/运行"], rows, [2.0, 1.1, 5.3, 1.1, 2.25], font_size=14)
    textbox(slide, M + 0.2, y + 2.13, 11.75, 0.2, f"输入 SHA256：{case['input_files'][0]['sha256'][:20]}…｜run/report/trace/export 均已交叉核对", size=12, color=MUTED, role="source")


def _a03_a04(prs, template, snapshot, slide_id, title, cases):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    _case_block(slide, cases[0], 1.4)
    _case_block(slide, cases[1], 4.13)
    footer(slide, snapshot, slide_id)


def _a05(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    rules, formats, knowledge = snapshot["rules"], snapshot["formats"], snapshot["knowledge"]
    textbox(slide, M, 1.4, 3.8, 0.38, "规则库", size=19, color=DEEP, bold=True)
    textbox(slide, M, 1.92, 3.8, 1.2, f"标前 {rules['pre']} 条\n标中 {rules['mid']} 条\n合计 {rules['total']} 条\n版本 {rules.get('version', '已登记')}", size=16, color=INK)
    textbox(slide, 4.75, 1.4, 3.55, 0.38, "格式", size=19, color=DEEP, bold=True)
    textbox(slide, 4.75, 1.92, 3.55, 1.0, " / ".join(formats["items"]), size=14, color=INK, role="caption")
    textbox(slide, 8.65, 1.4, 4.05, 0.38, "法规知识", size=19, color=DEEP, bold=True)
    textbox(slide, 8.65, 1.92, 4.05, 1.2, f"{knowledge['regulations']} 部法规\n{knowledge['articles']} 条原文\n{STATE_LABELS[knowledge['state']]}", size=16, color=INK)
    rule_details = rules.get("details") or []
    regulation_details = knowledge.get("details") or []
    rows = []
    for index in range(max(len(rule_details), len(regulation_details), 1)):
        rule_item = rule_details[index] if index < len(rule_details) else {}
        regulation = regulation_details[index] if index < len(regulation_details) else {}
        rows.append((
            rule_item.get("code", "完整清单见快照"),
            rule_item.get("name", ""),
            rule_item.get("basis", ""),
            regulation.get("title", ""),
            regulation.get("status", ""),
        ))
    table(slide, M, 3.62, CONTENT_W, 2.95, ["规则", "名称", "依据", "法规（清单摘录）", "状态"], rows[:6], [1.1, 2.7, 3.2, 3.8, 1.3], font_size=14)
    textbox(slide, M, 6.72, CONTENT_W, 0.24, "表格为版式摘录；完整规则、格式与法规元数据及来源 hash 均在证据快照，不用旧清单补齐。", size=12, color=MUTED, role="source")
    footer(slide, snapshot, "A05")


def _a06(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "dependency")
    deployment = [(item["name"], item["detail"], STATE_LABELS[item["state"]]) for item in snapshot["deployment"]]
    security = [(item["name"], item["detail"], STATE_LABELS[item["state"]]) for item in snapshot["security"]]
    textbox(slide, M, 1.4, 5.85, 0.38, "部署条件", size=19, color=DEEP, bold=True)
    table(slide, M, 1.92, 5.85, 3.85, ["项目", "证据/条件", "状态"], deployment, [1.35, 3.15, 1.35], font_size=14)
    textbox(slide, 6.85, 1.4, 5.85, 0.38, "安全边界", size=19, color=DEEP, bold=True)
    table(slide, 6.85, 1.92, 5.85, 3.85, ["项目", "证据/条件", "状态"], security, [1.35, 3.15, 1.35], font_size=14)
    environment = snapshot["environment"]
    textbox(slide, M, 6.05, CONTENT_W, 0.34, "环境清单：" + "；".join(f"{item['name']}={item.get('version', item['detail'])}" for item in environment[:4]), size=12, color=MUTED, role="source")
    textbox(slide, M, 6.5, CONTENT_W, 0.34, "规划（未实现）项不进入当前部署承诺；账号、密钥和连接凭据不进入快照或交付包。", size=16, color=DEEP, bold=True)
    footer(slide, snapshot, "A06", state="dependency")


def _a07(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    performance = snapshot["performance"]
    state_badge(slide, performance["state"])
    conditions = [(key, value) for key, value in performance["conditions"].items()]
    table(slide, M, 1.45, 4.25, 4.95, ["性能条件", "本次登记值"], conditions, [1.65, 2.6], font_size=14)
    measurements = performance.get("measurements") or []
    rows = [(item["metric"], item["value"], item.get("unit", ""), item.get("condition", "")) for item in measurements]
    if rows:
        table(slide, 5.15, 1.45, 7.55, 4.95, ["指标", "值", "单位", "适用条件"], rows, [2.0, 1.2, 1.0, 3.35], font_size=14)
    else:
        rect(slide, 5.15, 1.45, 7.55, 4.95, fill=SOFT)
        textbox(slide, 5.5, 2.05, 6.85, 0.5, STATE_LABELS[performance["state"]], size=20, color=ACCENT, bold=True)
        textbox(slide, 5.5, 2.85, 6.85, 1.6, performance.get("summary", "未登记可发布的性能测量值；不得使用旧数字补齐。"), size=18, color=INK)
    textbox(slide, M, 6.62, CONTENT_W, 0.34, performance.get("summary", "性能只适用于本页条件，不外推。"), size=16, color=DEEP, bold=True)
    footer(slide, snapshot, "A07", state=performance["state"])


def _a08(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    comparisons = [(item["dimension"], item["generic_agent"], item["system"], STATE_LABELS[item["state"]]) for item in snapshot["comparison"]]
    table(slide, M, 1.43, 7.55, 5.35, ["维度", "通用 Agent", "本系统", "状态"], comparisons, [1.3, 2.2, 2.8, 1.25], font_size=14)
    capabilities = [(item["name"], item["fact"], STATE_LABELS[item["state"]]) for item in snapshot["capabilities"]]
    table(slide, 8.4, 1.43, 4.3, 5.35, ["能力", "本次事实", "三态"], capabilities, [1.2, 1.8, 1.3], font_size=14)
    footer(slide, snapshot, "A08")


def _a09(prs, template, snapshot, title):
    slide = new_slide(prs, template, title)
    state_badge(slide, "current")
    claims = sorted(
        (claim for claim in snapshot["claims"] if claim["state"] == "current" and (set(claim["slide_ids"]) & {"S05", "S06", "S11", "A09"})),
        key=lambda claim: claim["claim_id"],
    )
    rows = []
    for claim in claims[:8]:
        pages = "、".join(str(page) for page in claim["pages"][:3]) or "—"
        refs = ",".join(claim["slide_ids"])
        rows.append((claim["claim_id"], claim.get("case_id") or "—", claim.get("finding_id") or "—", pages, refs))
    table(slide, M, 1.45, CONTENT_W, 4.95, ["Claim", "Case", "Finding", "页/页面", "Slide 映射"], rows, [3.3, 2.0, 2.3, 1.5, 3.0], font_size=14)
    textbox(slide, M, 6.58, CONTENT_W, 0.38, f"完整 register：{len(snapshot['claims'])} 条｜SHA256 {snapshot['claims_sha256'][:24]}…｜本页只作索引摘录", size=16, color=DEEP, bold=True)
    footer(slide, snapshot, "A09")


def build_appendix(snapshot_path: Path = SNAPSHOT, output: Path = DEFAULT_OUTPUT, *, allow_test_fixture: bool = False, master: Path = MASTER) -> Path:
    snapshot = load_snapshot(snapshot_path, allow_test_fixture=allow_test_fixture)
    fixture = snapshot["test_fixture"]
    titles = appendix_titles(snapshot)
    prs, cover_shapes = open_template(snapshot, master)
    cover, template = prs.slides[0], prs.slides[1]
    product = snapshot["product"]
    set_cover_text(cover, titles["A00"], "RunStep · 融合 · 案例 · 部署 · 性能 · 对比", product["presentation_date"])
    _a01(prs, template, snapshot, titles["A01"])
    _a02(prs, template, snapshot, titles["A02"])
    _a03_a04(prs, template, snapshot, "A03", titles["A03"], snapshot["cases"][:2])
    _a03_a04(prs, template, snapshot, "A04", titles["A04"], snapshot["cases"][2:])
    _a05(prs, template, snapshot, titles["A05"])
    _a06(prs, template, snapshot, titles["A06"])
    _a07(prs, template, snapshot, titles["A07"])
    _a08(prs, template, snapshot, titles["A08"])
    _a09(prs, template, snapshot, titles["A09"])
    closing = clone_cover(prs, cover, cover_shapes)
    set_cover_text(closing, titles["A10"], f"{product['name']} · 技术证据附录", "")
    drop_template_slides(prs)
    if len(prs.slides) != len(APPENDIX_ORDER):
        raise EvidenceError("技术附录页序内部错误")
    for slide_id, slide in zip(APPENDIX_ORDER, prs.slides, strict=False):
        slide.notes_slide.notes_text_frame.text = f"{titles[slide_id]}。本页来源为 evidence_id {snapshot['evidence_id']}，三态与 claims 以快照为准。"
        if fixture:
            add_fixture_mark(slide)
    return save_deck(prs, output, expected_slides=len(APPENDIX_ORDER), fixture=fixture)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--allow-test-fixture", action="store_true", help="仅自测；输出文件名必须含 test-fixture")
    args = parser.parse_args(argv)
    try:
        path = build_appendix(args.snapshot, args.output, allow_test_fixture=args.allow_test_fixture)
    except (EvidenceError, OSError, ValueError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    print(f"saved {path} (11 slides; PDF not generated)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
