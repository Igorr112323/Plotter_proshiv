"""Export tests (PNG / PDF) — run offscreen."""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

from handwriter.core.config import HandwritingSettings
from handwriter.core.document import DocText
from handwriter.core.export import export_pdf, export_png
from handwriter.core.glyphlib import get_library
from handwriter.core.layout import LayoutEngine
from handwriter.core.writer import Writer


@pytest.fixture(scope="module")
def pages():
    s = HandwritingSettings()
    lib = get_library()
    doc = DocText.from_plain("страница номер один\nещё немного текста")
    layout = LayoutEngine(lib, s).layout(doc)
    return Writer(lib, s, 42).render_pages(layout, sample_step_mm=0.4), s


def test_png_export(pages, tmp_path):
    ink_pages, s = pages
    paths = export_png(ink_pages, s, str(tmp_path), dpi=200)
    assert len(paths) == len(ink_pages)
    for p in paths:
        assert os.path.getsize(p) > 3000


def test_pdf_export(pages, tmp_path):
    ink_pages, s = pages
    out = str(tmp_path / "out.pdf")
    export_pdf(ink_pages, s, out)
    assert os.path.getsize(out) > 3000
    with open(out, "rb") as f:
        head = f.read(5)
    assert head == b"%PDF-"


def test_png_at_least_200dpi(pages, tmp_path):
    from PIL import Image
    ink_pages, s = pages
    paths = export_png(ink_pages, s, str(tmp_path), dpi=200)
    img = Image.open(paths[0])
    # A4 at 200 dpi = 1654 x 2339
    assert img.size[0] >= 1600 and img.size[1] >= 2300
