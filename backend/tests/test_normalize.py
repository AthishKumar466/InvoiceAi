from datetime import date
from decimal import Decimal

import pytest

from app.extraction.normalize import (
    fold_ocr_confusions,
    last_amount,
    normalize_identifier,
    normalize_vendor_name,
    parse_amount,
    parse_date,
)


@pytest.mark.parametrize("text,expected", [
    ("1,23,456.78", "123456.78"),      # Indian grouping
    ("1,234.56", "1234.56"),           # Western
    ("1.234,56", "1234.56"),           # European
    ("12.990,00 EUR", "12990.00"),
    ("0,00 EUR", "0.00"),
    ("Rs. 1,28,502.00", "128502.00"),
    ("INR 945,799.50", "945799.50"),
    ("$20,700.00", "20700.00"),
    ("1.234.567", "1234567"),
    ("(500.00)", "-500.00"),
    ("1000", "1000"),
    ("0", "0"),
])
def test_parse_amount(text, expected):
    assert parse_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text", ["", "N/A", "abc", "12a", None, "INR"])
def test_parse_amount_refuses_to_guess(text):
    assert parse_amount(text) is None


@pytest.mark.parametrize("text,expected", [
    ("IGST @ 18%  24,570.00", "24570.00"),
    ("GST (18%)  INR 144,274.50", "144274.50"),
    ("VAT 0% (reverse charge)  0,00 EUR", "0.00"),
    ("Tax  $0.00", "0.00"),
    ("Grand Total (INR)  1,61,070.00", "161070.00"),
])
def test_last_amount_reads_the_value_not_the_rate(text, expected):
    assert last_amount(text) == Decimal(expected)


@pytest.mark.parametrize("text,expected,ambiguous", [
    ("2026-10-28", date(2026, 10, 28), False),
    ("28/10/2026", date(2026, 10, 28), False),
    ("27-Oct-2026", date(2026, 10, 27), False),
    ("October 29, 2026", date(2026, 10, 29), False),
    ("21 Jul 2026", date(2026, 7, 21), False),
    ("12.10.2026", date(2026, 10, 12), False),
    ("02/03/2026", date(2026, 3, 2), True),
    ("05/05/2026", date(2026, 5, 5), False),
])
def test_parse_date(text, expected, ambiguous):
    assert parse_date(text) == (expected, ambiguous)


def test_parse_date_honours_month_first_for_us_invoices():
    assert parse_date("10/31/2026", "mdy") == (date(2026, 10, 31), False)
    assert parse_date("06/10/2026", "mdy") == (date(2026, 6, 10), True)


def test_parse_date_rejects_impossible_dates():
    assert parse_date("31/02/2026")[0] is None
    assert parse_date("not a date")[0] is None


def test_identifiers_compare_on_letters_and_digits():
    assert normalize_identifier("PO-2026/0201") == normalize_identifier("po 2026 0201")


def test_vendor_names_ignore_legal_suffixes():
    assert normalize_vendor_name("Brightline Office Supplies Pvt. Ltd.") == "brightline office supplies"
    assert normalize_vendor_name("Saffron Freight & Logistics LLP") == "saffron freight and logistics"
    assert normalize_vendor_name("Alpenwerk Industrial Tools GmbH") == "alpenwerk industrial tools"


def test_ocr_folding_only_maps_confusable_characters():
    assert fold_ocr_confusions("PO2O260201") == fold_ocr_confusions("PO20260201")
