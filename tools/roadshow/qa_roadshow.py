"""Fail-closed structural QA and frozen-package verification.

Checks master/source hashes, preserved OOXML master/theme parts, INESA image
relationships on both covers, slide order, placeholders, minimum fonts, notes vs
per-slide script, current/dependency/planned labels, PDF pages/text, relative
Markdown links, manifest + SHA256SUMS and the delivery whitelist.  It never
"repairs" a deck or substitutes values from an older package.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from urllib.parse import unquote
from zipfile import ZipFile

from build_deck_final import DEFAULT_OUTPUT as MAIN_DECK
from build_roadshow_docs import FILENAMES
from build_technical_appendix import DEFAULT_OUTPUT as APPENDIX_DECK
from lxml import etree
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from roadshow_content import appendix_titles, slide_scripts, slide_titles
from roadshow_evidence import (
    APPENDIX_ORDER,
    MAIN_ORDER,
    MASTER,
    SNAPSHOT,
    STATE_LABELS,
    EvidenceError,
    load_snapshot,
    sha256_file,
    verify_master,
)

PLACEHOLDERS = (
    "click to add", "lorem", "todo", "tbd", "xxx", "[insert", "{{", "}}",
    "待补截图", "待填写", "占位符", "竞赛前提示事项", "分组及智能体内容方向选择", "联系人：", "智启未来",
)
DOC_PATHS = [f"01-路演文档/{name}" for name in FILENAMES.values()]
REQUIRED_PAYLOAD = {
    "README.md",
    "02-主路演/慧眼识标-主路演.pptx",
    "02-主路演/慧眼识标-主路演.pdf",
    "03-技术附录/慧眼识标-技术证据附录.pptx",
    "04-证据/evidence_snapshot.json",
    "04-证据/claims_register.json",
    *DOC_PATHS,
    "05-证据与实测/performance.json",
}
OPTIONAL_PAYLOAD = {
    "03-技术附录/慧眼识标-技术证据附录.pdf",
    "06-离线演示/慧眼识标-完整操作.webm",
    "06-离线演示/慧眼识标-完整操作.mp4",
    "06-离线演示/慧眼识标-90秒备用.webm",
    "06-离线演示/慧眼识标-90秒备用.mp4",
    "06-离线演示/慧眼识标-静态故事板.pdf",
    "QA-验收结果.json",
}
# 顶层 ZIP 是整包分发容器，在封包校验之外生成，不进入 manifest/SHA256SUMS。
PACKAGE_ARCHIVE = "慧眼识标-演示包-路演冻结版.zip"
ASSET_RE = re.compile(r"04-证据/evidence/assets/[0-9a-f]{64}\.(?:png|jpg)")
PREVIEW_RE = re.compile(r"02-主路演/逐页预览/slide-\d{2}\.png")
MATERIAL_RE = re.compile(r"07-演示材料/(?:01-lighting-collusion|02-it-hidden-links|03-property-price-pattern|04-repair-clean)/.+")
CASE_EVIDENCE_RE = re.compile(r"05-证据与实测/cases/(?:lighting|office|property|clean)/.+")


@dataclass
class QAReport:
    checks: list[dict[str, str]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return all(item["status"] == "PASS" for item in self.checks)

    def record(self, name: str, passed: bool, detail: str = "") -> None:
        self.checks.append({"name": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    def run(self, name: str, function: Callable[[], None]) -> None:
        try:
            function()
        except Exception as exc:  # noqa: BLE001 - fail-closed：任何错误都记为未通过，不冒充成功
            self.record(name, False, str(exc))
        else:
            self.record(name, True)

    def require(self, condition: bool, name: str, detail: str = "") -> None:
        if not condition:
            raise EvidenceError(detail or name)

    def raise_if_failed(self) -> None:
        if not self.ok:
            failures = "; ".join(f"{item['name']}: {item['detail']}" for item in self.checks if item["status"] == "FAIL")
            raise EvidenceError(failures)


def _shape_texts(shapes):
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            yield from _shape_texts(shape.shapes)
        else:
            yield shape


def _slide_text(slide) -> str:
    chunks = []
    for shape in _shape_texts(slide.shapes):
        if getattr(shape, "has_text_frame", False):
            chunks.append(shape.text_frame.text)
        if getattr(shape, "has_table", False):
            for row in shape.table.rows:
                for cell in row.cells:
                    chunks.append(cell.text)
    return "\n".join(chunks)


def _expected_titles(snapshot, kind: str) -> dict[str, str]:
    return slide_titles(snapshot) if kind == "main" else appendix_titles(snapshot)


def _check_order_and_text(prs, snapshot, kind: str) -> None:
    order = MAIN_ORDER if kind == "main" else APPENDIX_ORDER
    titles = _expected_titles(snapshot, kind)
    if len(prs.slides) != len(order):
        raise EvidenceError(f"页数 {len(prs.slides)} != {len(order)}")
    for slide_id, slide in zip(order, prs.slides, strict=False):
        text = _slide_text(slide)
        expected = titles[slide_id]
        if expected not in text:
            raise EvidenceError(f"{slide_id} 标题或页序不符：应包含 {expected!r}")
        lowered = text.lower()
        for token in PLACEHOLDERS:
            if token.lower() in lowered:
                raise EvidenceError(f"{slide_id} 含占位符或母版残留：{token}")
        for shape in slide.shapes:
            if shape.left < 0 or shape.top < 0 or shape.left + shape.width > prs.slide_width or shape.top + shape.height > prs.slide_height:
                raise EvidenceError(f"{slide_id} 形状越出画布：{shape.name}")


def _iter_runs(shape):
    if getattr(shape, "has_text_frame", False):
        for para in shape.text_frame.paragraphs:
            yield from para.runs
    if getattr(shape, "has_table", False):
        for row in shape.table.rows:
            for cell in row.cells:
                for para in cell.text_frame.paragraphs:
                    yield from para.runs


def _check_fonts(prs, kind: str) -> None:
    order = MAIN_ORDER if kind == "main" else APPENDIX_ORDER
    for slide_id, slide in zip(order, prs.slides, strict=False):
        for shape in _shape_texts(slide.shapes):
            role = shape.name.split(":", 1)[1] if shape.name.startswith("roadshow:") else "template"
            for run in _iter_runs(shape):
                if not run.text.strip():
                    continue
                if run.font.size is None:
                    raise EvidenceError(f"{slide_id}/{shape.name} 文本未显式设置字号：{run.text[:30]!r}")
                size = run.font.size.pt
                if size < 12:
                    raise EvidenceError(f"{slide_id}/{shape.name} 字号 {size} < 12pt")
                if getattr(shape, "has_table", False) or role == "table":
                    if not 14 <= size <= 16:
                        raise EvidenceError(f"{slide_id} 表格字号 {size} 不在 14–16pt")
                elif role == "body" and not 16 <= size <= 20:
                    raise EvidenceError(f"{slide_id} 正文字号 {size} 不在 16–20pt")
                elif role in {"source", "caption", "label"} and size < 12:
                    raise EvidenceError(f"{slide_id} 来源/标注字号 {size} < 12pt")
                elif role == "stat" and size < 20:
                    raise EvidenceError(f"{slide_id} 数字焦点字号不足")
                elif role == "template" and slide_id not in {"S01", "S12", "A00", "A10"} and size < 12:
                    raise EvidenceError(f"{slide_id} 母版文字字号不足")
        # Chart text is not exposed as ordinary runs; inspect explicit chart sizes.
        for rel in slide.part.rels.values():
            if rel.reltype.endswith("/chart"):
                root = etree.fromstring(rel.target_part.blob)
                for node in root.xpath("//*[@sz]"):
                    if etree.QName(node).localname in {"rPr", "defRPr", "endParaRPr"}:
                        size = int(node.get("sz")) / 100
                        if size < 12:
                            raise EvidenceError(f"{slide_id} 图表字号 {size} < 12pt")


def _check_notes(prs, snapshot, kind: str) -> None:
    if kind == "main":
        for slide, item in zip(prs.slides, slide_scripts(snapshot), strict=False):
            actual = slide.notes_slide.notes_text_frame.text.strip()
            if actual != item["script"].strip():
                raise EvidenceError(f"{item['slide_id']} 备注与逐页稿不一致")
    else:
        titles = appendix_titles(snapshot)
        for slide_id, slide in zip(APPENDIX_ORDER, prs.slides, strict=False):
            actual = slide.notes_slide.notes_text_frame.text
            if titles[slide_id] not in actual or snapshot["evidence_id"] not in actual:
                raise EvidenceError(f"{slide_id} 技术附录备注缺标题或 evidence_id")


def _check_states(prs, snapshot, kind: str) -> None:
    texts = [_slide_text(slide) for slide in prs.slides]
    all_text = "\n".join(texts)
    if "当前已验证" not in all_text or "规划（未实现）" not in all_text:
        raise EvidenceError("当前与规划标识不完整")
    if any(item["state"] == "dependency" for key in ("capabilities", "deployment", "security") for item in snapshot[key]) and "依赖条件" not in all_text:
        raise EvidenceError("存在依赖项但页面缺依赖条件标识")
    planned_items = [item for key in ("planned_items", "capabilities", "deployment", "security") for item in snapshot[key] if item["state"] == "planned"]
    for item in planned_items:
        name = item["name"]
        for index, text in enumerate(texts):
            if name in text and "规划" not in text:
                raise EvidenceError(f"规划项 {name} 在第 {index + 1} 页未明确标规划")
    if kind == "main":
        for item in snapshot["capabilities"]:
            if item["name"] not in texts[6] or STATE_LABELS[item["state"]] not in texts[6]:
                raise EvidenceError(f"S07 能力 {item['name']} 缺三态")
    else:
        for item in snapshot["capabilities"]:
            if item["name"] not in texts[8] or STATE_LABELS[item["state"]] not in texts[8]:
                raise EvidenceError(f"A08 能力 {item['name']} 缺三态")


def _slide_part_names(archive: ZipFile) -> list[str]:
    root = etree.fromstring(archive.read("ppt/presentation.xml"))
    rels = etree.fromstring(archive.read("ppt/_rels/presentation.xml.rels"))
    ns_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    targets = {rel.get("Id"): rel.get("Target") for rel in rels.findall(f"{{{ns_rel}}}Relationship")}
    ns_p = "http://schemas.openxmlformats.org/presentationml/2006/main"
    ns_r = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
    names = []
    for node in root.findall(f".//{{{ns_p}}}sldId"):
        target = targets[node.get(ns_r)].replace("\\", "/")
        names.append(str(PurePosixPath("ppt") / target))
    return names


def _zip_image_hashes(archive: ZipFile, slide_number: int) -> set[str]:
    slide_name = _slide_part_names(archive)[slide_number - 1]
    rel_name = f"ppt/slides/_rels/{PurePosixPath(slide_name).name}.rels"
    root = etree.fromstring(archive.read(slide_name))
    rels = etree.fromstring(archive.read(rel_name))
    ns_rel = "http://schemas.openxmlformats.org/package/2006/relationships"
    targets = {rel.get("Id"): rel.get("Target") for rel in rels.findall(f"{{{ns_rel}}}Relationship") if rel.get("Type", "").endswith("/image")}
    hashes = set()
    for node in root.iter():
        rid = node.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}embed")
        if not rid:
            continue
        if rid not in targets:
            raise EvidenceError(f"slide{slide_number} 图片关系 {rid} 悬空")
        target = targets[rid].replace("\\", "/")
        media = "ppt/" + target[3:] if target.startswith("../") else str(PurePosixPath("ppt/slides") / target)
        media = str(PurePosixPath(media))
        if media not in archive.namelist() or not archive.read(media):
            raise EvidenceError(f"slide{slide_number} 图片目标不存在：{media}")
        hashes.add(hashlib.sha256(archive.read(media)).hexdigest())
    return hashes


def _check_ooxml(deck_path: Path, snapshot, master: Path, expected_slides: int) -> None:
    baseline = verify_master(snapshot, master)
    with ZipFile(master) as source, ZipFile(deck_path) as output:
        for part in baseline["required_parts"]:
            if part not in output.namelist():
                raise EvidenceError(f"输出缺母版/主题部件：{part}")
            # python-pptx may normalize XML declarations/attribute order on save;
            # compare canonical XML semantics while requiring the source file's
            # overall SHA256 to remain exactly equal to the approved baseline.
            source_part = etree.tostring(etree.fromstring(source.read(part)), method="c14n")
            output_part = etree.tostring(etree.fromstring(output.read(part)), method="c14n")
            if source_part != output_part:
                raise EvidenceError(f"母版/主题部件被改变：{part}")
        required_images = set(baseline["cover_image_sha256"])
        first = _zip_image_hashes(output, 1)
        last = _zip_image_hashes(output, expected_slides)
        if not required_images <= first:
            raise EvidenceError("封面缺 INESA 图片或背景关系")
        if not required_images <= last:
            raise EvidenceError("封底缺 INESA 图片或背景关系")
        # Validate every slide image embed, including evidence screenshots.
        for number in range(1, expected_slides + 1):
            _zip_image_hashes(output, number)


def _pdf_pages_text(pdf_path: Path, expected: list[str]) -> None:
    pdfinfo, pdftotext = shutil.which("pdfinfo"), shutil.which("pdftotext")
    if not pdfinfo or not pdftotext:
        raise EvidenceError("提供 PDF 时必须有 pdfinfo 与 pdftotext，不能跳过 PDF QA")
    info = subprocess.run([pdfinfo, str(pdf_path)], check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if info.returncode:
        raise EvidenceError(f"pdfinfo 失败：{info.stderr.strip()}")
    match = re.search(r"^Pages:\s+(\d+)", info.stdout, re.MULTILINE)
    if not match or int(match.group(1)) != len(expected):
        raise EvidenceError(f"PDF 页数不符：{match.group(1) if match else '未知'} != {len(expected)}")
    for number, title in enumerate(expected, 1):
        result = subprocess.run([pdftotext, "-f", str(number), "-l", str(number), "-layout", str(pdf_path), "-"], check=False, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise EvidenceError(f"pdftotext 第 {number} 页失败：{result.stderr.strip()}")
        def normalize(value):
            return re.sub(r"\s+", "", value)
        if normalize(title) not in normalize(result.stdout):
            raise EvidenceError(f"PDF 第 {number} 页缺标题文本：{title}")
        for token in PLACEHOLDERS:
            if token.lower() in result.stdout.lower():
                raise EvidenceError(f"PDF 第 {number} 页含占位符/母版残留：{token}")


def _check_relative_links(docs_dir: Path, package_root: Path | None = None) -> None:
    root = (package_root or docs_dir.parent).resolve()
    files = sorted(docs_dir.glob("*.md"))
    if len(files) != len(FILENAMES):
        raise EvidenceError(f"路演文档数量不符：{len(files)} != {len(FILENAMES)}")
    link_re = re.compile(r"(?<!!)\[[^\]]*\]\(([^)]+)\)|!\[[^\]]*\]\(([^)]+)\)")
    for path in files:
        text = path.read_text(encoding="utf-8")
        for match in link_re.finditer(text):
            target = (match.group(1) or match.group(2)).strip().split()[0].strip("<>")
            if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target) or Path(target).is_absolute() or target.startswith(("\\", "/")):
                raise EvidenceError(f"{path.name} 含非相对链接：{target}")
            target = unquote(target.split("#", 1)[0])
            resolved = (path.parent / target).resolve()
            if not resolved.is_relative_to(root):
                raise EvidenceError(f"{path.name} 相对链接越界：{target}")
            if not resolved.exists():
                raise EvidenceError(f"{path.name} 相对链接不存在：{target}")


def verify_deck(
    deck_path: Path,
    snapshot_path: Path = SNAPSHOT,
    *,
    kind: str = "main",
    pdf_path: Path | None = None,
    require_pdf: bool = False,
    docs_dir: Path | None = None,
    package_dir: Path | None = None,
    allow_test_fixture: bool = False,
    master: Path = MASTER,
) -> QAReport:
    report = QAReport()
    try:
        snapshot = load_snapshot(snapshot_path, allow_test_fixture=allow_test_fixture)
    except Exception as exc:  # noqa: BLE001 - fail-closed：任何错误都记为未通过，不冒充成功
        report.record("evidence snapshot + claims", False, str(exc))
        return report
    report.record("evidence snapshot + claims", True)
    if kind not in {"main", "appendix"}:
        report.record("deck kind", False, kind)
        return report
    order = MAIN_ORDER if kind == "main" else APPENDIX_ORDER
    titles = _expected_titles(snapshot, kind)
    try:
        prs = Presentation(str(deck_path))
    except Exception as exc:  # noqa: BLE001 - fail-closed：任何错误都记为未通过，不冒充成功
        report.record("PPTX opens", False, str(exc))
        return report
    report.record("PPTX opens", True)
    report.run("page count/order/placeholders/bounds", lambda: _check_order_and_text(prs, snapshot, kind))
    report.run("font sizes", lambda: _check_fonts(prs, kind))
    report.run("speaker notes vs scripts", lambda: _check_notes(prs, snapshot, kind))
    report.run("current/dependency/planned labels", lambda: _check_states(prs, snapshot, kind))
    report.run("master hash/theme/INESA relationships", lambda: _check_ooxml(deck_path, snapshot, master, len(order)))
    if pdf_path is not None:
        report.run("PDF pages and per-page text", lambda: _pdf_pages_text(pdf_path, [titles[sid] for sid in order]))
    elif require_pdf:
        report.record("PDF pages and per-page text", False, "缺少 PDF；冻结交付不允许跳过")
    if docs_dir is not None:
        report.run("relative Markdown links", lambda: _check_relative_links(docs_dir, package_dir))
    if package_dir is not None:
        report.run("manifest/SHA256/whitelist package", lambda: verify_package(package_dir, allow_test_fixture=allow_test_fixture).raise_if_failed())
    return report


def _parse_sha256sums(path: Path) -> dict[str, str]:
    result = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        if not match:
            raise EvidenceError(f"SHA256SUMS 行格式错误：{line!r}")
        digest, relative = match.groups()
        if relative in result:
            raise EvidenceError(f"SHA256SUMS 路径重复：{relative}")
        result[relative] = digest
    return result


def verify_package(package_dir: Path, *, allow_test_fixture: bool = False) -> QAReport:
    report = QAReport()
    try:
        package_dir = package_dir.resolve()
        if not package_dir.is_dir():
            raise EvidenceError("冻结包目录不存在")
        files = sorted(path for path in package_dir.rglob("*") if path.is_file())
        relative = {path.relative_to(package_dir).as_posix() for path in files}
        relative.discard(PACKAGE_ARCHIVE)
        forbidden = [name for name in relative if (not allow_test_fixture and "test-fixture" in name.lower()) or "/tests/" in f"/{name}/" or name.endswith((".tmp", ".py", ".pyc"))]
        if forbidden:
            raise EvidenceError(f"测试、脚本或临时文件不得进入交付包：{forbidden}")
        payload = relative - {"manifest.json", "SHA256SUMS"}
        allowed_assets = {
            name
            for name in payload
            if ASSET_RE.fullmatch(name) or PREVIEW_RE.fullmatch(name) or MATERIAL_RE.fullmatch(name) or CASE_EVIDENCE_RE.fullmatch(name)
        }
        expected = REQUIRED_PAYLOAD | allowed_assets | (payload & OPTIONAL_PAYLOAD)
        if payload != expected:
            raise EvidenceError(f"白名单不符，缺 {sorted(expected - payload)}，多 {sorted(payload - expected)}")
        if not allowed_assets:
            raise EvidenceError("冻结包缺内容寻址截图")
        manifest = json.loads((package_dir / "manifest.json").read_text(encoding="utf-8"))
        snapshot = json.loads((package_dir / "04-证据/evidence_snapshot.json").read_text(encoding="utf-8"))
        if allow_test_fixture:
            if not snapshot.get("test_fixture") or snapshot.get("data_classification") != "TEST_FIXTURE_NOT_FOR_DELIVERY" or "test-fixture" not in package_dir.name.lower():
                raise EvidenceError("自测封包必须使用明确 fixture 快照且目录名含 test-fixture")
        elif snapshot.get("test_fixture") or snapshot.get("data_classification") != "OFFLINE_VERIFIED":
            raise EvidenceError("测试夹具不得封入正式交付包")
        if manifest.get("evidence_id") != snapshot.get("evidence_id"):
            raise EvidenceError("manifest 与 snapshot evidence_id 不一致")
        entries = manifest.get("files")
        if not isinstance(entries, list):
            raise EvidenceError("manifest.files 缺失")
        manifest_map = {entry.get("path"): entry for entry in entries if isinstance(entry, dict)}
        if set(manifest_map) != payload or len(entries) != len(payload):
            raise EvidenceError("manifest 文件清单与白名单负载不一致")
        for name in sorted(payload):
            entry = manifest_map[name]
            path = package_dir / name
            if entry.get("sha256") != sha256_file(path) or entry.get("size") != path.stat().st_size:
                raise EvidenceError(f"manifest hash/size 不一致：{name}")
        sums = _parse_sha256sums(package_dir / "SHA256SUMS")
        if set(sums) != payload | {"manifest.json"}:
            raise EvidenceError("SHA256SUMS 必须覆盖全部负载和 manifest，且不包含自身")
        for name, digest in sums.items():
            if sha256_file(package_dir / name) != digest:
                raise EvidenceError(f"SHA256SUMS 校验失败：{name}")
        _check_relative_links(package_dir / "01-路演文档", package_dir)
    except Exception as exc:  # noqa: BLE001 - fail-closed：任何错误都记为未通过，不冒充成功
        report.record("frozen package", False, str(exc))
        return report
    report.record("frozen package", True)
    return report


def _print(report: QAReport) -> None:
    for item in report.checks:
        suffix = f" — {item['detail']}" if item["detail"] else ""
        print(f"{item['status']} {item['name']}{suffix}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--deck", type=Path)
    parser.add_argument("--snapshot", type=Path, default=SNAPSHOT)
    parser.add_argument("--kind", choices=("main", "appendix"), default="main")
    parser.add_argument("--pdf", type=Path)
    parser.add_argument("--require-pdf", action="store_true")
    parser.add_argument("--docs-dir", type=Path)
    parser.add_argument("--package-dir", type=Path)
    parser.add_argument("--allow-test-fixture", action="store_true")
    args = parser.parse_args(argv)
    deck = args.deck or (MAIN_DECK if args.kind == "main" else APPENDIX_DECK)
    report = verify_deck(
        deck, args.snapshot, kind=args.kind, pdf_path=args.pdf,
        require_pdf=args.require_pdf, docs_dir=args.docs_dir,
        package_dir=args.package_dir, allow_test_fixture=args.allow_test_fixture,
    )
    _print(report)
    return 0 if report.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
