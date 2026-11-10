"""Turns selected invoices into image-only PDFs that look like office scans.

The page is rasterised, slightly rotated, softened and given paper noise, and the
text layer is discarded, so the only way to read it is OCR. Where a scenario needs
an unreadable field, a stain is painted over it before the scan effects.
"""
from __future__ import annotations

import io
import random

import pymupdf
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter

from .common import RANDOM_SEED
from .generate_invoices import build_specs, pdf_path
from .layouts import Spec, render_pdf

SCAN_DPI = 200


def _stain(image: Image.Image, box: tuple[float, float, float, float], rng: random.Random) -> None:
    """Paints an opaque ink smear over a region so no text survives beneath it."""
    draw = ImageDraw.Draw(image)
    x0, y0, x1, y1 = box
    draw.rectangle([x0, y0, x1, y1], fill=(46, 40, 38))
    # Ragged edges, kept tight vertically so the fields above and below stay legible.
    for _ in range(90):
        cx = rng.uniform(x0 - 10, x1 + 10)
        cy = rng.uniform(y0 + 3, y1 - 3)
        radius = rng.uniform(3, 8)
        draw.ellipse([cx - radius, cy - radius, cx + radius, cy + radius], fill=(46, 40, 38))


def scan_pdf(spec: Spec) -> bytes:
    rng = random.Random(f"{RANDOM_SEED}-{spec.key}")
    digital = pymupdf.open(stream=render_pdf(spec), filetype="pdf")
    page = digital[0]
    zoom = SCAN_DPI / 72
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    image = Image.frombytes("RGB", (pixmap.width, pixmap.height), pixmap.samples)

    if spec.obscure_number and spec.number:
        for rect in page.search_for(spec.number):
            _stain(image, (rect.x0 * zoom - 8, rect.y0 * zoom - 5,
                           rect.x1 * zoom + 8, rect.y1 * zoom + 5), rng)

    image = image.convert("L")
    image = image.rotate(rng.uniform(-0.7, 0.7), resample=Image.BICUBIC, fillcolor=250)
    image = image.filter(ImageFilter.GaussianBlur(0.45))
    image = ImageEnhance.Contrast(image).enhance(0.92)
    noise = Image.frombytes("L", image.size, rng.randbytes(image.size[0] * image.size[1]))
    noise = noise.point(lambda value: 255 - value // 14)
    image = ImageChops.multiply(image, noise)

    encoded = io.BytesIO()
    image.save(encoded, format="JPEG", quality=72)
    output = pymupdf.open()
    new_page = output.new_page(width=page.rect.width, height=page.rect.height)
    new_page.insert_image(new_page.rect, stream=encoded.getvalue())
    output.set_metadata({"title": "Scanned document", "producer": "InvoiceAI synthetic dataset"})
    data = output.tobytes(garbage=3, deflate=True, no_new_id=True)
    output.close()
    digital.close()
    return data


def main() -> None:
    specs = [spec for spec in build_specs() if spec.scanned]
    for spec in specs:
        pdf_path(spec).write_bytes(scan_pdf(spec))
        print(f"scanned: {pdf_path(spec).name}")


if __name__ == "__main__":
    main()
