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
    """Якоря входа/выхода должны совпадать с точками штрихов."""
    for ch, forms in lib.forms.items():
        for f in forms:
            d_entry = min(
                math.dist(f.entry, s["p"][0]) for s in f.strokes
            )
            d_exit = min(
                min(math.dist(f.exit, s["p"][0]), math.dist(f.exit, s["p"][-1]))
                for s in f.strokes
            )
            assert d_entry < 0.08, f"{ch}: вход не на штрихе ({d_entry:.3f})"
            assert d_exit < 0.08, f"{ch}: выход не на штрихе ({d_exit:.3f})"


def test_advances_positive(lib):
    for ch in REQUIRED:
        if ch == " ":
            continue
        assert lib.adv_of(ch) > 0.1


def test_lowercase_not_bold_for_yo(lib):
    """«Ё» не должна быть жирнее «Е» — тот же набор штрихов + точки."""
    e = lib.forms_for("Е")[0]
    yo = lib.forms_for("Ё")[0]
    main_e = [s for s in e.strokes if s["k"] == "main"]
    main_yo = [s for s in yo.strokes if s["k"] == "main"]
    assert len(main_yo) == len(main_e)
    # у Ё ровно два дополнительных штриха-точки
    extras = [s for s in yo.strokes if s["k"] == "dot"]
    assert len(extras) == 2
