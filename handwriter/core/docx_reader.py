"""Reading .docx documents into DocText (paragraphs, alignment, page breaks).

Tables and images are ignored on purpose; margins of the Word file are ignored —
the application places text within its own page settings.
"""

from __future__ import annotations

import os

from .document import ALIGN_CENTER, ALIGN_LEFT, ALIGN_RIGHT, DocText, Paragraph

# Map python-docx alignment enum values to our strings.
_ALIGN_MAP = {
    1: ALIGN_CENTER,   # WD_ALIGN_PARAGRAPH.CENTER
    2: ALIGN_RIGHT,    # WD_ALIGN_PARAGRAPH.RIGHT
    3: ALIGN_LEFT,     # WD_ALIGN_PARAGRAPH.JUSTIFY -> left
    0: ALIGN_LEFT,     # WD_ALIGN_PARAGRAPH.LEFT
    None: ALIGN_LEFT,
}


class DocxError(Exception):
    """User-friendly error for problems with the document."""


def load_docx(path: str) -> DocText:
    try:
        import docx  # python-docx
        from docx.oxml.ns import qn
    except ImportError as exc:  # pragma: no cover
        raise DocxError("Не удалось загрузить модуль чтения документов Word.") from exc

    if not os.path.isfile(path):
        raise DocxError("Файл не найден. Проверьте, что он не был перемещён или удалён.")

    try:
        document = docx.Document(path)
    except Exception as exc:
        raise DocxError(
            "Не удалось открыть файл. Проверьте, что это документ Word в формате .docx."
        ) from exc

    doc = DocText()
    first = True
    pending_break = False

    for para in document.paragraphs:
        align = _ALIGN_MAP.get(para.alignment, ALIGN_LEFT)

        # page-break-before on the paragraph itself
        pPr = para._p.find(qn("w:pPr"))
        break_before = False
        if pPr is not None:
            el = pPr.find(qn("w:pageBreakBefore"))
            if el is not None:
                break_before = True

        # gather text run by run, splitting on explicit page breaks
        chunks: list[tuple[str, bool]] = []  # (text, page_break_before)
        cur = ""
        cur_break = break_before or pending_break
        pending_break = False
        for run in para.runs:
            brk = run._r.findall(qn("w:br"))
            has_page_break = any(
                b.get(qn("w:type")) == "page" for b in brk
            )
            if has_page_break:
                chunks.append((cur, cur_break))
                cur = ""
                cur_break = True
            cur += run.text or ""
        chunks.append((cur, cur_break))

        # a trailing page break hands the flag to the NEXT paragraph
        if chunks and chunks[-1][0].rstrip() == "" and chunks[-1][1]:
            chunks.pop()
            pending_break = True

        for text, pb in chunks:
            if first and not pb:
                pb = False
            first = False
            stripped = text.rstrip()
            if stripped == "":
                doc.paragraphs.append(
                    Paragraph(empty=True, align=align, page_break_before=pb)
                )
            else:
                doc.paragraphs.append(
                    Paragraph(text=stripped, align=align, page_break_before=pb)
                )

    # detect a final rendered page break that some Word versions place in runs
    return doc
