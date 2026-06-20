"""
Parsing layer — turns raw OCR text into structured (amount, merchant) data.

This is a rules + regex engine, not an LLM. That's a deliberate trade-off
for the free/local track: UPI screenshots follow a small number of fairly
predictable layouts (GPay, PhonePe, Paytm), so pattern matching gets
reasonable coverage without any API cost. The honest limitation: a new app
layout or a heavily cropped screenshot will degrade accuracy, and that's
exactly the kind of thing a vision-LLM parser (Claude/GPT-4V) would handle
better — noted explicitly as a "what's broken / what I'd improve" item.
"""

import re
from dataclasses import dataclass

# Matches ₹1,234.50 / Rs. 1234 / INR 99 / 1,234.00 -- in rough priority order.
# Tesseract frequently misreads the ₹ glyph as ~, =, or Rs-like artifacts on
# screenshot fonts, so the first pattern tolerates a small set of OCR
# look-alikes rather than requiring an exact ₹ match.
AMOUNT_PATTERNS = [
    r"[₹~≈=]\s?([\d,]+\.\d{2})",            # symbol + decimal amount (most specific, least false-positive-prone)
    r"(?:Rs\.?|INR)\s?([\d,]+\.?\d{0,2})",
    r"(?:Paid|Amount|paid)\s*[:\-]?\s*[₹~]?\s?([\d,]+\.?\d{0,2})",
    r"[₹~≈=]\s?([\d,]+)",                    # symbol + whole-number amount, fallback
]

# Lines to ignore when guessing the merchant name — boilerplate UI chrome
NOISE_LINE_PATTERNS = [
    r"^\s*$",
    r"^(UPI|Transaction|Txn|Ref(erence)?)\s*(ID|No)?[:\.]",
    r"^\d{1,2}[:\.]\d{2}\s*(AM|PM|am|pm)?$",
    r"^(Completed|Success(ful)?|Failed|Pending)$",
    r"^(Paid to|Sent to|Received from|Paid by)\b",  # handled separately
    r"^From\b|^To\b",
    r"^\₹|^Rs\.?\s?\d",  # pure amount lines
    r"^Bank\b|^A/c\b|^Account\b",
]

PAID_TO_PATTERN = re.compile(r"(?:Paid to|Sent to|To)\s*[:\-]?\s*([A-Za-z0-9 &.\-]{2,40})", re.IGNORECASE)


@dataclass
class ParseResult:
    amount: float | None
    merchant: str | None
    confidence: float  # 0.0–1.0 heuristic confidence, used to flag for human review


def _extract_amount(text: str) -> float | None:
    for pattern in AMOUNT_PATTERNS:
        match = re.search(pattern, text)
        if match:
            cleaned = match.group(1).replace(",", "")
            try:
                value = float(cleaned)
                if 0 < value < 10_000_000:  # sanity bound, rejects OCR garbage
                    return value
            except ValueError:
                continue
    return None


def _extract_merchant(text: str) -> str | None:
    # Strategy 1: explicit "Paid to X" / "Sent to X" phrasing
    match = PAID_TO_PATTERN.search(text)
    if match:
        candidate = match.group(1).strip()
        candidate = re.sub(r"\s{2,}", " ", candidate)
        if 2 <= len(candidate) <= 40:
            return candidate

    # Strategy 2: fall back to the first "clean" non-noise line, which in
    # most UPI app screenshots is the merchant/payee name shown prominently
    # near the top of the receipt.
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped:
            continue
        if any(re.search(p, stripped, re.IGNORECASE) for p in NOISE_LINE_PATTERNS):
            continue
        if re.fullmatch(r"[\d,.\s₹]+", stripped):
            continue
        if 2 <= len(stripped) <= 40:
            return stripped

    return None


def parse_transaction(raw_text: str) -> ParseResult:
    amount = _extract_amount(raw_text)
    merchant = _extract_merchant(raw_text)

    # Confidence heuristic: both fields found = high confidence;
    # partial = medium; neither = low (flagged for manual review downstream)
    if amount is not None and merchant is not None:
        confidence = 0.85
    elif amount is not None or merchant is not None:
        confidence = 0.5
    else:
        confidence = 0.1

    return ParseResult(amount=amount, merchant=merchant, confidence=confidence)
