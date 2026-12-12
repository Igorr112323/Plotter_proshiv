"""Layout tests: wrapping, alignment, page breaks."""

from handwriter.core.config import HandwritingSettings
from handwriter.core.document import ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT, DocText, Paragraph
from handwriter.core.glyphlib import get_library
from handwriter.core.layout import LayoutEngine


def make_engine(**kw):
    s = HandwritingSettings(**kw)
    return LayoutEngine(get_library(), s), s


def test_words_never_broken():
    eng, s = make_engine()
    long_word = "супердлинноеслово"
    doc = DocText(paragraphs=[Paragraph(text=long_word)])
    res = eng.layout(doc)
    words = [w.text for p in res.pages for l in p.lines for w in l.words]
    assert long_word in words


def test_line_within_right_edge():
    eng, s = make_engine()
    text = ("слово " * 40).strip()
    doc = DocText(paragraphs=[Paragraph(text=text)])
    res = eng.layout(doc)
    right_limit = s.margin_left_mm + s.content_width_mm() + 0.001
    for p in res.pages:
        for l in p.lines:
            for w in l.words:
                assert w.x + w.width <= right_limit + 0.75, (
                    f"слово выходит за правый край: {w.text} @ {w.x + w.width}")


def test_center_alignment_centered():
    eng, s = make_engine()
    doc = DocText(paragraphs=[Paragraph(text="просто немного слов", align=ALIGN_CENTER)])
    res = eng.layout(doc)
    line = res.pages[0].lines[0]
    left_gap = line.words[0].x - s.margin_left_mm
    right_gap = (s.margin_left_mm + s.content_width_mm()) - (
        line.words[-1].x + line.words[-1].width)
    assert abs(left_gap - right_gap) < 1.0


def test_right_alignment():
    eng, s = make_engine()
    doc = DocText(paragraphs=[Paragraph(text="несколько слов", align=ALIGN_RIGHT)])
    res = eng.layout(doc)
    line = res.pages[0].lines[0]
    right_edge = line.words[-1].x + line.words[-1].width
    limit = s.margin_left_mm + s.content_width_mm()
    assert abs(right_edge - limit) < 1.0


def test_page_break_before():
    eng, s = make_engine()
    doc = DocText(paragraphs=[
        Paragraph(text="первая страница"),
        Paragraph(text="вторая страница", page_break_before=True),
    ])
    res = eng.layout(doc)
    assert len(res.pages) == 2
    assert res.pages[0].lines[0].words[0].text == "первая"
    assert res.pages[1].lines[0].words[0].text == "вторая"


def test_automatic_pagination():
    eng, s = make_engine()
    doc = DocText(paragraphs=[Paragraph(text="строка " * 500)])
    res = eng.layout(doc)
    assert len(res.pages) > 1


def test_empty_paragraph_adds_line_gap():
    eng, s = make_engine()
    doc = DocText(paragraphs=[
        Paragraph(text="до"),
        Paragraph(empty=True),
        Paragraph(text="после"),
    ])
    res = eng.layout(doc)
    lines = res.pages[0].lines
    assert len(lines) == 2
    assert lines[1].y - lines[0].y > s.line_height_mm * 1.5
