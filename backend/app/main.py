"""AidBridge API - discovery, eligibility, documents, deadlines, applications.

All routes are under /api. Keys are only read from the environment, never
returned. Every stored scheme keeps its source URL.
"""
import asyncio
import json
import logging
import os
import secrets
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
from pathlib import Path

import requests
from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from . import agents, auth, checker, datagov, db, discovery, documents, rules, translate
from .config import (configuration_summary, env, print_configuration_status)
from .eligibility import evaluate
from .providers import ask_llm, provider_status, tavily_search  # noqa: F401 (kept for tests)

log = logging.getLogger("aidbridge")

DOC_TYPES = documents.DOC_TYPES
MAX_UPLOAD = 5 * 1024 * 1024
ALLOWED_MIME = {"application/pdf", "image/jpeg", "image/png", "image/webp"}
CONSENT_KIND = "document_processing"


@asynccontextmanager
async def lifespan(_app):
    db.init_db()
    print_configuration_status()
    ocr = documents.ocr_status()
    print(f"  OCR       : {ocr['engine'] + ' ready' if ocr['ocr'] else 'not installed (PDF text still works)'}")
    print(f"  Database  : {db.DB_PATH}")
    print(f"  Refresh   : every {env('REFRESH_INTERVAL_MINUTES', '360')} min "
          f"({env('REFRESH_HOURS', '168')} h per source)")
    try:
        filled = checker.backfill_rules()
        if filled["rules"]:
            print(f"  Rules     : {filled['rules']} rule(s) read from stored scheme text")
    except Exception as exc:
        log.warning("Rule backfill skipped: %s", type(exc).__name__)
    print()
    task = None
    if env("AUTO_REFRESH", "1") != "0":
        task = asyncio.create_task(source_refresh_loop())
    yield
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task


async def source_refresh_loop():
    """Re-open official pages in the background. A failure keeps the old record."""
    minutes = max(15, int(env("REFRESH_INTERVAL_MINUTES", "360") or 360))
    while True:
        try:
            result = await asyncio.to_thread(checker.refresh_due)
            if result["checked"]:
                log.info("Source refresh: %s checked, %s failed", result["checked"], result["failed"])
        except Exception as exc:  # the loop must outlive one bad request
            log.warning("Source refresh failed: %s", type(exc).__name__)
        await asyncio.sleep(minutes * 60)


app = FastAPI(title="AidBridge API", version="2.0.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=env("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
    return response


def client_key(request, name):
    host = request.client.host if request.client else "local"
    return f"{name}:{host}"


# ---------- Models ----------
class RegisterBody(BaseModel):
    email: str
    password: str


class LoginBody(BaseModel):
    email: str
    password: str


class ProfileBody(BaseModel):
    data: dict = Field(default_factory=dict)


class SchemeQuery(BaseModel):
    query: str = "Government schemes"
    state: str | None = None
    district: str | None = None
    age: int | None = None
    gender: str | None = None
    annual_income: float | None = None
    occupation: str | None = None
    category: str | None = None
    education_level: str | None = None
    course: str | None = None
    institution_type: str | None = None
    academic_year: str | None = None
    marks_percentage: float | None = None
    name: str | None = None


class AssistantBody(BaseModel):
    text: str
    discover: bool = True


class DocumentReviewBody(BaseModel):
    doc_type: str | None = None
    fields: dict | None = None
    review_status: str | None = None


class ApplicationBody(BaseModel):
    scheme_id: int | None = None
    scheme_name: str = ""
    reference_no: str = ""
    submitted_on: str | None = None
    status: str = "submitted"
    notes: str = ""


class CombinationBody(BaseModel):
    scheme_ids: list[int]


class TranslateBody(BaseModel):
    lang: str = "en"
    texts: list[str] = Field(default_factory=list)


class EligibilityBody(BaseModel):
    """The details the checker needs. All are optional, so a person can skip."""
    age: int | None = None
    state: str | None = None
    district: str | None = None
    gender: str | None = None
    annual_income: float | None = None
    category: str | None = None
    occupation: str | None = None
    education_level: str | None = None
    course: str | None = None
    institution_type: str | None = None
    academic_year: str | None = None
    marks_percentage: float | None = None
    disability: str | None = None
    employment: str | None = None
    remember: bool = False


def current_profile(user):
    if not user:
        return {}
    row = db.one("SELECT data FROM profiles WHERE user_id = ?", (user["id"],))
    return db.load_json(row["data"], {}) if row else {}


def merge_profile(base, extra):
    merged = dict(base or {})
    for key, value in (extra or {}).items():
        if value not in (None, "", "null"):
            merged[key] = value
    return merged


# ---------- Health ----------
@app.get("/api/health")
def health():
    db_ok, db_error = True, ""
    try:
        db.one("SELECT 1 AS ok")
    except Exception as exc:
        db_ok, db_error = False, type(exc).__name__
    summary = configuration_summary()
    ocr = documents.ocr_status()
    return {
        "status": "ok" if db_ok else "degraded",
        "version": "2.0.0",
        "configured": {"tavily": summary["tavily"], "llm": summary["llm"],
                       "datagov": summary["datagov"], "ocr": ocr["ocr"]},
        "database": {"ok": db_ok, "error": db_error, "engine": "sqlite",
                     "tables": "ready" if db_ok else "unknown"},
        "ocr": ocr,
        "translate": translate.translator_status(),
        "checker": {"engine": "deterministic", "rules_supported": list(rules.SUPPORTED),
                    "approval_required": rules.approval_required(),
                    "auto_refresh": env("AUTO_REFRESH", "1") != "0",
                    "refresh_hours": env("REFRESH_HOURS", "168"),
                    "rules": (db.one("SELECT COUNT(*) AS n FROM scheme_rules") or {}).get("n", 0)},
        "providers": provider_status(),
        "registered_schemes": (db.one("SELECT COUNT(*) AS n FROM schemes") or {}).get("n", 0),
    }


# ---------- Auth ----------
@app.post("/api/auth/register")
def register(body: RegisterBody, request: Request):
    auth.rate_limit(client_key(request, "register"), 10, 60)
    uid = auth.create_user(body.email, body.password)
    return {"token": auth.make_token(uid), "user": {"id": uid, "email": body.email.lower(),
                                                    "role": "citizen"}}


@app.post("/api/auth/login")
def login(body: LoginBody, request: Request):
    auth.rate_limit(client_key(request, "login"), 20, 60)
    uid = auth.authenticate(body.email, body.password)
    if not uid:
        raise HTTPException(401, "Email or password is wrong.")
    user = db.one("SELECT id, email, role FROM users WHERE id = ?", (uid,))
    return {"token": auth.make_token(uid), "user": user}


@app.get("/api/auth/me")
def me(user=Depends(auth.require_user)):
    consent = db.one("SELECT granted_at FROM consents WHERE user_id = ? AND kind = ?",
                     (user["id"], CONSENT_KIND))
    return {"user": user, "profile": current_profile(user),
            "consent": bool(consent),
            "notifications": (db.one("SELECT COUNT(*) AS n FROM notifications WHERE user_id = ? AND read = 0",
                                     (user["id"],)) or {}).get("n", 0)}


# ---------- Consent ----------
@app.post("/api/consent")
def grant_consent(user=Depends(auth.require_user), granted: bool = True):
    if granted:
        db.execute("INSERT OR REPLACE INTO consents (user_id, kind, granted_at) VALUES (?,?,?)",
                   (user["id"], CONSENT_KIND, db.now()))
        db.audit(user["id"], "consent_granted", CONSENT_KIND)
    else:
        db.execute("DELETE FROM consents WHERE user_id = ? AND kind = ?", (user["id"], CONSENT_KIND))
        db.audit(user["id"], "consent_withdrawn", CONSENT_KIND)
    return {"consent": granted}


def has_consent(user):
    return bool(db.one("SELECT 1 AS ok FROM consents WHERE user_id = ? AND kind = ?",
                       (user["id"], CONSENT_KIND)))


# ---------- Profile ----------
@app.get("/api/profile")
def get_profile(user=Depends(auth.require_user)):
    return {"profile": current_profile(user)}


@app.put("/api/profile")
def put_profile(body: ProfileBody, user=Depends(auth.require_user)):
    clean = {k: v for k, v in body.data.items() if v not in (None, "")}
    db.execute("INSERT INTO profiles (user_id, data, updated_at) VALUES (?,?,?) "
               "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
               (user["id"], json.dumps(clean), db.now()))
    db.audit(user["id"], "profile_update", ",".join(clean))
    return {"profile": clean}


# ---------- Discovery ----------
def run_search(profile, user, query_text):
    warnings = []
    request_id = agents.new_request_id()
    result = agents.discover(request_id, profile, user["id"] if user else None, warnings)
    schemes = result["schemes"]
    groups = {"eligible_matches": [], "potential_matches": [], "needs_verification": [],
              "not_eligible": [], "other_relevant": []}
    mapping = {"eligible": "eligible_matches", "potential": "potential_matches",
               "verify": "needs_verification", "not_eligible": "not_eligible"}
    for card in schemes:
        status = (card.get("eligibility_check") or {}).get("status", "verify")
        groups[mapping.get(status, "other_relevant")].append(card)
    return {
        "request_id": request_id,
        "profile": profile,
        "search_query": query_text or result["search_query"],
        "searched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "needs": result["needs"],
        "agent_log": agents.request_log(request_id),
        "schemes": schemes,
        "portals": result["portals"],
        **groups,
        "datagov": datagov.collect(profile.get("state") or ""),
        "myscheme": {"portal": "https://www.myscheme.gov.in",
                     "search_url": "https://www.myscheme.gov.in/search",
                     "note": "myScheme has no documented public API. Use the portal to check a scheme."},
        "warnings": warnings,
        "disclaimer": ("These results are preliminary guidance based on available scheme information. "
                       "Final eligibility and approval are determined by the responsible government department."),
    }


@app.post("/api/schemes/search")
def search_schemes(q: SchemeQuery, request: Request, user=Depends(auth.user_from_header)):
    auth.rate_limit(client_key(request, "search"), 12, 60)
    extra = q.model_dump(exclude_none=True, exclude={"name"})
    profile = merge_profile(current_profile(user), extra)
    profile.pop("name", None)
    text = str(profile.get("query") or "")
    return run_search(profile, user, text)


@app.post("/api/assistant")
def assistant(body: AssistantBody, request: Request, user=Depends(auth.user_from_header)):
    """Natural language discovery: read the sentence, ask for gaps, search."""
    auth.rate_limit(client_key(request, "assistant"), 12, 60)
    if len(body.text.strip()) < 8:
        raise HTTPException(400, "Please describe your situation in a few words.")
    profile, method = agents.parse_text_request(body.text)
    merged = merge_profile(current_profile(user), profile)
    needs = agents.requirement_agent(merged)
    if not body.discover:
        return {"profile": merged, "method": method, "needs": needs, "request_id": None}
    result = run_search(merged, user, body.text)
    result["method"] = method
    return result


@app.get("/api/schemes")
def list_schemes(q: str = "", state: str = "", level: str = "", category: str = "",
                 deadline: str = "", saved: int = 0, page: int = 1, size: int = 24,
                 user=Depends(auth.user_from_header)):
    profile = current_profile(user)
    rows = db.query("SELECT * FROM schemes ORDER BY updated_at DESC LIMIT 500")
    saved_ids = {r["scheme_id"] for r in db.query("SELECT scheme_id FROM saved_schemes WHERE user_id = ?",
                                                  (user["id"],))} if user else set()
    items = []
    for row in rows:
        card = discovery.public_scheme(row, profile)
        card["saved"] = row["id"] in saved_ids
        if q and q.lower() not in f"{row['name']} {row['description']} {row['eligibility']}".lower():
            continue
        if state and state.lower() not in (row["jurisdiction"] or "").lower() and row["jurisdiction"]:
            continue
        if level and level.lower() not in (row["education_level"] or "").lower() and row["education_level"]:
            continue
        if category:
            cats = [str(c).lower() for c in (card["criteria"].get("categories") or [])]
            if cats and category.lower() not in cats:
                continue
        if deadline in ("open", "closed", "unknown") and card["deadline_status"] != deadline:
            continue
        if saved and not card["saved"]:
            continue
        items.append(card)
    size = max(1, min(size, 100))
    start = max(0, (page - 1) * size)
    return {"total": len(items), "page": page, "size": size, "items": items[start:start + size],
            "note": "" if items else "No saved schemes match these filters yet. Run a search first."}


@app.get("/api/schemes/{scheme_id}")
def scheme_detail(scheme_id: int, user=Depends(auth.user_from_header)):
    profile = current_profile(user)
    card = discovery.get_scheme(scheme_id, profile)
    if not card:
        raise HTTPException(404, "This scheme is not in the database.")
    if user:
        card["saved"] = bool(db.one("SELECT 1 AS ok FROM saved_schemes WHERE user_id = ? AND scheme_id = ?",
                                    (user["id"], scheme_id)))
    card["guide"] = agents.guide_agent(card)
    card["rules"] = rules.public_rows(scheme_id)
    card["history"] = db.query(
        "SELECT change, detail, source_url, created_at FROM scheme_history "
        "WHERE scheme_id = ? ORDER BY id DESC LIMIT 10", (scheme_id,))
    card["source_history"] = db.query(
        "SELECT url, ok, status_code, checked_at FROM source_checks WHERE scheme_id = ? "
        "ORDER BY id DESC LIMIT 10", (scheme_id,))
    return card


@app.post("/api/schemes/{scheme_id}/save")
def save_scheme(scheme_id: int, user=Depends(auth.require_user)):
    if not db.one("SELECT id FROM schemes WHERE id = ?", (scheme_id,)):
        raise HTTPException(404, "Scheme not found.")
    db.execute("INSERT OR IGNORE INTO saved_schemes (user_id, scheme_id, created_at) VALUES (?,?,?)",
               (user["id"], scheme_id, db.now()))
    return {"saved": True, "scheme_id": scheme_id}


@app.delete("/api/schemes/{scheme_id}/save")
def unsave_scheme(scheme_id: int, user=Depends(auth.require_user)):
    db.execute("DELETE FROM saved_schemes WHERE user_id = ? AND scheme_id = ?", (user["id"], scheme_id))
    return {"saved": False, "scheme_id": scheme_id}


@app.get("/api/saved")
def saved_schemes(user=Depends(auth.require_user)):
    profile = current_profile(user)
    rows = db.query("SELECT s.* FROM schemes s JOIN saved_schemes v ON v.scheme_id = s.id "
                    "WHERE v.user_id = ? ORDER BY v.created_at DESC", (user["id"],))
    items = []
    for row in rows:
        card = discovery.public_scheme(row, profile)
        card["saved"] = True
        items.append(card)
    return {"total": len(items), "items": items}


# ---------- Documents ----------
def user_documents(user_id):
    rows = db.query("SELECT * FROM documents WHERE user_id = ? ORDER BY created_at DESC", (user_id,))
    for row in rows:
        row["extracted"] = db.load_json(row["extracted"], {})
    return rows


def document_public(row):
    return {"id": row["id"], "filename": row["filename"], "doc_type": row["doc_type"],
            "doc_type_label": row["doc_type_label"], "mime": row["mime"], "size": row["size"],
            "fields": row["extracted"], "confidence": row["confidence"], "method": row["method"],
            "review_status": row["review_status"], "created_at": row["created_at"]}


@app.post("/api/documents")
async def upload_document(request: Request, file: UploadFile = File(...),
                          language: str = Form("en"), user=Depends(auth.require_user)):
    auth.rate_limit(client_key(request, "upload"), 15, 60)
    if not has_consent(user):
        raise HTTPException(403, "Please accept the document processing consent first.")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "The file is larger than 5 MB. Please upload a smaller scan.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    mime = (file.content_type or "").split(";")[0].lower()
    name = documents.safe_filename(file.filename)
    looks_pdf = data[:4] == b"%PDF"
    looks_img = data[:3] == b"\xff\xd8\xff" or data[:8] == b"\x89PNG\r\n\x1a\n" or data[:4] == b"RIFF"
    if mime not in ALLOWED_MIME and not (looks_pdf or looks_img):
        raise HTTPException(415, "Only PDF, JPG, PNG or WebP files are accepted.")
    if mime == "application/pdf" or name.lower().endswith(".pdf"):
        if not looks_pdf:
            raise HTTPException(415, "This file is named .pdf but is not a real PDF.")
        ext = ".pdf"
    else:
        ext = Path(name).suffix.lower() if Path(name).suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") else ".jpg"

    langs = ("kan", "hin", "eng") if language in ("kn", "hi") else ("eng",)
    try:
        result = documents.analyze(data, name, "application/pdf" if ext == ".pdf" else mime, langs)
    except Exception as exc:
        log.warning("Document analysis failed: %s", type(exc).__name__)
        raise HTTPException(422, "This file could not be read. Try a clearer scan or a PDF.")

    stored = f"u{user['id']}_{secrets.token_hex(8)}{ext}"
    (db.UPLOAD_DIR / stored).write_bytes(data)
    doc_type = result.get("doc_type") or "other"
    doc_id = db.execute("""INSERT INTO documents (user_id, filename, stored_name, mime, size, doc_type,
                          doc_type_label, extracted, confidence, method, review_status, created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (user["id"], name, stored, mime or "application/octet-stream", len(data),
                         doc_type, DOC_TYPES.get(doc_type, "Other document"),
                         json.dumps(result.get("fields") or {}), result.get("confidence", 0),
                         result.get("method", ""), "needs_review", db.now()))
    db.audit(user["id"], "document_upload", f"{doc_id}:{doc_type}")
    if not result.get("ok"):
        db.notify(user["id"], "Some details could not be read",
                  f"{name}: the scan has little readable text. Please check it by hand.", "warning")
    row = db.one("SELECT * FROM documents WHERE id = ?", (doc_id,))
    row["extracted"] = db.load_json(row["extracted"], {})
    return {"document": document_public(row), "analysis": result}


@app.get("/api/documents")
def list_documents(user=Depends(auth.require_user)):
    return {"items": [document_public(r) for r in user_documents(user["id"])],
            "types": DOC_TYPES}


@app.patch("/api/documents/{doc_id}")
def review_document(doc_id: int, body: DocumentReviewBody, user=Depends(auth.require_user)):
    row = db.one("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, user["id"]))
    if not row:
        raise HTTPException(404, "Document not found.")
    doc_type = body.doc_type if body.doc_type in DOC_TYPES else row["doc_type"]
    fields = body.fields if isinstance(body.fields, dict) else db.load_json(row["extracted"], {})
    status = body.review_status if body.review_status in ("needs_review", "confirmed") else "confirmed"
    db.execute("UPDATE documents SET doc_type = ?, doc_type_label = ?, extracted = ?, review_status = ? "
               "WHERE id = ? AND user_id = ?",
               (doc_type, DOC_TYPES[doc_type], json.dumps(fields), status, doc_id, user["id"]))
    db.audit(user["id"], "document_review", str(doc_id))
    row = db.one("SELECT * FROM documents WHERE id = ?", (doc_id,))
    row["extracted"] = db.load_json(row["extracted"], {})
    return {"document": document_public(row)}


@app.get("/api/documents/{doc_id}/file")
def download_document(doc_id: int, user=Depends(auth.require_user)):
    row = db.one("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, user["id"]))
    if not row:
        raise HTTPException(404, "Document not found.")
    path = db.UPLOAD_DIR / row["stored_name"]
    if not path.exists():
        raise HTTPException(410, "The file was removed by the retention policy.")
    return FileResponse(path, media_type=row["mime"], filename=row["filename"])


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, user=Depends(auth.require_user)):
    row = db.one("SELECT * FROM documents WHERE id = ? AND user_id = ?", (doc_id, user["id"]))
    if not row:
        raise HTTPException(404, "Document not found.")
    try:
        (db.UPLOAD_DIR / row["stored_name"]).unlink(missing_ok=True)
    except OSError:
        pass
    db.execute("DELETE FROM documents WHERE id = ? AND user_id = ?", (doc_id, user["id"]))
    db.audit(user["id"], "document_delete", str(doc_id))
    return {"deleted": True}


# ---------- Readiness and guide ----------
@app.get("/api/schemes/{scheme_id}/readiness")
def scheme_readiness(scheme_id: int, user=Depends(auth.require_user)):
    row = db.one("SELECT * FROM schemes WHERE id = ?", (scheme_id,))
    if not row:
        raise HTTPException(404, "Scheme not found.")
    request_id = agents.new_request_id()
    result = agents.readiness(request_id, row, user_documents(user["id"]), user["id"])
    result["request_id"] = request_id
    result["agent_log"] = agents.request_log(request_id)
    result["application"] = db.one("SELECT * FROM applications WHERE user_id = ? AND scheme_id = ?",
                                   (user["id"], scheme_id))
    return result


@app.get("/api/readiness")
def overall_readiness(user=Depends(auth.require_user)):
    profile = current_profile(user)
    docs = user_documents(user["id"])
    rows = db.query("SELECT s.* FROM schemes s JOIN saved_schemes v ON v.scheme_id = s.id "
                    "WHERE v.user_id = ?", (user["id"],))
    items = []
    for row in rows:
        check = documents.checklist(row["documents"], docs)
        items.append({"scheme_id": row["id"], "name": row["name"],
                      "required": check["required_count"],
                      "ready": check["ready"],
                      "missing": sum(1 for i in check["items"] if i["state"] == "missing"),
                      "review": sum(1 for i in check["items"] if i["state"] == "needs_review")})
    return {"items": items, "documents": len(docs),
            "eligibility": evaluate(profile, {}) if profile else None}


@app.post("/api/combinations")
def combinations(body: CombinationBody, user=Depends(auth.require_user)):
    """Check whether selected schemes can be taken together.

    Two schemes are never called compatible unless a source says so.
    """
    ids = body.scheme_ids[:4]
    rows = [db.one("SELECT * FROM schemes WHERE id = ?", (i,)) for i in ids]
    rows = [r for r in rows if r]
    if len(rows) < 2:
        raise HTTPException(400, "Choose at least two saved schemes.")
    restriction = ("not be receiving", "not availing", "shall not be entitled",
                   "no other scholarship", "one scholarship", "not eligible for any other",
                   "any other scholarship", "duplicate")
    pairs, results = [], []
    for i in range(len(rows)):
        for j in range(i + 1, len(rows)):
            a, b = rows[i], rows[j]
            text = f"{a['eligibility']} {a['documents']}".lower()
            hits = [p for p in restriction if p in text]
            if hits:
                verdict = "likely_incompatible"
                note = ("The scheme text says you must not hold another scholarship. "
                        f'Phrase found: "{hits[0]}".')
            else:
                verdict = "needs_verification"
                note = ("No rule about combining benefits was found in the text we have. "
                        "Only the department can confirm this.")
            results.append({"scheme_a": a["name"], "scheme_b": b["name"], "verdict": verdict,
                            "note": note, "quote": hits[0] if hits else "",
                            "source_a": a["source_url"], "source_b": b["source_url"]})
    return {"pairs": results,
            "disclaimer": "AidBridge cannot decide whether two schemes can be combined. "
                          "Ask the department or the portal before you rely on both."}


# ---------- Deadlines and notifications ----------
@app.get("/api/deadlines")
def deadlines(user=Depends(auth.require_user)):
    profile = current_profile(user)
    rows = db.query("SELECT s.* FROM schemes s JOIN saved_schemes v ON v.scheme_id = s.id "
                    "WHERE v.user_id = ?", (user["id"],))
    items = []
    for row in rows:
        card = discovery.public_scheme(row, profile)
        card["opening_date"] = row["opening_date"]
        card["closing_date"] = row["closing_date"]
        card["deadline_verified_at"] = row["deadline_verified_at"]
        items.append(card)
    open_items = [i for i in items if i["deadline_status"] == "open"]
    closed = [i for i in items if i["deadline_status"] == "closed"]
    unknown = [i for i in items if i["deadline_status"] == "unknown"]
    return {"open": sorted(open_items, key=lambda i: i["closing_date"]),
            "closed": closed, "unknown": unknown,
            "note": "A date is shown only when a source states it. "
                    "Check the official portal before the last date."}


@app.get("/api/notifications")
def notifications(user=Depends(auth.require_user)):
    rows = db.query("SELECT * FROM notifications WHERE user_id = ? ORDER BY id DESC LIMIT 50",
                    (user["id"],))
    return {"items": [{**r, "read": bool(r["read"])} for r in rows],
            "unread": sum(1 for r in rows if not r["read"])}


@app.post("/api/notifications/read")
def mark_read(user=Depends(auth.require_user)):
    db.execute("UPDATE notifications SET read = 1 WHERE user_id = ?", (user["id"],))
    return {"ok": True}


# ---------- Applications ----------
@app.post("/api/applications")
def add_application(body: ApplicationBody, user=Depends(auth.require_user)):
    scheme_name = body.scheme_name
    if body.scheme_id:
        row = db.one("SELECT name FROM schemes WHERE id = ?", (body.scheme_id,))
        if row:
            scheme_name = row["name"]
    if not scheme_name:
        raise HTTPException(400, "Choose a scheme.")
    app_id = db.execute("""INSERT INTO applications (user_id, scheme_id, scheme_name, reference_no,
                          submitted_on, status, status_source, notes, created_at, updated_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?)""",
                        (user["id"], body.scheme_id, scheme_name, body.reference_no,
                         body.submitted_on, body.status, "user_reported", body.notes,
                         db.now(), db.now()))
    db.audit(user["id"], "application_add", scheme_name)
    return {"application": db.one("SELECT * FROM applications WHERE id = ?", (app_id,))}


@app.get("/api/applications")
def list_applications(user=Depends(auth.require_user)):
    rows = db.query("SELECT * FROM applications WHERE user_id = ? ORDER BY id DESC", (user["id"],))
    return {"items": rows,
            "note": "Status is what you entered. AidBridge has no link to government tracking systems."}


@app.patch("/api/applications/{app_id}")
def edit_application(app_id: int, body: ApplicationBody, user=Depends(auth.require_user)):
    row = db.one("SELECT * FROM applications WHERE id = ? AND user_id = ?", (app_id, user["id"]))
    if not row:
        raise HTTPException(404, "Application not found.")
    db.execute("UPDATE applications SET reference_no = ?, submitted_on = ?, status = ?, notes = ?, "
               "updated_at = ? WHERE id = ? AND user_id = ?",
               (body.reference_no or row["reference_no"], body.submitted_on or row["submitted_on"],
                body.status or row["status"], body.notes or row["notes"], db.now(), app_id, user["id"]))
    return {"application": db.one("SELECT * FROM applications WHERE id = ?", (app_id,))}


# ---------- Agent log ----------
@app.get("/api/agent-runs/{request_id}")
def agent_log(request_id: str, request: Request, user=Depends(auth.user_from_header)):
    auth.rate_limit(client_key(request, "agent-log"), 60, 60)
    return {"request_id": request_id, "runs": agents.request_log(request_id)}


# ---------- Admin ----------
class AdminSchemeBody(BaseModel):
    verification_status: str | None = None
    name: str | None = None
    department: str | None = None
    eligibility: str | None = None
    documents: str | None = None
    benefits: str | None = None
    closing_date: str | None = None
    application_process: str | None = None
    verification_note: str | None = None


@app.get("/api/admin/schemes")
def admin_schemes(status: str = "", user=Depends(auth.require_admin)):
    rows = db.query("SELECT * FROM schemes ORDER BY updated_at DESC LIMIT 300")
    if status:
        rows = [r for r in rows if r["verification_status"] == status]
    return {"items": [{"id": r["id"], "name": r["name"], "department": r["department"],
                       "source_url": r["source_url"], "official": bool(r["official"]),
                       "verification_status": r["verification_status"],
                       "verification_note": r["verification_note"],
                       "closing_date": r["closing_date"], "updated_at": r["updated_at"]}
                      for r in rows]}


@app.patch("/api/admin/schemes/{scheme_id}")
def admin_edit(scheme_id: int, body: AdminSchemeBody, user=Depends(auth.require_admin)):
    row = db.one("SELECT * FROM schemes WHERE id = ?", (scheme_id,))
    if not row:
        raise HTTPException(404, "Scheme not found.")
    allowed = {"verified_source", "needs_verification", "rejected"}
    status = body.verification_status if body.verification_status in allowed else row["verification_status"]
    data = body.model_dump(exclude_none=True)
    values = {k: data.get(k, row[k]) for k in
              ("name", "department", "eligibility", "documents", "benefits", "application_process")}
    db.execute("""UPDATE schemes SET name=?, department=?, eligibility=?, documents=?, benefits=?,
                  application_process=?, closing_date=?, verification_status=?, verification_note=?,
                  verified_at=?, updated_at=? WHERE id=?""",
               (values["name"], values["department"], values["eligibility"], values["documents"],
                values["benefits"], values["application_process"], data.get("closing_date", row["closing_date"]),
                status, data.get("verification_note", row["verification_note"]), db.now(), db.now(), scheme_id))
    db.audit(user["id"], "admin_scheme_edit", str(scheme_id))
    return {"scheme": {"id": scheme_id, "verification_status": status}}


@app.get("/api/admin/health")
def admin_health(user=Depends(auth.require_admin)):
    runs = db.query("SELECT agent, status, AVG(duration_ms) AS avg_ms, COUNT(*) AS n FROM agent_runs "
                    "GROUP BY agent, status")
    sources = db.query("SELECT ok, COUNT(*) AS n FROM source_checks GROUP BY ok")
    return {"agents": runs, "sources": sources,
            "schemes": (db.one("SELECT COUNT(*) AS n FROM schemes") or {}).get("n", 0),
            "users": (db.one("SELECT COUNT(*) AS n FROM users") or {}).get("n", 0),
            "documents": (db.one("SELECT COUNT(*) AS n FROM documents") or {}).get("n", 0),
            "storage": {"uploads_dir": str(db.UPLOAD_DIR), "db": str(db.DB_PATH)},
            "ocr": documents.ocr_status()}


# ---------- Legacy: profile from a PDF ----------
@app.post("/api/profile/pdf")
async def profile_from_pdf(request: Request, file: UploadFile = File(...),
                           user=Depends(auth.user_from_header)):
    """Read a profile PDF. Scanned pages go through OCR when it is installed."""
    auth.rate_limit(client_key(request, "profile-pdf"), 10, 60)
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "PDF is larger than 5 MB.")
    if not (file.filename or "").lower().endswith(".pdf") or data[:4] != b"%PDF":
        raise HTTPException(400, "Please upload a real PDF file.")
    try:
        result = documents.analyze(data, file.filename, "application/pdf")
    except Exception:
        raise HTTPException(400, "This file is not a valid PDF, or it is password-protected.")
    fields = result.get("fields") or {}
    profile = {
        "name": fields.get("name", ""), "age": "", "state": "",
        "district": "", "annual_income": fields.get("annual_income", ""),
        "occupation": "", "category": fields.get("caste_category", ""),
        "education_level": "", "query": "",
    }
    return {"filename": file.filename, "pages": result.get("pages", 0),
            "text": (result.get("text") or "")[:4000], "profile": profile,
            "method": result.get("method", ""), "confidence": result.get("confidence", 0),
            "notes": result.get("notes", []), "ok": result.get("ok", False)}


@app.get("/api/portals")
def portals():
    return {"items": discovery.PORTALS,
            "note": "These are official entry points. AidBridge does not submit applications for you."}


# ---------- Translation of result text ----------
@app.post("/api/translate")
def post_translate(body: TranslateBody, request: Request, user=Depends(auth.require_user)):
    """Translate official English text into Kannada or Hindi.

    The result is machine translated. The official English page stays the source.
    """
    auth.rate_limit(client_key(request, "translate"), 120, 60)
    texts = [t.strip()[:1200] for t in body.texts[:60] if t and t.strip()]
    if not texts or body.lang == "en":
        return {"lang": body.lang, "provider": "",
                "items": [{"source": t, "text": t, "ok": True} for t in texts]}
    items, provider = translate.translate_texts(texts, body.lang)
    return {"lang": body.lang, "provider": provider, "items": items}


# ---------- Smart eligibility checker ----------
@app.post("/api/eligibility/check")
def eligibility_check(body: EligibilityBody, request: Request, user=Depends(auth.require_user)):
    """Compare the details with the rules read from official pages.

    The details are used once and are not stored, unless `remember` is true.
    """
    auth.rate_limit(client_key(request, "eligibility"), 20, 60)
    details = body.model_dump(exclude_none=True)
    details.pop("remember", None)
    result = checker.check(details)
    result["profile"] = checker.clean_profile(details)
    if body.remember:
        clean = {k: v for k, v in checker.clean_profile(details).items() if v not in (None, "")}
        db.execute("INSERT INTO profiles (user_id, data, updated_at) VALUES (?,?,?) "
                   "ON CONFLICT(user_id) DO UPDATE SET data=excluded.data, updated_at=excluded.updated_at",
                   (user["id"], json.dumps(clean), db.now()))
        db.audit(user["id"], "eligibility_save", ",".join(clean))
        result["saved"] = True
    else:
        result["saved"] = False
    return result


@app.delete("/api/eligibility/details")
def clear_eligibility_details(user=Depends(auth.require_user)):
    """Remove the saved details and the saved check inputs of this user."""
    db.execute("DELETE FROM profiles WHERE user_id = ?", (user["id"],))
    db.audit(user["id"], "eligibility_details_clear")
    return {"cleared": True}


# ---------- Admin: rule approval and refresh ----------
class RuleStatusBody(BaseModel):
    status: str


@app.get("/api/admin/rules")
def admin_rules(status: str = "", limit: int = 100, user=Depends(auth.require_admin)):
    sql = ("SELECT r.*, s.name AS scheme_name, s.verification_status FROM scheme_rules r "
           "JOIN schemes s ON s.id = r.scheme_id")
    params = ()
    if status:
        sql += " WHERE r.status = ?"
        params = (status,)
    rows = db.query(sql + " ORDER BY r.id DESC LIMIT ?", params + (max(1, min(limit, 300)),))
    return {"items": [{"id": r["id"], "scheme_id": r["scheme_id"], "scheme_name": r["scheme_name"],
                       "field": r["field"], "expected": rules.read_expected(r), "quote": r["quote"],
                       "source_url": r["source_url"], "status": r["status"],
                       "approval_required": rules.approval_required(),
                       "retrieved_at": r["retrieved_at"]} for r in rows]}


@app.patch("/api/admin/rules/{rule_id}")
def admin_rule_status(rule_id: int, body: RuleStatusBody, user=Depends(auth.require_admin)):
    if not db.one("SELECT id FROM scheme_rules WHERE id = ?", (rule_id,)):
        raise HTTPException(404, "Rule not found.")
    if not rules.set_status(rule_id, body.status):
        raise HTTPException(400, "Status must be approved, pending or rejected.")
    db.audit(user["id"], "admin_rule_status", f"{rule_id}:{body.status}")
    return {"rule_id": rule_id, "status": body.status}


@app.post("/api/admin/schemes/{scheme_id}/rules")
def admin_extract_rules(scheme_id: int, user=Depends(auth.require_admin)):
    """Read the stored official text again and add the new rules."""
    row = db.one("SELECT * FROM schemes WHERE id = ?", (scheme_id,))
    if not row:
        raise HTTPException(404, "Scheme not found.")
    added = rules.sync(scheme_id, db.load_json(row["criteria"], {}), row["eligibility"],
                       row["source_url"], row["jurisdiction"])
    db.audit(user["id"], "admin_rules_extract", f"{scheme_id}:{added}")
    return {"added": added, "rules": rules.public_rows(scheme_id)}


@app.post("/api/admin/refresh")
def admin_refresh(user=Depends(auth.require_admin)):
    """Open the official pages now, instead of waiting for the timer."""
    result = checker.refresh_due(limit=12)
    db.audit(user["id"], "admin_refresh", str(result))
    return result
