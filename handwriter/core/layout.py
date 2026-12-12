"""Text layout: paragraphs -> pages of placed lines of words.

The layout measures words using the glyph library's nominal advances and
greedy whole-word wrapping.  Lines never exceed the right page edge; a word is
never broken apart.  Alignment is computed against the physical sheet
(using the application's own margins).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import List, Optional

from .config import HandwritingSettings
from .document import ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT, DocText
from .glyphlib import GlyphLibrary


@dataclass
class Word:
    text: str
    x: float          # left edge on the line, mm (relative to page)
    width: float      # nominal width, mm
    squeeze: float = 1.0   # horizontal compression for overlong words
    arc: float = 0.0       # gentle bow height for long words, mm


@dataclass
class Line:
    words: List[Word]
    y: float            # baseline start (left end), mm from page top
    align: str
    width: float        # nominal text width of the line, mm
    page_index: int


@dataclass
class Page:
    index: int
    lines: List[Line] = field(default_factory=list)


@dataclass
class LayoutResult:
    pages: List[Page]
    line_count: int
    word_count: int


class LayoutEngine:
    def __init__(self, lib: GlyphLibrary, settings: HandwritingSettings) -> None:
        self.lib = lib
        self.s = settings

    # -- measurement -------------------------------------------------------
    def word_width(self, word: str) -> float:
        xh = self.s.x_height_mm
        w = 0.0
        prev_ch = ""
        for ch in word:
            adv = self.lib.adv_of(ch) * xh
            # connected letters are a bit tighter than their nominal advance
            if prev_ch and prev_ch.isalpha() and ch.isalpha():
                adv *= 0.95
            w += adv
            prev_ch = ch
        return w

    def space_width(self) -> float:
        return self.lib.space_adv * self.s.x_height_mm * self.lib.ADV_SCALE

    # -- layout ------------------------------------------------------------
    def layout(self, doc: DocText) -> LayoutResult:
        s = self.s
        avail = s.content_width_mm()
        left = s.margin_left_mm
        right_edge = left + avail
        top = s.margin_top_mm
        bottom = s.page_h_mm - s.margin_bottom_mm
        lh = max(4.0, s.line_height_mm)

        pages: List[Page] = [Page(index=0)]
        page = pages[0]
        y = top + lh * 0.72   # first baseline
        line_no = 0
        word_count = 0

        def new_page():
            nonlocal page, y, line_no
            page = Page(index=len(pages))
            pages.append(page)
            y = top + lh * 0.72
            line_no = 0

        for para in doc.paragraphs:
            if para.page_break_before and (page.lines or len(pages) > 1 or line_no):
                new_page()

            if para.empty:
                y += lh
                if y > bottom:
                    new_page()
                continue

            words = para.text.split()
            word_count += len(words)
            if not words:
                continue

            # greedy whole-word wrap
            lines_words: List[List[str]] = [[]]
            cur_w = 0.0
            space_w = self.space_width()
            for w in words:
                ww = self.word_width(w)
                ww_eff = min(ww, avail)   # a single overlong word is squeezed later
                add = ww_eff if not lines_words[-1] else space_w + ww_eff
                if lines_words[-1] and cur_w + space_w + ww > avail * 0.995:
                    lines_words.append([w])
                    cur_w = ww_eff
                else:
                    lines_words[-1].append(w)
                    cur_w += add

            for lw in lines_words:
                if y > bottom:
                    new_page()

                widths = [self.word_width(w) for w in lw]
                total = sum(widths) + space_w * (len(lw) - 1)

                # squeeze/arc for words that alone exceed the printable width
                squeeze = 1.0
                arc = 0.0
                if len(lw) == 1 and total > avail:
                    squeeze = max(0.80, avail / total)
                    total = avail
                    arc = min(1.6, (1.0 - squeeze) * 12.0)

                if para.align == ALIGN_CENTER:
                    x0 = left + max(0.0, (avail - total) / 2.0)
                elif para.align == ALIGN_RIGHT:
                    x0 = left + max(0.0, avail - total)
                else:
                    x0 = left

                placed: List[Word] = []
                x = x0
                for w, ww in zip(lw, widths):
                    ww_s = ww * squeeze
                    placed.append(Word(text=w, x=x, width=ww_s, squeeze=squeeze, arc=arc))
                    x += ww_s + space_w

                page.lines.append(Line(words=placed, y=y, align=para.align,
                                       width=total, page_index=page.index))
                line_no += 1
                y += lh

        # drop a trailing empty page
        if len(pages) > 1 and not pages[-1].lines:
            pages.pop()

        line_count = sum(len(p.lines) for p in pages)
        return LayoutResult(pages=pages, line_count=line_count, word_count=word_count)
