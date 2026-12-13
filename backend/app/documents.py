"""Document intelligence: PDF text, scanned-page OCR and field extraction.

The pipeline is:
  1. read the text layer of a PDF (PyMuPDF);
  2. if a page has no usable text, render it and run Tesseract OCR;
  3. preprocess images with Pillow to help OCR on phone photos;
  4. classify the document, pull out fields and report confidence.

OCR never proves that a document is genuine. The result is only a helper, and
the user can correct every extracted value.
"""
import io
import re
import shutil
from pathlib import Path

DOC_TYPES = {
    "income": "Income certificate",
    "caste": "Caste certificate",
    "residence": "Residence certificate",
    "marks_card": "Marks card",
    "bonafide": "Bonafide certificate",
    "bank": "Bank passbook",
    "disability": "Disability certificate",
    "other": "Other document",
}
KEYWORDS = {
    "income": ("income certificate", "annual income", "tahsildar", "income limit", "family income"),
    "caste": ("caste certificate", "caste", "community certificate", "sc/st", "obc"),
    "residence": ("residence certificate", "domicile", "residence", "permanent address"),
    "marks_card": ("marks card", "marksheet", "mark sheet", "percentage", "grade", "examination",
                   "semester", "cgpa"),
    "bonafide": ("bonafide", "bonafide certificate", "studying", "institution"),
    "bank": ("passbook", "account number", "ifsc", "bank", "branch"),
    "disability": ("disability", "divyang", "handicapped", "udid"),
}

MAX_PAGES = 8


_rapid = None


def _rapid_engine():
    """RapidOCR ships with its models, so OCR works without admin rights."""
    global _rapid
    if _rapid is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
            _rapid = RapidOCR()
        except Exception:
            _rapid = False
    return _rapid


def ocr_status():
    """What the OCR pipeline can do right now, with no secrets."""
    status = {"pdf_text": False, "ocr": False, "engine": "", "tesseract": "", "languages": []}
    try:
        import fitz  # noqa: F401
        status["pdf_text"] = True
    except ImportError:
        pass
    if shutil.which("tesseract"):
        status["tesseract"] = shutil.which("tesseract") or "tesseract"
    if _rapid_engine():
        status["engine"] = "RapidOCR (built in)"
        status["ocr"] = True
        status["languages"] = ["eng"]
    elif status["tesseract"]:
        status["engine"] = "Tesseract"
        status["ocr"] = True
        try:
            import pytesseract
            status["languages"] = pytesseract.get_languages(config="")
        except Exception:
            pass
    return status


def _preprocess(image):
    from PIL import Image, ImageOps
    image = image.convert("L")
    image = ImageOps.autocontrast(image)
    return image


def _ocr_image(image, want_langs=()):
    """OCR one page. Built-in engine first, Tesseract second."""
    image = _preprocess(image)
    engine = _rapid_engine()
    if engine:
        import numpy as np
        result, _ = engine(np.array(image.convert("RGB")))
        return "\n".join(line[1] for line in (result or []) if len(line) > 1)
    import pytesseract
    available = pytesseract.get_languages(config="")
    langs = [code for code in want_langs if code in available] or ["eng"]
    return pytesseract.image_to_string(image, lang="+".join(langs))


def read_pdf(data, want_langs=()):
    """Return text, page count, and how many pages needed OCR."""
    import fitz
    doc = fitz.open(stream=data, filetype="pdf")
    pages = min(len(doc), MAX_PAGES)
    texts, ocr_pages, notes = [], 0, []
    for index in range(pages):
        page = doc[index]
        text = (page.get_text("text") or "").strip()
        if len(text) < 40:
            try:
                pix = page.get_pixmap(dpi=200)
                from PIL import Image
                image = Image.open(io.BytesIO(pix.tobytes("png")))
                text = _ocr_image(image, want_langs).strip()
                ocr_pages += 1
            except Exception as exc:  # OCR is optional; never fail the upload
                notes.append(f"Page {index + 1}: OCR not available ({type(exc).__name__}).")
        texts.append(text)
    doc.close()
    return "\n\n".join(t for t in texts if t), pages, ocr_pages, notes


def read_image(data, want_langs=()):
    from PIL import Image
    image = Image.open(io.BytesIO(data))
    return _ocr_image(image, want_langs), 1, 1, []


def _squash(text):
    """OCR often drops spaces ('INCOMECERTIFICATE'), so compare without them."""
    return re.sub(r"[^a-z0-9]+", "", text.lower())


def classify(text):
    """Guess the document type from its words. Low confidence is fine."""
    low = " ".join(text.lower().split())
    flat = _squash(text)
    scores = {}
    for kind, words in KEYWORDS.items():
        scores[kind] = sum(1 for word in words
                           if word in low or _squash(word) in flat)
    best = max(scores, key=scores.get)
    return (best, scores[best]) if scores[best] > 0 else ("other", 0)


def _find(patterns, text):
    for pattern in patterns:
        m = re.search(pattern, text, re.I | re.M)
        if m:
            return re.sub(r"\s+", " ", m.group(1)).strip(" :.-")
    return ""


def extract_fields(text):
    """Read common certificate fields. Every value can be corrected by the user."""
    flat = re.sub(r"[ \t]+", " ", text)
    income_raw = _find([r"annual\s+income[^\d]{0,30}([\d,]{4,})",
                        r"income[^\d\n]{0,30}([\d,]{4,})",
                        r"(?:rs\.?|₹)\s*([\d,]{4,})"], flat)
    income = income_raw.replace(",", "").split(".")[0] if income_raw else ""
    return {
        "name": _find([r"(?:name of (?:the )?(?:student|applicant|candidate))\s*[:\-]\s*([A-Za-z .]{2,60})",
                       r"^\s*name\s*[:\-]\s*([A-Za-z .]{2,60})"], flat),
        "father_name": _find([r"(?:father|father's|fathers)\s*(?:name)?\s*[:\-]\s*([A-Za-z .]{2,60})"], flat),
        "annual_income": income if income.isdigit() else "",
        "caste_category": next((c for c in ("SC", "ST", "OBC", "EWS", "General", "Minority")
                                if re.search(rf"\b{c}\b", flat, re.I)), ""),
        "institution": _find([r"(?:institution|college|school)\s*(?:name)?\s*[:\-]\s*([A-Za-z0-9 .,&()-]{3,70})"], flat),
        "course": _find([r"(?:course|branch|programme|program)\s*[:\-]\s*([A-Za-z0-9 .,&()-]{2,60})"], flat),
        "percentage": _find([r"(\d{1,3}(?:\.\d{1,2})?)\s*%",
                             r"(?:percentage|marks)\s*[:\-]?\s*(\d{1,3}(?:\.\d{1,2})?)"], flat),
        "issue_date": _find([r"(?:date of issue|issued on|issue date)\s*[:\-]\s*([\d/.\-]{6,12})"], flat),
        "valid_until": _find([r"(?:valid (?:up to|till|until)|expiry|expires on)\s*[:\-]\s*([\d/.\-]{6,12})"], flat),
        "certificate_number": _find([r"(?:certificate|application|acknowledgement)\s*(?:no|number)\s*[:\-]\s*([A-Za-z0-9/\-]{4,30})"], flat),
        "bank_account": _find([r"(?:account\s*(?:no|number))\s*[:\-]\s*(\d{6,18})"], flat),
        "ifsc": _find([r"\b([A-Z]{4}0[A-Z0-9]{6})\b"], flat),
    }


def confidence(fields, text):
    """A rough score: how many fields were filled, plus how much text exists."""
    filled = sum(1 for v in fields.values() if v)
    base = min(filled / 6, 1.0) * 0.7 + min(len(text) / 1500, 1.0) * 0.3
    return round(base, 2)


def analyze(data, filename, content_type, want_langs=()):
    """Full analysis of one upload. Returns a dict; never raises for bad OCR."""
    lower = (filename or "").lower()
    notes = []
    if content_type == "application/pdf" or lower.endswith(".pdf"):
        text, pages, ocr_pages, notes = read_pdf(data, want_langs)
        method = "PDF text layer" if ocr_pages == 0 else "PDF with OCR"
    else:
        text, pages, ocr_pages, notes = read_image(data, want_langs)
        method = "OCR on image"
    if not text.strip():
        return {"ok": False, "text": "", "pages": pages, "ocr_pages": ocr_pages,
                "method": method, "doc_type": "other", "doc_type_label": DOC_TYPES["other"],
                "fields": {}, "confidence": 0.0, "notes": notes + [
                    "No readable text was found. Fill the details by hand, or upload a clearer scan."],
                "ocr_available": ocr_status()["ocr"]}
    doc_type, hits = classify(text)
    fields = extract_fields(text)
    return {"ok": True, "text": text[:6000], "pages": pages, "ocr_pages": ocr_pages,
            "method": method, "doc_type": doc_type,
            "doc_type_label": DOC_TYPES.get(doc_type, DOC_TYPES["other"]),
            "fields": fields, "confidence": confidence(fields, text),
            "keyword_hits": hits, "notes": notes, "ocr_available": ocr_status()["ocr"]}


# ---------- Readiness ----------
REQUIREMENT_WORDS = (
    ("income", ("income certificate", "income proof")),
    ("caste", ("caste certificate", "caste proof", "community certificate")),
    ("residence", ("residence certificate", "domicile", "residence proof")),
    ("marks_card", ("marks card", "marksheet", "mark sheet", "previous marks", "qualifying exam")),
    ("bonafide", ("bonafide", "bonafide certificate", "study certificate")),
    ("bank", ("bank passbook", "bank details", "bank account", "passbook")),
    ("disability", ("disability certificate", "medical certificate")),
)


def required_types(scheme_documents_text):
    """Map a scheme's free-text document list to our document types."""
    low = (scheme_documents_text or "").lower()
    found = []
    for kind, words in REQUIREMENT_WORDS:
        if any(word in low for word in words):
            found.append(kind)
    return found


def checklist(scheme_documents_text, documents):
    """Compare needed documents with the user's uploads.

    `documents` is a list of rows with doc_type, review_status and extracted.
    """
    needed = required_types(scheme_documents_text)
    have = {}
    for doc in documents:
        have.setdefault(doc["doc_type"], []).append(doc)

    items = []
    for kind in needed:
        docs = have.get(kind, [])
        if not docs:
            state, note = "missing", "Not uploaded yet."
        else:
            doc = docs[0]
            fields = doc.get("extracted") or {}
            if doc["review_status"] == "confirmed":
                state = "confirmed"
                note = "You confirmed the details we read from this file."
            elif doc["confidence"] >= 0.5 and any(fields.values()):
                state = "needs_review"
                note = "We read this file. Check the details before you upload it to the portal."
            else:
                state = "needs_review"
                note = "The file is uploaded, but we read few details. Check it by hand."
        items.append({"type": kind, "label": DOC_TYPES[kind], "state": state,
                      "note": note, "document_id": docs[0]["id"] if docs else None})
    extra = [{"type": kind, "label": DOC_TYPES[kind], "state": "uploaded_extra",
              "note": "Uploaded. This scheme does not ask for it.",
              "document_id": docs[0]["id"]}
             for kind, docs in have.items() if kind not in needed]
    ready = bool(needed) and all(i["state"] in ("confirmed", "needs_review") for i in items)
    return {"items": items, "extra": extra, "required_count": len(needed),
            "ready": ready,
            "document_list_found": bool(needed),
            "note": "" if needed else
            "The official page does not list documents in a form we can read. Check it directly."}


def safe_filename(name):
    stem = Path(name or "upload").name
    stem = re.sub(r"[^A-Za-z0-9._-]", "_", stem)[:80]
    return stem or "upload"
