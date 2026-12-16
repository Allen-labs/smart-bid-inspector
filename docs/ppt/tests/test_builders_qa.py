from __future__ import annotations

import re

from pptx import Presentation
from pptx.util import Pt
from qa_roadshow import verify_deck


def test_main_and_appendix_structural_qa(built, evidence):
    main = verify_deck(built["main"], evidence["snapshot"], kind="main", allow_test_fixture=True)
    appendix = verify_deck(built["appendix"], evidence["snapshot"], kind="appendix", allow_test_fixture=True)
    assert main.ok, main.checks
    assert appendix.ok, appendix.checks
    assert len(Presentation(str(built["main"])).slides) == 12
    assert len(Presentation(str(built["appendix"])).slides) == 11


def test_notes_equal_per_slide_document(built):
    prs = Presentation(str(built["main"]))
    text = (built["root"] / "test-fixture-docs" / "01-逐页讲稿.md").read_text(encoding="utf-8")
    for index, slide in enumerate(prs.slides, 1):
        sid = f"S{index:02d}"
        match = re.search(rf"<!-- SLIDE {sid} BEGIN -->(.*?)<!-- SLIDE {sid} END -->", text, re.DOTALL)
        assert match
        body = match.group(1)
        note = slide.notes_slide.notes_text_frame.text.strip()
        assert note in body


def test_document_set_complete(built):
    assert len(built["docs"]) == 8
    assert all(path.is_file() and path.stat().st_size > 500 for path in built["docs"])


def test_qa_rejects_small_font(built, evidence, tmp_path):
    prs = Presentation(str(built["main"]))
    changed = False
    for shape in prs.slides[1].shapes:
        if getattr(shape, "has_text_frame", False):
            for para in shape.text_frame.paragraphs:
                for run in para.runs:
                    if run.text.strip():
                        run.font.size = Pt(8)
                        changed = True
                        break
                if changed:
                    break
        if changed:
            break
    path = tmp_path / "test-fixture-small-font.pptx"
    prs.save(path)
    report = verify_deck(path, evidence["snapshot"], allow_test_fixture=True)
    assert not report.ok
    assert any(item["name"] == "font sizes" for item in report.checks if item["status"] == "FAIL")


def test_qa_does_not_skip_required_pdf(built, evidence):
    report = verify_deck(built["main"], evidence["snapshot"], require_pdf=True, allow_test_fixture=True)
    assert not report.ok
    assert any("缺少 PDF" in item["detail"] for item in report.checks)
