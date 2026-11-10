"""Reads a PDF into positioned words, from its text layer or from OCR."""
from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

# A wider gap than this between two words means they belong to different columns.
CELL_GAP_POINTS = 9.0
LINE_TOLERANCE_POINTS = 3.2


class PdfValidationError(ValueError):
    """A file that cannot be accepted. The message is safe to show to the user."""


@dataclass
class Word:
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    page: int
    confidence: float | None = None

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def y_mid(self) -> float:
        return (self.y0 + self.y1) / 2


@dataclass
class Cell:
    """A run of words on one line with no large gap: usually one table cell or label."""

    words: list[Word]

    @property
    def text(self) -> str:
        return " ".join(word.text for word in self.words)

    @property
    def x0(self) -> float:
        return self.words[0].x0

    @property
    def x1(self) -> float:
        return self.words[-1].x1

    @property
    def y0(self) -> float:
        return min(word.y0 for word in self.words)

    @property
    def y1(self) -> float:
        return max(word.y1 for word in self.words)

    @property
    def height(self) -> float:
        return max(word.height for word in self.words)

    @property
    def page(self) -> int:
        return self.words[0].page


@dataclass
class TextLine:
    cells: list[Cell]

    @property
    def text(self) -> str:
        return "  ".join(cell.text for cell in self.cells)

    @property
    def page(self) -> int:
        return self.cells[0].page

    @property
    def y0(self) -> float:
        return min(cell.y0 for cell in self.cells)

    @property
    def y1(self) -> float:
        return max(cell.y1 for cell in self.cells)


@dataclass
class DocumentContent:
    page_count: int
    page_sizes: list[tuple[float, float]]
    words: list[Word]
    method: str = "text"
    ocr_confidence: float | None = None
    lines: list[TextLine] = field(default_factory=list)

    def __post_init__(self):
        if not self.lines:
            self.lines = build_lines(self.words)

    @property
    def text(self) -> str:
        return "\n".join(line.text for line in self.lines)


def build_lines(words: list[Word]) -> list[TextLine]:
    """Groups words into visual lines, then splits each line into cells at wide gaps."""
    lines: list[TextLine] = []
    for page in sorted({word.page for word in words}):
        rows: list[list[Word]] = []
        for word in sorted((w for w in words if w.page == page), key=lambda w: (w.y_mid, w.x0)):
            if rows and abs(word.y_mid - _row_mid(rows[-1])) <= LINE_TOLERANCE_POINTS:
                rows[-1].append(word)
            else:
                rows.append([word])
        for row in rows:
            row.sort(key=lambda w: w.x0)
            cells = [[row[0]]]
            for word in row[1:]:
                if word.x0 - cells[-1][-1].x1 > CELL_GAP_POINTS:
                    cells.append([word])
                else:
                    cells[-1].append(word)
            lines.append(TextLine([Cell(group) for group in cells]))
    return lines


def _row_mid(row: list[Word]) -> float:
    return sum(word.y_mid for word in row) / len(row)


def open_pdf(data: bytes, max_pages: int) -> pymupdf.Document:
    """Opens a PDF, refusing anything that is not a usable document."""
    if not data.lstrip()[:5].startswith(b"%PDF-"):
        raise PdfValidationError("This file is not a PDF.")
    try:
        document = pymupdf.open(stream=data, filetype="pdf")
    except Exception as error:
        raise PdfValidationError("This PDF is damaged and could not be opened.") from error
    if document.needs_pass or document.is_encrypted:
        document.close()
        raise PdfValidationError("This PDF is password protected. Please upload an unlocked copy.")
    if document.page_count == 0:
        document.close()
        raise PdfValidationError("This PDF has no pages.")
    if document.page_count > max_pages:
        count = document.page_count
        document.close()
        raise PdfValidationError(f"This PDF has {count} pages. The limit is {max_pages}.")
    return document


def read_text_layer(document: pymupdf.Document) -> DocumentContent:
    words: list[Word] = []
    sizes: list[tuple[float, float]] = []
    for index, page in enumerate(document):
        sizes.append((page.rect.width, page.rect.height))
        for x0, y0, x1, y1, text, *_ in page.get_text("words"):
            if text.strip():
                words.append(Word(text, x0, y0, x1, y1, index))
    return DocumentContent(document.page_count, sizes, words, method="text")


def has_usable_text(content: DocumentContent) -> bool:
    """A real text layer has a reasonable amount of text, including some digits."""
    text = content.text
    letters = sum(char.isalpha() for char in text)
    digits = sum(char.isdigit() for char in text)
    return letters >= 40 and digits >= 5
