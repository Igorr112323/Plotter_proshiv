"""Glyph library tests."""

import math

import pytest

from handwriter.core.glyphlib import get_library

REQUIRED = (
    "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    "АБВГДЕЁЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯ"
    "abcdefghijklmnopqrstuvwxyz"
    "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    "0123456789"
    ".,:;!?-—()\"'%… №"
)


@pytest.fixture(scope="module")
def lib():
    return get_library()


def test_required_chars_present(lib):
    missing = [ch for ch in REQUIRED if ch not in " " and not lib.has(ch)]
    assert not missing, f"нет глифов: {missing}"


def test_multiple_base_forms_for_letters(lib):
    """Каждая буква кириллицы имеет несколько базовых форм."""
    for ch in "абвгдеёжзийклмнопрстуфхцчшщъыьэюя":
        forms = lib.forms_for(ch)
        assert len(forms) >= 2, f"{ch}: только {len(forms)} форм"


def test_form_anchors_touch_ink(lib):
    """Якоря входа/выхода должны лежать рядом с контуром глифа."""
    for ch, forms in lib.forms.items():
        for f in forms:
            if f.entry is None or f.exit is None:
                continue
            pts = [p for cont in f.outlines for p in cont]
            for s in f.strokes:
                pts.extend(s["p"])
            if not pts:
                continue
            d_entry = min(math.dist(f.entry, p) for p in pts)
            d_exit = min(math.dist(f.exit, p) for p in pts)
            assert d_entry < 0.08, f"{ch}: вход не у контура ({d_entry:.3f})"
            assert d_exit < 0.08, f"{ch}: выход не у контура ({d_exit:.3f})"


def test_advances_positive(lib):
    for ch in REQUIRED:
        if ch == " ":
            continue
        assert lib.adv_of(ch) > 0.1


def test_lowercase_not_bold_for_yo(lib):
    """«Ё» не должна быть жирнее «Е» — та же форма + две точки."""
    e = lib.forms_for("Е")[0]
    yo = lib.forms_for("Ё")[0]
    e_strokes = getattr(e, "strokes", None) or []
    yo_strokes = getattr(yo, "strokes", None) or []
    if e_strokes or yo_strokes:
        # штриховая схема (траектории пера): те же штрихи + две точки сверху
        e_dots = sum(1 for s in e_strokes if s.get("k") == "dot")
        yo_dots = sum(1 for s in yo_strokes if s.get("k") == "dot")
        assert yo_dots >= e_dots + 2, (
            f"у Ё {yo_dots} точек, у Е {e_dots} — ожидались две точки сверху")
    else:
        # у Ё ровно два дополнительных контура-точки поверх формы Е
        assert len(yo.outlines) >= len(e.outlines) + 2, (
            f"у Ё {len(yo.outlines)} контуров, у Е {len(e.outlines)} — "
            "ожидались две точки сверху")
