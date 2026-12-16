"""Generate the complete roadshow document set only after evidence and deck exist.

Outputs: per-slide script, 12-minute script, 5-minute script, Q&A, incident
playbook, rehearsal sheet, offline storyboard and environment checklist.  Real
runs require the canonical verified snapshot and an existing 12-slide main deck.
This module is the only document writer; simply having the tool installed does
not create presentation-ready prose with invented evidence.
"""
from __future__ import annotations

import argparse
import os
import sys
import tempfile
from pathlib import Path

from build_deck_final import DEFAULT_OUTPUT
from pptx import Presentation
from roadshow_content import qa_entries, slide_scripts
from roadshow_evidence import (
    MAIN_ORDER,
    REPO,
    SNAPSHOT,
    STATE_LABELS,
    EvidenceError,
    assert_public_safe,
    load_snapshot,
)

DEFAULT_OUTPUT_DIR = REPO / "release" / "2026-12-16" / "01-路演文档"
FILENAMES = {
    "slides": "01-逐页讲稿.md",
    "full": "02-12分钟脚本.md",
    "short": "03-5分钟脚本.md",
    "qa": "04-QA.md",
    "incidents": "05-故障预案.md",
    "rehearsal": "06-彩排表.md",
    "storyboard": "07-离线故事板.md",
    "environment": "08-环境清单.md",
}
VISUALS = {
    "S01": "INESA 原封面；标题与日期来自快照",
    "S02": "总览截图 + 核查难点与设计原则",
    "S03": "能力计数 + 固定流程 + 知识页截图",
    "S04": "通用 Agent 机制对比表",
    "S05": "主案例指标 + 原生特征分布图 + 未分析项",
    "S06": "对照截图 + 分析截图 + finding 链路",
    "S07": "六项能力三态 + 登录页截图（无账号）",
    "S08": "执行顺序 + 冲突取舍",
    "S09": "报告截图 + 导出状态",
    "S10": "当前边界 + 规划项分栏",
    "S11": "四案例实测表",
    "S12": "INESA 原封底；收束语",
}
SHOT_SLIDES = {"S02": ["overview"], "S03": ["knowledge"], "S06": ["comparison", "analysis"], "S07": ["login"], "S09": ["report"]}


def _header(snapshot, title: str) -> str:
    fixture = "\n> **TEST FIXTURE — NOT FOR DELIVERY**：本文件仅用于结构自测。\n" if snapshot["test_fixture"] else ""
    return f"# {title}\n{fixture}\n- 产品：{snapshot['product']['name']}\n- evidence_id：`{snapshot['evidence_id']}`\n- 证据状态：已验证（离线）\n- 唯一来源：`../04-证据/evidence_snapshot.json` 与 `../04-证据/claims_register.json`\n"


def _slide_doc(snapshot) -> str:
    chunks = [_header(snapshot, "逐页讲稿"), "\n本文件与主 PPT 演讲者备注共用 `roadshow_content.slide_scripts`，QA 逐字比对。\n"]
    for item in slide_scripts(snapshot):
        claims = "、".join(f"`{claim}`" for claim in item["claim_ids"]) or "结构性说明"
        chunks.append(
            f"\n<!-- SLIDE {item['slide_id']} BEGIN -->\n"
            f"## {item['slide_id']}｜{item['title']}\n\n"
            f"**12 分钟版建议 {item['seconds_12']} 秒；5 分钟版建议 {item['seconds_5']} 秒。**\n\n"
            f"**Claims：**{claims}\n\n{item['script']}\n"
            f"<!-- SLIDE {item['slide_id']} END -->\n"
        )
    return "".join(chunks)


def _timed_doc(snapshot, short: bool) -> str:
    seconds = "seconds_5" if short else "seconds_12"
    script_key = "script_5" if short else "script"
    title = "5 分钟压缩脚本" if short else "12 分钟完整脚本"
    total = sum(item[seconds] for item in slide_scripts(snapshot))
    chunks = [_header(snapshot, title), f"\n总预算：{total} 秒。转场时间已分配到各页，不临时增加未经证据支持的数字。\n"]
    for item in slide_scripts(snapshot):
        chunks.append(f"\n## {item['slide_id']}｜{item['title']}（{item[seconds]} 秒）\n\n{item[script_key]}\n")
    return "".join(chunks)


def _qa_doc(snapshot) -> str:
    chunks = [_header(snapshot, "评委 Q&A"), "\n回答只使用快照已登记的当前事实；依赖与规划必须保留状态前缀。\n"]
    for index, item in enumerate(qa_entries(snapshot), 1):
        chunks.append(f"\n## Q{index}｜{item['question']}\n\n{item['answer']}\n")
    return "".join(chunks)


def _incidents_doc(snapshot) -> str:
    rows = [
        ("离线服务不可达", "健康检查失败或页面无法打开", "停止现场操作，切换到已 QA 的主 PPT/PDF 与离线故事板", "不连接未知网络，不临时安装服务"),
        ("模型调用超时", "RunStep 停留在非终态", "不展示该次结果；使用已完成且 hash 匹配的 run", "不把旧 run 数字贴到本次页面"),
        ("截图 hash 不一致", "构建或 QA 报 screenshot hash", "保留现场，重新走证据准备与 QA", "不手改快照 hash，不用 tools/roadshow/assets 旧图"),
        ("run/report/trace/export 不一致", "证据准备器指出 run_id、计数或评级不一致", "整组案例判为无效，修复来源后重新生成唯一快照", "不选择其中较近的一组数字凑合"),
        ("字体或版式异常", "目标机缺微软雅黑或 PDF 文本异常", "使用已验证 PDF；回到 PowerPoint 检查字体与页序", "不在现场压缩到 12pt 以下来硬塞"),
        ("PDF 缺失或页数不符", "QA 的 PDF 检查失败", "冻结包不得交付；先修复导出，再重跑全部 QA", "不把 PPTX 改名成 PDF"),
        ("依赖数据源不可用", "capability 为依赖条件", "展示条件、空态和影响范围，继续当前已验证链路", "不用模拟返回冒充实时外部事实"),
        ("时间被压缩", "主持人要求缩短汇报", "切换 5 分钟脚本，保留 S05/S06/S11 的证据和边界", "不删掉未分析项和规划标识"),
        ("现场追问未登记指标", "问题超出快照或性能条件", "明确本次没有可发布证据，记录问题，会后按同一流程补证", "不口头估算准确率、并发或吞吐"),
    ]
    table_rows = "\n".join("| " + " | ".join(row) + " |" for row in rows)
    return _header(snapshot, "故障预案") + "\n| 场景 | 触发条件 | 处置 | 禁止动作 |\n|---|---|---|---|\n" + table_rows + "\n"


def _rehearsal_doc(snapshot) -> str:
    chunks = [_header(snapshot, "彩排表"), "\n每轮彩排先核对 evidence_id，再核对页序、备注、离线故事板和故障回退。\n\n| 页 | 内容 | 12 分钟版秒数 | 5 分钟版秒数 | 操作/展示 | 通过条件 |\n|---|---|---:|---:|---|---|\n"]
    for item in slide_scripts(snapshot):
        sid = item["slide_id"]
        shots = SHOT_SLIDES.get(sid, [])
        action = "、".join(shots) + " 截图" if shots else "按页讲述，无现场点击依赖"
        chunks.append(f"| {sid} | {item['title']} | {item['seconds_12']} | {item['seconds_5']} | {action} | 标题、备注、Claims 与快照一致 |\n")
    chunks.append("\n## 每轮检查\n\n- [ ] 母版与截图 SHA256 未变，主 PPT 为 12 页。\n- [ ] 12 分钟版总预算 720 秒；5 分钟版总预算 300 秒。\n- [ ] 当前、依赖、规划三态读法一致，未分析项没有被省略。\n- [ ] 离线服务不可用时，能在不联网的情况下切换到 PDF 和故事板。\n- [ ] Q&A 不出现快照之外的准确率、性能或客户数字。\n")
    return "".join(chunks)


def _storyboard_doc(snapshot) -> str:
    chunks = [_header(snapshot, "离线故事板说明"), "\n用途：现场服务不可用时仍按同一页序讲清证据，不用旧演示包代替。所有链接均为相对路径并由 QA 检查。\n"]
    for item in slide_scripts(snapshot):
        sid = item["slide_id"]
        chunks.append(f"\n## {sid}｜{item['title']}\n\n- 画面：{VISUALS[sid]}\n- 讲述：{item['script_5']}\n")
        for key in SHOT_SLIDES.get(sid, []):
            shot = snapshot["screenshots"][key]
            link = f"../04-证据/{shot['path']}"
            chunks.append(f"- 截图：[{key}｜{shot['page']}]({link})；captured_at `{shot['captured_at']}`；SHA256 `{shot['sha256']}`；case/run `{shot.get('case_id')}/{shot.get('run_id')}`。\n")
        if not SHOT_SLIDES.get(sid):
            chunks.append("- 离线回退：使用主 PPT/PDF 中的原生表格、图形和已登记文字，不需要启动服务。\n")
    return "".join(chunks)


def _environment_doc(snapshot) -> str:
    chunks = [_header(snapshot, "环境清单"), "\n以下条目全部来自快照；未登记的版本、地址、账号或密钥不作猜测，也不写入交付包。\n\n| 环境项 | 版本/说明 | 详细条件 | 三态 | Claims |\n|---|---|---|---|---|\n"]
    for item in snapshot["environment"]:
        chunks.append(f"| {item['name']} | {item.get('version', '未登记版本')} | {item['detail']} | {STATE_LABELS[item['state']]} | {'、'.join(item['claim_ids'])} |\n")
    perf = snapshot["performance"]
    chunks.append("\n## 性能条件\n\n")
    for key, value in perf["conditions"].items():
        chunks.append(f"- {key}：{value}\n")
    chunks.append(f"\n性能结论状态：**{STATE_LABELS[perf['state']]}**。离开这些条件不得直接外推。\n")
    return "".join(chunks)


def render_documents(snapshot) -> dict[str, str]:
    return {
        FILENAMES["slides"]: _slide_doc(snapshot),
        FILENAMES["full"]: _timed_doc(snapshot, False),
        FILENAMES["short"]: _timed_doc(snapshot, True),
        FILENAMES["qa"]: _qa_doc(snapshot),
        FILENAMES["incidents"]: _incidents_doc(snapshot),
        FILENAMES["rehearsal"]: _rehearsal_doc(snapshot),
        FILENAMES["storyboard"]: _storyboard_doc(snapshot),
        FILENAMES["environment"]: _environment_doc(snapshot),
    }


def _atomic_write(path: Path, content: str, replace: bool) -> None:
    if path.exists() and not replace:
        raise EvidenceError(f"文档已存在，拒绝隐式覆盖：{path}")
    assert_public_safe(content, str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def build_documents(snapshot_path: Path = SNAPSHOT, deck_path: Path = DEFAULT_OUTPUT, output_dir: Path = DEFAULT_OUTPUT_DIR, *, allow_test_fixture: bool = False, replace: bool = False) -> list[Path]:
    snapshot = load_snapshot(snapshot_path, allow_test_fixture=allow_test_fixture)
    if not deck_path.is_file():
        raise EvidenceError("主 PPT 不存在；先构建真实 12 页主路演，不生成冒充成稿的文档")
    prs = Presentation(str(deck_path))
    if len(prs.slides) != len(MAIN_ORDER):
        raise EvidenceError("主 PPT 页数不是 12，拒绝生成讲稿")
    scripts = slide_scripts(snapshot)
    for slide, item in zip(prs.slides, scripts, strict=False):
        if slide.notes_slide.notes_text_frame.text.strip() != item["script"].strip():
            raise EvidenceError(f"{item['slide_id']} 备注与逐页稿源不一致，先重建主 PPT")
    if snapshot["test_fixture"] and "test-fixture" not in output_dir.name.lower():
        raise EvidenceError("测试文档目录名必须包含 test-fixture")
    if not snapshot["test_fixture"]:
        allowed = (REPO / "release" / "2026-12-16").resolve()
        if not output_dir.resolve().is_relative_to(allowed):
            raise EvidenceError("真实路演文档只能写入 release/2026-12-16")
    documents = render_documents(snapshot)
    if set(documents) != set(FILENAMES.values()):
        raise EvidenceError("文档集合不完整")
    if not replace:
        existing = [name for name in documents if (output_dir / name).exists()]
        if existing:
            raise EvidenceError(f"文档已存在，拒绝部分覆盖：{existing}")
    paths = []
    for name, content in documents.items():
        path = output_dir / name
        _atomic_write(path, content, replace)
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--deck", type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--replace", action="store_true")
    parser.add_argument("--allow-test-fixture", action="store_true")
    args = parser.parse_args(argv)
    try:
        paths = build_documents(args.snapshot, args.deck, args.output_dir, allow_test_fixture=args.allow_test_fixture, replace=args.replace)
    except (EvidenceError, OSError, ValueError) as exc:
        print(f"REFUSED: {exc}", file=sys.stderr)
        return 2
    for path in paths:
        print(f"saved {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
