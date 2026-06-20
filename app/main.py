

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app import db
from app.categorizer import categorize
from app.ocr import OCRError, extract_text_from_image
from app.parser import ParseResult, parse_transaction

# ---------------------------------------------------------------------------
# Structured logging setup (JSON-ish key=value so it's grep/parseable —
# "if an AI agent can't diagnose a production issue from your logs, your
# observability isn't good enough")
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s level=%(levelname)s logger=%(name)s msg=%(message)s",
)
logger = logging.getLogger("expense_tracker")

BASE_DIR = Path(__file__).resolve().parent
UPLOAD_DIR = BASE_DIR.parent / "data" / "uploads"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

ALLOWED_CONTENT_TYPES = {"image/png", "image/jpeg", "image/jpg", "image/webp"}
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB — screenshots, not photos


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("event=startup msg='initializing database'")
    db.init_db()
    yield
    logger.info("event=shutdown")


app = FastAPI(title="UPI Expense Tracker", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Every request gets a timed, leveled log line — basic observability
    that costs almost nothing but pays off the moment something breaks."""
    start = time.perf_counter()
    try:
        response = await call_next(request)
    except Exception:
        duration_ms = (time.perf_counter() - start) * 1000
        logger.exception(
            "event=request_failed path=%s duration_ms=%.1f",
            request.url.path,
            duration_ms,
        )
        raise
    duration_ms = (time.perf_counter() - start) * 1000
    logger.info(
        "event=request path=%s method=%s status=%s duration_ms=%.1f",
        request.url.path,
        request.method,
        response.status_code,
        duration_ms,
    )
    return response


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    expenses = db.list_expenses(limit=50)
    summary = db.category_summary()
    return templates.TemplateResponse(
        "index.html",
        {"request": request, "expenses": expenses, "summary": summary},
    )


@app.post("/api/upload")
async def upload_screenshot(file: UploadFile = File(...)):
    """
    Core pipeline endpoint. Validates input, runs OCR, parses the
    transaction fields, categorizes it, persists it, and returns the
    structured result. Every failure mode is handled explicitly rather
    than bubbling up a raw 500 — this is the part of the system most
    likely to break in the demo video's "Failure Modes" section.
    """
    if file.content_type not in ALLOWED_CONTENT_TYPES:
        logger.warning("event=upload_rejected reason=bad_content_type type=%s", file.content_type)
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type '{file.content_type}'. Upload a PNG/JPEG/WEBP screenshot.",
        )

    raw_bytes = await file.read()
    if len(raw_bytes) > MAX_UPLOAD_BYTES:
        logger.warning("event=upload_rejected reason=too_large size_bytes=%d", len(raw_bytes))
        raise HTTPException(status_code=400, detail="File too large (max 8MB).")
    if len(raw_bytes) == 0:
        raise HTTPException(status_code=400, detail="Empty file.")

    # Persist the original screenshot for audit/debugging
    safe_name = f"{int(time.time() * 1000)}_{file.filename or 'upload.png'}"
    saved_path = UPLOAD_DIR / safe_name
    saved_path.write_bytes(raw_bytes)
    logger.info("event=upload_saved path=%s size_bytes=%d", saved_path, len(raw_bytes))

    # --- OCR stage ---
    try:
        raw_text = extract_text_from_image(raw_bytes)
    except OCRError as exc:
        logger.error("event=ocr_failed error=%s file=%s", exc, safe_name)
        return JSONResponse(
            status_code=422,
            content={
                "status": "ocr_failed",
                "message": "Could not read text from this image. Try a clearer, uncropped screenshot.",
                "detail": str(exc),
            },
        )

    if not raw_text.strip():
        logger.warning("event=ocr_empty file=%s", safe_name)
        return JSONResponse(
            status_code=422,
            content={
                "status": "no_text_found",
                "message": "No readable text detected in this screenshot.",
            },
        )

    # --- Parsing stage (degrades gracefully: partial data beats no data) ---
    result: ParseResult = parse_transaction(raw_text)
    category = categorize(result.merchant, raw_text)

    confidence = result.confidence
    if confidence < 0.5:
        logger.warning(
            "event=low_confidence_parse file=%s confidence=%.2f amount=%s merchant=%s",
            safe_name, confidence, result.amount, result.merchant,
        )

    expense_id = db.insert_expense(
        amount=result.amount,
        merchant=result.merchant,
        category=category,
        raw_text=raw_text,
        confidence=confidence,
        image_path=str(saved_path),
    )

    logger.info(
        "event=expense_recorded id=%d amount=%s merchant=%s category=%s confidence=%.2f",
        expense_id, result.amount, result.merchant, category, confidence,
    )

    return {
        "status": "ok",
        "expense_id": expense_id,
        "amount": result.amount,
        "merchant": result.merchant,
        "category": category,
        "confidence": round(confidence, 2),
        "needs_review": confidence < 0.5 or result.amount is None,
        "raw_text_preview": raw_text[:300],
    }


@app.get("/api/expenses")
async def get_expenses(limit: int = 100):
    return db.list_expenses(limit=limit)


@app.get("/api/summary")
async def get_summary():
    return db.category_summary()


@app.patch("/api/expenses/{expense_id}")
async def correct_expense(expense_id: int, amount: float | None = None,
                           merchant: str | None = None, category: str | None = None):
    """Human-in-the-loop correction. Low-confidence OCR parses are expected
    (this is the explicit trade-off of the free/local OCR choice) — letting
    users fix them is part of the system design, not an afterthought."""
    updated = db.update_expense(expense_id, amount=amount, merchant=merchant, category=category)
    if not updated:
        raise HTTPException(status_code=404, detail="Expense not found")
    logger.info("event=expense_corrected id=%d", expense_id)
    return updated


@app.delete("/api/expenses/{expense_id}")
async def delete_expense(expense_id: int):
    deleted = db.delete_expense(expense_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Expense not found")
    logger.info("event=expense_deleted id=%d", expense_id)
    return {"status": "deleted", "id": expense_id}


@app.get("/health")
async def health():
    """Basic liveness probe — the kind of thing that should exist on day one,
    not bolted on after the first production incident."""
    return {"status": "healthy", "db": db.health_check()}
