"""Shared constants and helpers for the synthetic dataset generators.

Everything here is fictional demonstration data. Names, addresses and tax
identifiers are invented, and tax identifiers contain DEMO so they cannot be
mistaken for real registrations.
"""
from __future__ import annotations

import json
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SAMPLE_DIR = ROOT / "sample_data"
CANONICAL_DIR = SAMPLE_DIR / "canonical"
SEED_PDF_DIR = SAMPLE_DIR / "invoices" / "seed"
DEMO_PDF_DIR = SAMPLE_DIR / "invoices" / "demo"

RANDOM_SEED = 20261106
# Fixed so that regenerating the dataset never changes it.
ANCHOR_DATE = date(2026, 11, 2)

BUYER = {
    "name": "Larkspur Retail Private Limited",
    "tax_id": "29DEMOB0000B1Z4",
    "address": ["Larkspur House, 14 Residency Road", "Bengaluru, Karnataka 560025", "India"],
    "state_code": "29",
}


def money(value) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def write_json(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))
