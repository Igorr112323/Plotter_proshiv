"""Paragraph text model shared by the .docx reader and the plain text input."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List

ALIGN_LEFT = "left"
ALIGN_CENTER = "center"
ALIGN_RIGHT = "right"


@dataclass
class Paragraph:
    text: str = ""
    align: str = ALIGN_LEFT
    page_break_before: bool = False
    empty: bool = False


@dataclass
class DocText:
    paragraphs: List[Paragraph] = field(default_factory=list)

    @staticmethod
    def from_plain(text: str, align: str = ALIGN_LEFT) -> "DocText":
        """Build a DocText from manually typed text (blank lines separate)."""
        paras: List[Paragraph] = []
        for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
            if raw.strip() == "":
                paras.append(Paragraph(empty=True))
            else:
                paras.append(Paragraph(text=raw.rstrip(), align=align))
        return DocText(paragraphs=paras)

    @property
    def is_empty(self) -> bool:
        return not any(p.text.strip() for p in self.paragraphs)
