"""Build the no-video offline storyboard from the canonical verified screenshots."""

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.shared import Inches, Pt
from roadshow_evidence import REPO, SNAPSHOT, read_json

OUT = REPO / "release" / "2026-12-16" / "06-离线演示" / "慧眼识标-静态故事板.docx"
PAGES = [
    ("overview", "先看重点项目和待办", "首页先给出需要优先处理的项目、待复核线索和运行状态。"),
    ("analysis", "再看主案例结论与证据组", "同一 run 的风险等级、线索数量、关联组和待复核数量。"),
    ("comparison", "对照双方原件", "红虚框标出对应段落，连线标出对齐关系；不以相似度替代人工判断。"),
    ("report", "最后形成可复核报告", "摘要引用按 Finding ID 回到具体线索、原件页码和复核状态。"),
]


def main() -> None:
    snapshot = read_json(SNAPSHOT)
    doc = Document()
    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width, section.page_height = Inches(11.69), Inches(8.27)
    for index, (key, title, caption) in enumerate(PAGES):
        if index:
            doc.add_page_break()
        doc.add_heading(title, level=1)
        doc.add_paragraph(caption)
        doc.add_picture(str(SNAPSHOT.parent / snapshot["screenshots"][key]["path"]), width=Inches(9.8))
        doc.add_paragraph(f"离线静态故事板｜证据编号 {snapshot['evidence_id'][:16]}").runs[0].font.size = Pt(9)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    doc.save(OUT)
    print(OUT)


if __name__ == "__main__":
    main()
