"""Scheme discovery from official public pages, plus storage and lookup.

The AI only reads the search results. It never decides eligibility, and every
card keeps the URL it came from. A scheme with no official source is marked
"needs_verification" and never shown as confirmed.
"""
import hashlib
import json
import logging
import re
from datetime import datetime, timezone
from urllib.parse import urlparse

import requests

from . import db, rules
from .config import env, llm_configured
from .eligibility import evaluate

log = logging.getLogger("aidbridge.discovery")

OFFICIAL_DOMAINS = ["myscheme.gov.in", "gov.in", "nic.in"]
NOT_FOUND = "Not stated in source - check the official page."

# Official entry points. These are portals, not scheme records.
PORTALS = [
    {"name": "myScheme (national scheme finder)", "url": "https://www.myscheme.gov.in/",
     "why": "Official national scheme discovery portal."},
    {"name": "National Scholarship Portal", "url": "https://scholarships.gov.in/",
     "why": "Central scholarships and application portal."},
    {"name": "Karnataka State Scholarship Portal", "url": "https://ssp.postmatric.karnataka.gov.in/",
     "why": "Karnataka post-matric scholarship applications."},
    {"name": "Karnataka Government", "url": "https://karnataka.gov.in/",
     "why": "State department notices and circulars."},
    {"name": "Ministry of Education", "url": "https://www.education.gov.in/",
     "why": "Central education schemes."},
    {"name": "Ministry of Social Justice and Empowerment", "url": "https://socialjustice.gov.in/",
     "why": "SC, OBC and disability welfare schemes."},
    {"name": "Ministry of Tribal Affairs", "url": "https://tribal.nic.in/",
     "why": "ST scholarships and welfare schemes."},
    {"name": "Ministry of Minority Affairs", "url": "https://minorityaffairs.gov.in/",
     "why": "Minority scholarships."},
]


def is_official(url):
    host = (urlparse(url or "").hostname or "").lower()
    return host.endswith(".gov.in") or host.endswith(".nic.in") or host in ("gov.in", "nic.in")


def fingerprint(name, department):
    raw = re.sub(r"[^a-z0-9]+", "", f"{name}{department}".lower())
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


LLM_PROMPT = """You help Indian citizens find government schemes. Report only what the sources say.
Citizen profile: {profile}
Sources (JSON): {sources}

Read the sources and list each distinct government scheme they describe.
Rules:
- Never invent facts, amounts, deadlines, documents, departments or links.
- If a detail is missing, write "{missing}".
- Use simple English. Do not decide eligibility. Copy only rules a source states.
- "apply_url" must be one of the source URLs; otherwise use "".
- Dates only in YYYY-MM-DD, and only when the source states them; otherwise "".
- "level" is "central" or "state" when the source shows it, else "".
- "state" is the state name for a state scheme, else "".

"criteria" keys: min_age (number|null), max_age (number|null), max_income (yearly rupees, number|null),
gender (list like ["female"] or []), states (list or []), occupations (list of lowercase words or []),
education_levels (list or []), categories (list like ["sc","st","obc"] or []).

Return JSON:
{{"schemes": [{{"name": "", "department": "", "description": "", "benefits": "", "eligibility": "",
"documents": "", "application_process": "", "apply_url": "", "level": "", "state": "",
"opening_date": "", "closing_date": "", "deadline_source": "", "source_index": 0,
"match_reason": "", "criteria": {{}}}}]}}"""


def today():
    return datetime.now(timezone.utc).date().isoformat()


def _clean_date(value):
    text = str(value or "").strip()
    return text if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else ""


def card_from_ai(item, results):
    index = item.get("source_index")
    if not isinstance(index, int) or not 0 <= index < len(results):
        return None
    source = results[index]
    url = source["url"]
    urls = {r["url"] for r in results}
    apply_url = item.get("apply_url") if item.get("apply_url") in urls else ""
    clever = dict((k, item.get(k) or NOT_FOUND) for k in
                  ("name", "department", "description", "benefits", "eligibility",
                   "documents", "application_process"))
    clever.update({
        "apply_url": apply_url or url,
        "source_url": url,
        "official": is_official(url),
        "level": (item.get("level") or "").lower(),
        "state": item.get("state") or "",
        "opening_date": _clean_date(item.get("opening_date")),
        "closing_date": _clean_date(item.get("closing_date")),
        "deadline_source": item.get("deadline_source") or "",
        "criteria": item.get("criteria") if isinstance(item.get("criteria"), dict) else {},
        "match_reason": item.get("match_reason") or "",
        "search_date": (source.get("published_date") or "")[:10] or today(),
        "source_title": source.get("title", ""),
    })
    return clever


def raw_card(result):
    """Card built from a search result alone, when no AI summary is available."""
    url = result["url"]
    return {
        "name": result.get("title", "Untitled result"),
        "department": NOT_FOUND,
        "description": (result.get("content") or "")[:400],
        "benefits": NOT_FOUND, "eligibility": NOT_FOUND, "documents": NOT_FOUND,
        "application_process": NOT_FOUND, "apply_url": url, "source_url": url,
        "official": is_official(url), "level": "", "state": "", "opening_date": "",
        "closing_date": "", "deadline_source": "", "criteria": {}, "match_reason": "",
        "search_date": (result.get("published_date") or "")[:10] or today(),
        "source_title": result.get("title", ""),
    }


def save_scheme(card):
    """Insert or refresh one scheme. Duplicate names from two sources merge."""
    fp = fingerprint(card["name"], card.get("department") if card.get("department") != NOT_FOUND else "")
    existing = db.one("SELECT * FROM schemes WHERE fingerprint = ?", (fp,))
    verified = card.get("official")
    status = "verified_source" if verified else "needs_verification"
    note = ("Details are copied from a government source. Confirm them on the page before you apply."
            if verified else "This source is not a government website. Confirm the scheme on an official portal.")
    if card.get("official") and not card.get("criteria"):
        note = "No eligibility rules could be read. Open the official page to check the rules."
    stamp = db.now()
    fields = ("name", "department", "description", "benefits", "eligibility", "documents",
              "application_process", "apply_url", "source_url")
    values = {k: str(card.get(k) or "") for k in fields}
    if existing:
        # Keep the older verified text when the new text is empty.
        merged = {k: (values[k] if values[k] and values[k] != NOT_FOUND else existing[k]) for k in fields}
        db.execute("""UPDATE schemes SET name=?, department=?, description=?, benefits=?, eligibility=?,
                      documents=?, application_process=?, apply_url=?, source_url=?, official=?,
                      jurisdiction=?, education_level=?, criteria=?, opening_date=?, closing_date=?,
                      deadline_source=?, verification_status=?, verification_note=?, updated_at=?
                      WHERE id=?""",
                   (merged["name"], merged["department"], merged["description"], merged["benefits"],
                    merged["eligibility"], merged["documents"], merged["application_process"],
                    merged["apply_url"], merged["source_url"], int(bool(card.get("official"))),
                    card.get("state") or "", card.get("level") or "",
                    json.dumps(card.get("criteria") or {}),
                    card.get("opening_date") or existing["opening_date"],
                    card.get("closing_date") or existing["closing_date"],
                    card.get("deadline_source") or existing["deadline_source"],
                    status, note, stamp, existing["id"]))
        rules.sync(existing["id"], card.get("criteria") or {}, merged["eligibility"],
                   merged["source_url"], card.get("state") or "")
        return existing["id"]
    scheme_id = db.execute("""INSERT INTO schemes (fingerprint, name, department, description, benefits,
                         eligibility, documents, application_process, apply_url, source_url, official,
                         jurisdiction, education_level, criteria, opening_date, closing_date,
                         deadline_source, verification_status, verification_note, created_at, updated_at)
                         VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (fp, values["name"], values["department"], values["description"], values["benefits"],
                       values["eligibility"], values["documents"], values["application_process"],
                       values["apply_url"], values["source_url"], int(bool(card.get("official"))),
                       card.get("state") or "", card.get("level") or "",
                       json.dumps(card.get("criteria") or {}), card.get("opening_date") or None,
                       card.get("closing_date") or None, card.get("deadline_source") or "",
                       status, note, stamp, stamp))
    rules.sync(scheme_id, card.get("criteria") or {}, values["eligibility"],
               values["source_url"], card.get("state") or "")
    return scheme_id


def public_scheme(row, profile=None):
    """Shape one database row for the API and add the eligibility check."""
    criteria = db.load_json(row["criteria"], {})
    check = evaluate(profile or {}, criteria)
    if row["verification_status"] != "verified_source" and check["status"] in ("eligible", "potential"):
        check["status"] = "verify"
        check["reasons"].append("The source is not verified as official, so the result needs checking.")
    if row["closing_date"] and row["closing_date"] < today():
        check["reasons"].append(f"The stated closing date ({row['closing_date']}) has passed.")
    return {
        "id": row["id"], "name": row["name"], "department": row["department"],
        "description": row["description"], "benefits": row["benefits"],
        "eligibility": row["eligibility"], "documents": row["documents"],
        "application_process": row["application_process"], "apply_url": row["apply_url"],
        "source_url": row["source_url"], "official": bool(row["official"]),
        "level": row["education_level"], "state": row["jurisdiction"], "criteria": criteria,
        "opening_date": row["opening_date"], "closing_date": row["closing_date"],
        "deadline_verified_at": row["deadline_verified_at"],
        "deadline_status": deadline_status(row),
        "verification_status": row["verification_status"],
        "verification_note": row["verification_note"],
        "verified_at": row["verified_at"],
        "source_status": row["source_status"],
        "last_checked_at": row["last_checked_at"],
        "category": check["status"], "eligibility_check": check,
    }


def deadline_status(row):
    if not row["closing_date"]:
        return "unknown"
    return "closed" if row["closing_date"] < today() else "open"


def get_scheme(scheme_id, profile=None):
    row = db.one("SELECT * FROM schemes WHERE id = ?", (scheme_id,))
    return public_scheme(row, profile) if row else None


# ---------- Source checks (cheap, cached) ----------
_check_cache = {}


def check_source(url):
    """One short request to confirm the page exists. Cached for an hour."""
    if not url:
        return {"ok": False, "status_code": None, "error": "No source URL."}
    cached = _check_cache.get(url)
    now = datetime.now(timezone.utc).timestamp()
    if cached and now - cached["at"] < 3600:
        return cached["value"]
    value = {"ok": False, "status_code": None, "error": ""}
    try:
        r = requests.get(url, timeout=10, allow_redirects=True,
                         headers={"User-Agent": "AidBridge/2.0 (source check)"})
        value = {"ok": r.status_code < 400, "status_code": r.status_code, "error": ""}
    except requests.RequestException as exc:
        value = {"ok": False, "status_code": None, "error": type(exc).__name__}
    _check_cache[url] = {"at": now, "value": value}
    return value


def record_source_check(scheme_id, url, result):
    db.execute("INSERT INTO source_checks (scheme_id, url, ok, status_code, checked_at) VALUES (?,?,?,?,?)",
               (scheme_id, url, int(result["ok"]), result["status_code"], db.now()))


def search_local(profile, limit=30):
    """Find saved schemes that match the profile words. No network needed."""
    rows = db.query("SELECT * FROM schemes ORDER BY updated_at DESC LIMIT 200")
    words = [str(profile.get(k) or "").lower() for k in
             ("state", "education_level", "category", "occupation", "query")]
    words = [w for w in words if len(w) > 2]
    def score(row):
        text = f"{row['name']} {row['description']} {row['eligibility']} {row['jurisdiction']}".lower()
        return sum(1 for w in words if w in text)
    rows.sort(key=score, reverse=True)
    picked = [r for r in rows if score(r) > 0][:limit] or rows[:limit]
    return [public_scheme(r, profile) for r in picked]
