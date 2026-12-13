"""Create the database and report what the runtime can do.

Prints no secrets. Called by scripts/setup.mjs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import db, documents  # noqa: E402

db.init_db()
ocr = documents.ocr_status()
print(f"[runtime] Database ready: {db.DB_PATH}")
print(f"[runtime] Uploads folder: {db.UPLOAD_DIR}")
print(f"[runtime] OCR: {ocr['engine'] + ' (English text)' if ocr['ocr'] else 'not available - PDF text still works'}")
if ocr["ocr"] and ocr["engine"] != "RapidOCR (built in)":
    print(f"[runtime] Tesseract languages: {', '.join(ocr['languages']) or 'unknown'}")
