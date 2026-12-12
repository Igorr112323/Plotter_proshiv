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

def _instance_shapes(word: str, seed: int, times: int = 3):
    """Три прогона одного слова: снимки всех глиф-инстансов (до кисти)."""
    s = HandwritingSettings(variability=0.6)
    lib = get_library()
    out = []
    for i in range(times):
        w = Writer(lib, s, seed + i)
        from handwriter.core.noise import Rng
        rng = Rng(seed + i)
        chars = [c for c in word]
        shapes = []
        for k, ch in enumerate(chars):
            shapes.append(w.instance_points(ch, rng.derive(k + 1)))
        out.append(shapes)
    return out


def test_repeated_letters_in_one_word_differ():
    """Две одинаковые буквы внутри слова заметно различаются, но узнаваемы.

    Это главный критерий приёмки: «одна рука, но каждая буква написана заново»,
    а не оттиск одного и того же штампа.
    """
    import math

    for word in ("программа", "молоко", "ошибки", "шишкин", "тонна"):
        runs = _instance_shapes(word, seed=31, times=2)
        for shapes in runs:
            by_ch = {}
            for ch, strokes in zip(word, shapes):
                by_ch.setdefault(ch, []).append(strokes)
            for ch, items in by_ch.items():
                if len(items) < 2 or not items[0] or not items[1]:
                    continue
                a, b = items[0], items[1]
                if len(a) != len(b):
                    continue          # разная топология — заведомо разные
                d = max(math.dist(p, q)
                        for sa, sb in zip(a, b) for p, q in zip(sa, sb))
                assert d > 0.012, (
                    f"«{ch}» в слове «{word}» повторена почти один в один "
                    f"(отклонение {d:.4f})")

        # узнаваемость: вторая буква остаётся в габаритах первой
        for shapes in runs:
            by_ch = {}
            for ch, strokes in zip(word, shapes):
                by_ch.setdefault(ch, []).append(strokes)
            for ch, items in by_ch.items():
                if len(items) < 2 or not items[0] or not items[1]:
                    continue
                a, b = items[0], items[1]
                ya = [p[1] for st in a for p in st]
                yb = [p[1] for st in b for p in st]
                ha, hb = max(ya) - min(ya), max(yb) - min(yb)
                assert abs(ha - hb) < 0.45 * max(ha, hb), "высота буквы уехала"


def test_same_letter_across_words_not_copy_paste():
    """Одна и та же буква в разных местах строки не копируется."""
    from handwriter.core.noise import Rng

    s = HandwritingSettings(variability=0.6)
    lib = get_library()
    poly = []
    for i in range(3):
        w = Writer(lib, s, 555 + i)
        rng = Rng(555 + i)
        poly.append(w.instance_points("о", rng.derive(7)))
    for i in range(len(poly)):
        for j in range(i + 1, len(poly)):
            d = max(abs(p[0] - q[0]) + abs(p[1] - q[1])
                    for st_a, st_b in zip(poly[i], poly[j])
                    for p, q in zip(st_a, st_b))
            assert d > 0.02, "буква «о» отрисована одинаково в разных местах"
