"""
Test suite for the expense tracker pipeline.

Covers the three layers independently (parser, categorizer) plus an
integration test through real OCR on synthetic screenshots, so a failure
points at exactly which stage broke — same "debuggability" principle
applied to tests as to logging.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.categorizer import categorize
from app.parser import parse_transaction


# --- Parser unit tests (no OCR involved — pure regex/logic) ---

def test_parse_amount_with_rupee_symbol():
    text = "Payment successful\n₹450.00\nPaid to Swiggy"
    result = parse_transaction(text)
    assert result.amount == 450.0


def test_parse_amount_with_rs_prefix():
    text = "Rs. 235.00\nPaid to Uber India"
    result = parse_transaction(text)
    assert result.amount == 235.0


def test_parse_amount_tolerates_ocr_symbol_misread():
    # Tesseract commonly misreads ₹ as ~ or = on screenshot fonts
    text = "~450.00\nPaid to Swiggy"
    result = parse_transaction(text)
    assert result.amount == 450.0


def test_parse_merchant_from_paid_to_phrase():
    text = "₹100.00\nPaid to Amazon Pay\nSuccess"
    result = parse_transaction(text)
    assert result.merchant == "Amazon Pay"


def test_parse_handles_garbage_text_gracefully():
    text = "asdkjh aslkdj 88 random"
    result = parse_transaction(text)
    # Should not crash; should not be high-confidence (no amount/merchant signal found)
    assert result.confidence <= 0.5
    assert result.amount is None


def test_parse_empty_string_does_not_crash():
    result = parse_transaction("")
    assert result.amount is None
    assert result.merchant is None
    assert result.confidence == 0.1


def test_parse_rejects_unreasonable_amounts():
    # OCR garbage sometimes produces huge numbers; sanity bound should reject
    text = "₹99999999999.00\nPaid to Test"
    result = parse_transaction(text)
    assert result.amount is None  # exceeds 10,000,000 sanity bound


# --- Categorizer unit tests ---

def test_categorize_food_merchant():
    assert categorize("Swiggy", "") == "Food & Dining"


def test_categorize_transport_merchant():
    assert categorize("Uber India", "") == "Transport"


def test_categorize_unknown_merchant_falls_back_to_other():
    assert categorize("Completely Unrelated Term Zzqx", "no keywords here") == "Other"


def test_categorize_uses_full_text_when_merchant_unclear():
    assert categorize(None, "paid for netflix subscription") == "Entertainment"


def test_categorize_case_insensitive():
    assert categorize("SWIGGY INSTAMART", "") == "Groceries"  # instamart keyword wins via merchant match


# --- Integration test: real OCR through the full pipeline ---

def test_full_pipeline_on_synthetic_gpay_screenshot():
    from app.ocr import extract_text_from_image

    sample_path = Path(__file__).parent / "sample_gpay_screenshot.png"
    if not sample_path.exists():
        import pytest
        pytest.skip("synthetic sample not generated")

    raw_bytes = sample_path.read_bytes()
    text = extract_text_from_image(raw_bytes)
    result = parse_transaction(text)
    category = categorize(result.merchant, text)

    assert result.amount == 450.0
    assert result.merchant == "Swiggy"
    assert category == "Food & Dining"
    assert result.confidence >= 0.5


def test_ocr_raises_clean_error_on_invalid_image():
    from app.ocr import OCRError, extract_text_from_image
    import pytest

    with pytest.raises(OCRError):
        extract_text_from_image(b"this is not an image")


if __name__ == "__main__":
    import pytest
    raise SystemExit(pytest.main([__file__, "-v"]))
