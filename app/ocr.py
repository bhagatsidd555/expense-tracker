"""
OCR layer — extracts raw text from a UPI payment screenshot using Tesseract.

Design note: UPI app screenshots (GPay/PhonePe/Paytm) are high-contrast,
clean digital UI — not photos of receipts — so they're actually a favorable
case for local OCR. We still apply light preprocessing (grayscale, upscale,
threshold) because Tesseract is sensitive to small font sizes and anti-
aliasing artifacts from screen captures.
"""

import io
import logging

import pytesseract
from PIL import Image, ImageOps

logger = logging.getLogger("expense_tracker.ocr")


class OCRError(Exception):
    """Raised when the image can't be decoded or OCR fundamentally fails.
    Kept distinct from 'OCR ran but found nothing' so callers can branch
    on infrastructure failure vs. content failure."""


def _preprocess(image: Image.Image) -> Image.Image:
    """Upscale + grayscale + autocontrast. Cheap operations that
    measurably improve Tesseract accuracy on screenshot text."""
    image = image.convert("L")  # grayscale
    width, height = image.size
    if max(width, height) < 1200:
        scale = 1200 / max(width, height)
        image = image.resize((int(width * scale), int(height * scale)), Image.LANCZOS)
    image = ImageOps.autocontrast(image)
    return image


def extract_text_from_image(raw_bytes: bytes) -> str:
    """
    Decode image bytes, preprocess, and run Tesseract OCR.

    Raises:
        OCRError: if the bytes aren't a valid/decodable image, or if the
                   Tesseract binary itself is missing/misconfigured.
    """
    try:
        image = Image.open(io.BytesIO(raw_bytes))
        image.load()
    except Exception as exc:
        raise OCRError(f"Unreadable image file: {exc}") from exc

    try:
        processed = _preprocess(image)
    except Exception as exc:
        logger.warning("event=preprocess_failed error=%s — falling back to raw image", exc)
        processed = image

    try:
        text = pytesseract.image_to_string(processed)
    except pytesseract.TesseractNotFoundError as exc:
        raise OCRError(
            "Tesseract binary not found. Install it: "
            "Ubuntu/Debian `sudo apt install tesseract-ocr`, "
            "Mac `brew install tesseract`, "
            "Windows: see https://github.com/UB-Mannheim/tesseract/wiki"
        ) from exc
    except Exception as exc:
        raise OCRError(f"Tesseract execution failed: {exc}") from exc

    return text
