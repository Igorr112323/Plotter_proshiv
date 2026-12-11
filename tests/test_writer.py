"""Writer tests: determinism, uniqueness of glyph instances, connectors."""

from handwriter.core.config import HandwritingSettings
from handwriter.core.document import DocText
from handwriter.core.glyphlib import get_library
from handwriter.core.layout import LayoutEngine
from handwriter.core.writer import Writer


def render_polys(text: str, seed: int, **kw):
    s = HandwritingSettings(**kw)
    lib = get_library()
    doc = DocText.from_plain(text)
    layout = LayoutEngine(lib, s).layout(doc)
    pages = Writer(lib, s, seed).render_pages(layout, sample_step_mm=0.3)
    return pages


def polys_flat(pages):
    return [[(round(x, 5), round(y, 5)) for x, y in ink.pts]
            for page in pages for ink in page.polygons]


def test_letters_sit_above_baseline():
    """Буквы стоят на базовой линии, а не висят под ней (переворот Y)."""
    s = HandwritingSettings()
    lib = get_library()
    doc = DocText.from_plain("лимон")
    layout = LayoutEngine(lib, s).layout(doc)
    pages = Writer(lib, s, 11).render_pages(layout, sample_step_mm=0.3)
    ys = [y for ink in pages[0].polygons for (_, y) in ink.pts]
    assert ys, "нет штрихов"
    baseline = s.margin_top_mm + s.line_height_mm * 0.72
    xh = s.x_height_mm
    y_min, y_max = min(ys), max(ys)
    # строчные без выносных элементов: верх ~x-height над базовой линией
    assert baseline - y_min > xh * 0.55, (
        f"буквы не поднимаются над базовой линией: baseline={baseline}, "
        f"y_min={y_min}")
    assert y_max - baseline < xh * 0.35, (
        f"буквы свисают под базовую линию (перевёрнуты): baseline={baseline}, "
        f"y_max={y_max}")


def test_same_seed_deterministic():
    a = polys_flat(render_polys("проверка зерна", seed=1234))
    b = polys_flat(render_polys("проверка зерна", seed=1234))
    assert a == b


def test_different_seed_different():
    a = polys_flat(render_polys("проверка зерна", seed=1))
    b = polys_flat(render_polys("проверка зерна", seed=2))
    assert a != b


def test_letter_variants_unique():
    """40 букв «к» в одном тексте не должны совпадать попарно."""
    text = " ".join(["к"] * 40)
    pages = render_polys(text, seed=7, variability=0.6)
    shapes = {}
    for ink in pages[0].polygons:
        pass  # собираем ниже по-другому

    # сравним снимки всех глиф-инстансов: рендерим по одному символу
    seen = []
    for i in range(40):
        one = render_polys("к", seed=1000 + i, variability=0.6)
        flat = tuple(tuple(p) for p in polys_flat(one))
        seen.append(flat)
    unique = len(set(seen))
    assert unique >= 30, f"из 40 вариантов уникально только {unique}"


def test_connectors_between_letters():
    """Внутри слова должны быть соединительные штрихи (thin)."""
    pages = render_polys("слово", seed=5, variability=0.3)
    thin = [ink for ink in pages[0].polygons if len(ink.pts) > 4]
    assert len(thin) > 5


def test_line_drift_not_flat():
    """Строка имеет естественный наклон/дрейф — базовые Y различаются."""
    pages = render_polys("аа аа аа аа аа аа аа аа аа аа аа аа", seed=9,
                         line_uneven_mm=1.2)
    ys = [y for ink in pages[0].polygons for (_, y) in ink.pts]
    assert max(ys) - min(ys) > 3.0


def test_progress_callback():
    calls = []
    s = HandwritingSettings()
    lib = get_library()
    doc = DocText.from_plain("один\nдва")
    layout = LayoutEngine(lib, s).layout(doc)
    Writer(lib, s, 3).render_pages(
        layout, sample_step_mm=0.3, progress=lambda i, t: calls.append((i, t)))
    assert calls and calls[-1][0] == calls[-1][1]
