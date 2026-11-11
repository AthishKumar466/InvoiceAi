"""Tesseract OCR for image-only PDFs."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pymupdf
import pytesseract
from PIL import Image, ImageOps

from ..config import get_settings
from .document import DocumentContent, Word

# 200 DPI reads the sample scans as well as 300 did (one tax ID better) for 40% less
# Tesseract work, which matters on a free instance's small CPU share.
OCR_DPI = 200


class OcrUnavailable(RuntimeError):
    pass


def tesseract_available() -> bool:
    return get_settings().tesseract_path is not None


def _configure() -> None:
    path = get_settings().tesseract_path
    if path is None:
        raise OcrUnavailable("Tesseract is not installed on this server.")
    pytesseract.pytesseract.tesseract_cmd = path
    # The conda build keeps its language data beside the binary.
    tessdata = Path(path).resolve().parents[1] / "share" / "tessdata"
    if tessdata.exists():
        os.environ.setdefault("TESSDATA_PREFIX", str(tessdata))


def _skew_angle(image: Image.Image) -> float:
    """Finds the rotation that makes text rows sharpest. Scanned pages are rarely
    square, and even half a degree drifts a line by several points across a page."""
    small = image.convert("L")
    small.thumbnail((700, 700))
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-2.0, 2.01, 0.1):
        rotated = small.rotate(float(angle), resample=Image.BILINEAR, fillcolor=255)
        ink = 255.0 - np.asarray(rotated, dtype=np.float32)
        score = float(np.var(ink.sum(axis=1)))
        if score > best_score:
            best_angle, best_score = float(angle), score
    return best_angle


def ocr_document(document: pymupdf.Document) -> DocumentContent:
    _configure()
    words: list[Word] = []
    sizes: list[tuple[float, float]] = []
    confidences: list[float] = []
    scale = 72 / OCR_DPI
    for index, page in enumerate(document):
        sizes.append((page.rect.width, page.rect.height))
        pixmap = page.get_pixmap(dpi=OCR_DPI, colorspace=pymupdf.csGRAY, alpha=False)
        image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
        angle = _skew_angle(image)
        if abs(angle) >= 0.05:
            image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
        image = ImageOps.autocontrast(image, cutoff=1)
        data = pytesseract.image_to_data(
            # Sparse-text mode: layout is rebuilt from word positions, so reading order
            # does not matter, and column-based modes tangle side-by-side blocks.
            image, config="--oem 1 --psm 11 -c preserve_interword_spaces=1",
            output_type=pytesseract.Output.DICT,
        )
        for i, text in enumerate(data["text"]):
            confidence = float(data["conf"][i])
            if not text.strip() or confidence < 0:
                continue
            left, top = data["left"][i] * scale, data["top"][i] * scale
            width, height = data["width"][i] * scale, data["height"][i] * scale
            words.append(Word(text, left, top, left + width, top + height, index, confidence))
            confidences.append(confidence)
    mean = round(sum(confidences) / len(confidences), 1) if confidences else 0.0
    return DocumentContent(document.page_count, sizes, words, method="ocr", ocr_confidence=mean)
