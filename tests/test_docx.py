"""Tests for the .docx reader."""

import os

import pytest

from handwriter.core.docx_reader import DocxError, load_docx
from handwriter.core.document import ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT


@pytest.fixture
def make_docx(tmp_path):
    def _make(paragraphs):
        import docx
        from docx.enum.text import WD_ALIGN_PARAGRAPH

        document = docx.Document()
        for text, align, page_break in paragraphs:
            p = document.add_paragraph()
            if align == ALIGN_CENTER:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            elif align == ALIGN_RIGHT:
                p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
            p.add_run(text)
            if page_break:
                from docx.oxml.ns import qn
                run = p.add_run()
                br = run._r.makeelement(qn("w:br"), {qn("w:type"): "page"})
                run._r.append(br)
        path = tmp_path / "test.docx"
        document.save(str(path))
        return str(path)

    return _make


def test_read_text_and_alignment(make_docx):
    path = make_docx([
        ("просто текст", ALIGN_LEFT, False),
        ("по центру", ALIGN_CENTER, False),
        ("вправо", ALIGN_RIGHT, False),
    ])
    doc = load_docx(path)
    assert doc.paragraphs[0].text == "просто текст"
    assert doc.paragraphs[0].align == ALIGN_LEFT
    assert doc.paragraphs[1].align == ALIGN_CENTER
    assert doc.paragraphs[2].align == ALIGN_RIGHT


def test_page_break_splits(make_docx):
    path = make_docx([
        ("до разрыва", ALIGN_LEFT, True),
        ("после разрыва", ALIGN_LEFT, False),
    ])
    doc = load_docx(path)
    texts = [p.text for p in doc.paragraphs]
    assert "до разрыва" in texts
    assert "после разрыва" in texts
    idx = texts.index("после разрыва")
    assert doc.paragraphs[idx].page_break_before
    # и разрыв действительно делает вторую страницу
    from handwriter.core.config import HandwritingSettings
    from handwriter.core.glyphlib import get_library
    from handwriter.core.layout import LayoutEngine
    res = LayoutEngine(get_library(), HandwritingSettings()).layout(doc)
    assert len(res.pages) == 2


def test_missing_file():
    with pytest.raises(DocxError):
        load_docx("/nonexistent/file.docx")


def test_not_a_docx(tmp_path):
    bad = tmp_path / "bad.docx"
    bad.write_text("это не документ")
    with pytest.raises(DocxError):
        load_docx(str(bad))
