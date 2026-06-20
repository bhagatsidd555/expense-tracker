# Paisa Ledger — UPI Expense Tracker from Screenshots

Forward a screenshot of any UPI payment (Google Pay, PhonePe, Paytm) and it
automatically extracts the **amount**, **merchant**, and **spending
category** — no manual entry, no typing into a spreadsheet.

## The problem

Tracking expenses across UPI apps is genuinely annoying in India: every
payment confirmation is a screenshot trapped in your gallery, and manually
copying amounts into a budget app every evening doesn't survive contact
with a busy week. This tool turns the screenshot itself into the source of
data entry.

## Quick start (VS Code / local)

```bash
# 1. Create and activate a virtual environment
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 2. Install dependencies
pip install -r requirements.txt

# 3. Install Tesseract OCR (the only non-Python dependency)
#    Ubuntu/Debian:
sudo apt install tesseract-ocr
#    macOS:
brew install tesseract
#    Windows: installer at https://github.com/UB-Mannheim/tesseract/wiki

# 4. Run the server
uvicorn app.main:app --reload

# 5. Open the dashboard
# http://127.0.0.1:8000
```

Drag a UPI screenshot onto the page (or use one of the synthetic samples in
`tests/`) and watch it appear in the ledger, categorized automatically.

## Run the tests

```bash
pip install pytest
pytest tests/ -v
```

14 tests covering the parser, categorizer, OCR error handling, and a full
integration test through real Tesseract OCR on a synthetic screenshot.

## Architecture

```
Screenshot upload
       │
       ▼
┌─────────────┐     ┌──────────────┐     ┌─────────────┐     ┌──────────┐
│  OCR layer  │ --> │ Parser layer │ --> │ Categorizer │ --> │  SQLite  │
│ (Tesseract) │     │ (regex/rules)│     │ (keywords)  │     │          │
└─────────────┘     └──────────────┘     └─────────────┘     └──────────┘
       │                    │                                       │
       ▼                    ▼                                       ▼
  raw text            amount, merchant,                      persisted +
                       confidence score                    served to UI
```

- **`app/ocr.py`** — decodes the image, preprocesses it (grayscale, upscale,
  autocontrast — measurably improves Tesseract accuracy on screenshot
  fonts), and runs OCR. Raises a typed `OCRError` for infrastructure
  failures (corrupt file, missing Tesseract binary) — distinct from "OCR
  ran but found nothing."
- **`app/parser.py`** — regex + heuristic extraction of amount and merchant
  from raw OCR text, with a confidence score so low-quality parses are
  flagged for human review instead of silently stored as fact.
- **`app/categorizer.py`** — keyword-rule mapping from merchant/text to a
  spending category, using longest-match-wins to resolve ambiguity (e.g.
  "Swiggy Instamart" resolves to Groceries via "instamart", not Food &
  Dining via "swiggy").
- **`app/db.py`** — SQLite persistence, isolated behind a small functional
  API so the storage backend could be swapped (e.g. to Postgres) without
  touching any other layer.
- **`app/main.py`** — FastAPI routes, request validation, structured
  logging middleware, and the orchestration of the pipeline above.

## Why these technical choices (trade-offs)

**OCR: Tesseract (local/free) instead of a vision LLM.** No API key, no
cost, works offline. The honest trade-off: a vision LLM (Claude/GPT-4V)
would handle a much wider variety of screenshot layouts, fonts, and
partial crops more robustly. Tesseract works well here because UPI app
screenshots are clean, high-contrast digital UI (not photos), which is a
favorable case for it — but a new/unusual app layout or a heavily cropped
image will degrade accuracy. This is exactly what the `confidence` score
and `needs_review` flag exist to surface rather than hide.

**Parsing: regex/rules instead of an LLM call.** UPI screenshots follow a
small number of fairly predictable layouts, so pattern matching gets
reasonable coverage at zero marginal cost per screenshot. The upgrade path
if this went further: swap `parser.py`'s regex extraction for a structured
LLM extraction call (e.g. Claude with a JSON schema) — the rest of the
pipeline (categorizer, storage, API contract) wouldn't need to change at
all, since `ParseResult` already defines the interface.

**Categorization: keyword rules instead of embeddings/LLM.** Same
reasoning — zero cost, fully deterministic, easy to debug and extend by
just adding keywords. Doesn't generalize to merchants outside the
keyword list (falls back to "Other"), which is the explicit limitation
documented here rather than discovered live.

## What breaks (failure modes)

- **Unsupported file type** → rejected with a clear 400 before any
  processing happens.
- **Corrupt / unreadable image bytes** → `OCRError` caught, returns a 422
  with a human-readable message instead of a stack trace.
- **No text detected at all** (blank/very low quality image) → 422,
  explicit "no text found" status rather than silently storing nothing.
- **Text found but amount/merchant unclear** → still stored (partial data
  beats no data), flagged `needs_review: true` with a visible "review"
  badge in the UI, and correctable via `PATCH /api/expenses/{id}`.
- **OCR misreads the ₹ symbol** (common — Tesseract often reads it as `~`
  or `=` on screenshot fonts) — the amount regex explicitly tolerates this
  rather than requiring an exact symbol match.
- **Database unavailable** → `/health` endpoint reports it explicitly
  rather than the app silently failing on first write.

## What I'd improve with more time

- Swap the regex parser for a structured LLM extraction call to handle
  arbitrary screenshot layouts (the `ParseResult` interface is already
  the seam for this).
- Add idempotency/dedup detection (same transaction ID uploaded twice).
- Multi-currency support (currently assumes INR).
- A proper migration tool (Alembic) if/when this moves off SQLite.
- Batch upload (forward 10 screenshots from a WhatsApp export at once).

## Project structure

```
expense-tracker/
├── app/
│   ├── main.py          # FastAPI app, routes, logging middleware
│   ├── ocr.py            # Tesseract OCR wrapper + preprocessing
│   ├── parser.py         # Regex-based transaction field extraction
│   ├── categorizer.py    # Keyword-rule spend categorization
│   ├── db.py              # SQLite persistence layer
│   ├── static/            # CSS + vanilla JS frontend
│   └── templates/         # Jinja2 HTML
├── tests/
│   ├── test_pipeline.py            # 14 pytest tests
│   ├── sample_gpay_screenshot.png  # synthetic test fixtures
│   ├── sample_phonepe_uber.png
│   └── sample_low_quality.png
├── data/                  # SQLite db + uploaded images (gitignored)
├── requirements.txt
└── README.md
```

## Stack

FastAPI · Tesseract OCR (pytesseract) · SQLite · vanilla JS/CSS · pytest
# expense-tracker
