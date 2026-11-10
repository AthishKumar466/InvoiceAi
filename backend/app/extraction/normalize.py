"""Parsing and normalising the messy values found on invoices.

Pure functions, used by the local parser, by grounding and by the rules engine.
"""
from __future__ import annotations

import hashlib
import re
from datetime import date
from decimal import Decimal, InvalidOperation

CURRENCY_TOKENS = re.compile(r"(?i)\b(?:rs|inr|usd|eur|gbp|sgd|aed)\b\.?|[₹$€£]")
AMOUNT_TOKEN = re.compile(
    r"(?<![A-Za-z0-9/\-.])\(?-?\d[\d,.\s]*\d\)?(?![A-Za-z0-9/]|-\d)|(?<![A-Za-z0-9/\-.])\d(?![\dA-Za-z/%])"
)
MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}
MONTH_WORD = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
LEGAL_SUFFIXES = {
    "pvt", "private", "ltd", "limited", "llp", "inc", "incorporated", "llc", "gmbh",
    "co", "company", "corp", "corporation", "plc", "the",
}


def parse_amount(text: str | None) -> Decimal | None:
    """Parses 1,23,456.78 and 1,234.56 and 1.234,56 and (500.00), with or without a
    currency marker. Returns None rather than guessing at anything else."""
    if text is None:
        return None
    value = CURRENCY_TOKENS.sub("", str(text)).strip().rstrip(".,:;")
    if not value:
        return None
    negative = value.startswith("(") and value.endswith(")") or value.startswith("-")
    value = value.strip("()-").replace(" ", "")
    if not value or not re.fullmatch(r"[\d.,]+", value):
        return None
    dots, commas = value.count("."), value.count(",")
    if dots and commas:
        if value.rfind(",") > value.rfind("."):
            value = value.replace(".", "").replace(",", ".")
        else:
            value = value.replace(",", "")
    elif commas:
        if commas == 1 and len(value.rsplit(",", 1)[1]) in (1, 2):
            value = value.replace(",", ".")
        else:
            value = value.replace(",", "")
    elif dots > 1:
        value = value.replace(".", "")
    try:
        amount = Decimal(value)
    except InvalidOperation:
        return None
    return -amount if negative else amount


def last_amount(text: str) -> Decimal | None:
    """The last money-like number on a line, which is where totals print their value."""
    matches = [m.group(0) for m in AMOUNT_TOKEN.finditer(text)]
    for candidate in reversed(matches):
        amount = parse_amount(candidate)
        if amount is not None:
            return amount
    return None


def _year(value: str) -> int:
    year = int(value)
    return year + 2000 if year < 100 else year


def _build_date(year: int, month: int, day: int) -> date | None:
    try:
        return date(year, month, day)
    except ValueError:
        return None


def parse_date(text: str | None, prefer: str = "dmy") -> tuple[date | None, bool]:
    """Returns (date, ambiguous). Ambiguous means day and month could be swapped, in
    which case the preferred order is applied and the caller should treat it as
    uncertain."""
    if not text:
        return None, False
    value = text.strip().lower()

    match = re.search(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b", value)
    if match:
        return _build_date(int(match[1]), int(match[2]), int(match[3])), False

    match = re.search(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?[\s\-]+{MONTH_WORD}[\s\-,]+(\d{{2,4}})\b", value)
    if match:
        return _build_date(_year(match[3]), MONTHS[match[2]], int(match[1])), False

    match = re.search(rf"\b{MONTH_WORD}\s+(\d{{1,2}})(?:st|nd|rd|th)?,?\s+(\d{{4}})\b", value)
    if match:
        return _build_date(int(match[3]), MONTHS[match[1]], int(match[2])), False

    match = re.search(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b", value)
    if match:
        return _build_date(_year(match[3]), int(match[2]), int(match[1])), False

    match = re.search(r"\b(\d{1,2})[/\-](\d{1,2})[/\-](\d{2,4})\b", value)
    if match:
        first, second, year = int(match[1]), int(match[2]), _year(match[3])
        if first > 12:
            return _build_date(year, second, first), False
        if second > 12:
            return _build_date(year, first, second), False
        ambiguous = first != second
        if prefer == "mdy":
            return _build_date(year, first, second), ambiguous
        return _build_date(year, second, first), ambiguous
    return None, False


def normalize_identifier(value: str | None) -> str:
    """Invoice numbers, PO numbers and tax IDs compare on letters and digits only."""
    return re.sub(r"[^A-Z0-9]", "", (value or "").upper())


# Characters OCR commonly confuses, folded to one form. Only ever used to find a
# candidate within one vendor's own POs, and such a match is always flagged.
_OCR_FOLD = str.maketrans({"O": "0", "Q": "0", "I": "1", "L": "1", "S": "5", "B": "8", "Z": "2"})


def fold_ocr_confusions(value: str) -> str:
    return value.translate(_OCR_FOLD)


def normalize_vendor_name(name: str | None) -> str:
    """Lowercase, no punctuation, no legal suffix: 'Acme Pvt. Ltd.' becomes 'acme'."""
    cleaned = re.sub(r"&", " and ", (name or "").lower())
    tokens = re.sub(r"[^a-z0-9 ]", " ", cleaned).split()
    kept = [token for token in tokens if token not in LEGAL_SUFFIXES]
    return " ".join(kept or tokens)


def normalize_content(text: str) -> str:
    """Text reduced to letters and digits, for comparing document content."""
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text.lower())).strip()


def content_fingerprint(text: str) -> str:
    return hashlib.sha256(normalize_content(text).encode()).hexdigest()
