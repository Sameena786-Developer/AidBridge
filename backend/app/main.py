"""AidBridge - Module 1: Scheme Discovery API."""
import io
import json
import os
import re
from datetime import datetime, timezone

import requests
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pypdf import PdfReader

load_dotenv()


def env(key, default=""):
    return os.getenv(key, default).strip()


app = FastAPI(title="AidBridge Scheme Discovery API", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=env("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])

MYSCHEME = "https://www.myscheme.gov.in"
OFFICIAL_DOMAINS = ["myscheme.gov.in", "gov.in", "nic.in"]
CATEGORIES = ("potential", "verify", "other")
NOT_FOUND = "Not stated in source - check the official page."


class SchemeQuery(BaseModel):
    query: str = "Government schemes"
    state: str | None = None
    district: str | None = None
    age: int | None = None
    annual_income: float | None = None
    occupation: str | None = None
    category: str | None = None
    education_level: str | None = None
    name: str | None = None


def http_error(e):
    """Short error text that never includes URLs (which may contain keys)."""
    code = getattr(getattr(e, "response", None), "status_code", None)
    return f"HTTP {code}" if code else "network error"


# ---------- AI (Gemini or OpenAI, via plain REST) ----------
def llm_configured():
    return bool(env("GEMINI_API_KEY") or env("OPENAI_API_KEY"))


def ask_llm(prompt):
    """Send a prompt, get JSON back. Returns None when no AI key is set."""
    if env("GEMINI_API_KEY"):
        model = env("GEMINI_MODEL", "gemini-2.5-flash")
        r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                          headers={"x-goog-api-key": env("GEMINI_API_KEY")},
                          json={"contents": [{"parts": [{"text": prompt}]}],
                                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
                          timeout=90)
        r.raise_for_status()
        text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
    elif env("OPENAI_API_KEY"):
        r = requests.post("https://api.openai.com/v1/chat/completions",
                          headers={"Authorization": f"Bearer {env('OPENAI_API_KEY')}"},
                          json={"model": env("OPENAI_MODEL", "gpt-4o-mini"), "temperature": 0.1,
                                "response_format": {"type": "json_object"},
                                "messages": [{"role": "user", "content": prompt}]},
                          timeout=90)
        r.raise_for_status()
        text = r.json()["choices"][0]["message"]["content"]
    else:
        return None
    return json.loads(text.strip().removeprefix("```json").removesuffix("```"))


# ---------- External sources ----------
def tavily_search(query, domains=None):
    body = {"query": query, "search_depth": "advanced", "max_results": 8}
    if domains:
        body["include_domains"] = domains
    r = requests.post("https://api.tavily.com/search", json=body, timeout=45,
                      headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"})
    r.raise_for_status()
    return r.json().get("results", [])


def datagov_records(state):
    key, resource = env("DATAGOV_API_KEY"), env("DATAGOV_RESOURCE_ID")
    if not key or not resource:
        return {"status": "not_configured",
                "message": "Add DATAGOV_API_KEY and DATAGOV_RESOURCE_ID to backend/.env to show data.gov.in data."}
    params = {"api-key": key, "format": "json", "limit": 10}
    if env("DATAGOV_STATE_FIELD") and state:
        params[f"filters[{env('DATAGOV_STATE_FIELD')}]"] = state
    try:
        r = requests.get(f"https://api.data.gov.in/resource/{resource}", params=params, timeout=30)
        r.raise_for_status()
        d = r.json()
    except (requests.RequestException, ValueError) as e:
        return {"status": "error", "message": f"data.gov.in request failed ({http_error(e)})."}
    return {"status": "ok", "title": d.get("title", "data.gov.in dataset"), "total": d.get("total", 0),
            "fields": [f.get("id") for f in d.get("field", [])], "records": d.get("records", [])[:10],
            "source_url": "https://data.gov.in", "resource_id": resource}


# ---------- Scheme cards ----------
def is_official(url):
    return any(d in url for d in (".gov.in", ".nic.in"))


def build_schemes(profile, results, searched_at, warnings):
    if not results:
        return []
    urls = {r["url"] for r in results}
    date = lambda r: (r.get("published_date") or searched_at)[:10]
    ai = None
    if llm_configured():
        sources = [{"index": i, "title": r.get("title", ""), "url": r["url"], "text": r.get("content", "")[:1500]}
                   for i, r in enumerate(results)]
        prompt = f"""You help Indian citizens find government schemes.
Citizen profile: {json.dumps(profile)}
Search results: {json.dumps(sources)}

Using ONLY the search results, list each distinct government scheme they describe.
Rules: never invent facts, amounts, documents or links. If a detail is missing write "{NOT_FOUND}".
Use simple language. Never say the citizen IS eligible - only "may match".
category: "potential" if the source's stated criteria appear to fit the profile,
"verify" if criteria are unclear or partly fit, "other" if related but not a clear fit.
Return JSON: {{"schemes": [{{"name": "", "department": "", "description": "", "benefits": "",
"eligibility": "", "documents": "", "application_process": "", "apply_url": "",
"source_index": 0, "category": "potential|verify|other", "match_reason": ""}}]}}"""
        try:
            ai = ask_llm(prompt)
        except Exception:
            warnings.append("AI summary failed, so raw search results are shown instead.")
    else:
        warnings.append("No AI key set (GEMINI_API_KEY or OPENAI_API_KEY), so raw search results are shown.")

    cards = []
    if ai:
        for s in ai.get("schemes", []):
            i = s.get("source_index")
            if not isinstance(i, int) or not 0 <= i < len(results):
                continue  # drop anything not tied to a real source
            url = results[i]["url"]
            cat = s.get("category") if s.get("category") in CATEGORIES else "other"
            if cat == "potential" and not is_official(url):
                cat = "verify"  # unofficial source -> needs verification
            cards.append({k: s.get(k) or NOT_FOUND for k in
                          ("name", "department", "description", "benefits", "eligibility",
                           "documents", "application_process")} | {
                "match_reason": s.get("match_reason", ""), "category": cat, "source_url": url,
                "apply_url": s.get("apply_url") if s.get("apply_url") in urls else url,
                "official": is_official(url), "search_date": date(results[i])})
        return cards
    return [{"name": r.get("title", "Untitled"), "department": NOT_FOUND,
             "description": r.get("content", "")[:400], "benefits": NOT_FOUND, "eligibility": NOT_FOUND,
             "documents": NOT_FOUND, "application_process": NOT_FOUND, "match_reason": "",
             "category": "verify" if is_official(r["url"]) else "other", "source_url": r["url"],
             "apply_url": r["url"], "official": is_official(r["url"]), "search_date": date(r)} for r in results]


# ---------- Endpoints ----------
@app.get("/api/health")
def health():
    return {"status": "ok", "configured": {
        "tavily": bool(env("TAVILY_API_KEY")), "llm": llm_configured(),
        "datagov": bool(env("DATAGOV_API_KEY") and env("DATAGOV_RESOURCE_ID"))}}


@app.post("/api/profile/pdf")
async def profile_from_pdf(file: UploadFile = File(...)):
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(400, "Please upload a PDF file.")
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "PDF is larger than 5 MB.")
    try:
        reader = PdfReader(io.BytesIO(data))
        text = "\n".join((p.extract_text() or "") for p in reader.pages[:10]).strip()
    except Exception:
        raise HTTPException(400, "This file is not a valid PDF, or it is password-protected.")
    if len(text) < 20:
        raise HTTPException(422, "No readable text found. This looks like a scanned or image PDF. "
                                 "OCR is not supported, so please fill in the form manually.")

    grab = lambda p: (m.group(1).strip() if (m := re.search(p, text, re.I)) else "")
    profile = {
        "name": grab(r"\bname\s*[:\-]\s*([A-Za-z .]{2,40})"),
        "age": grab(r"\bage\s*[:\-]?\s*(\d{1,3})"),
        "state": grab(r"\bstate\s*[:\-]\s*([A-Za-z &]{2,40})"),
        "district": grab(r"\bdistrict\s*[:\-]\s*([A-Za-z ]{2,30})"),
        "annual_income": grab(r"income[^\d\n]{0,25}([\d,]{3,})").replace(",", ""),
        "occupation": grab(r"\boccupation\s*[:\-]\s*([A-Za-z ]{2,30})"),
        "category": next((c for c in ("OBC", "SC", "ST", "EWS", "General") if re.search(rf"\b{c}\b", text)), ""),
        "education_level": grab(r"(?:education|qualification)\s*[:\-]\s*([A-Za-z0-9 .()]{2,40})"),
        "query": "",
    }
    method = "pattern matching"
    try:
        ai = ask_llm(f"Extract these fields from the text as JSON with string values, empty string if absent. "
                     f"Do not guess. annual_income as digits only. Fields: {list(profile)}. "
                     f"'query' = the scheme need described, if any.\nText:\n{text[:6000]}")
        if ai:
            profile = {k: str(ai.get(k) or profile[k]) for k in profile}
            method = "AI"
    except Exception:
        pass
    return {"filename": file.filename, "pages": len(reader.pages), "text": text[:4000],
            "profile": profile, "method": method}


@app.post("/api/schemes/search")
def search_schemes(q: SchemeQuery):
    warnings, results = [], []
    searched_at = datetime.now(timezone.utc).isoformat()
    profile = q.model_dump(exclude_none=True, exclude={"name"})
    query = " ".join(str(x) for x in [q.query, "government scheme India", q.state, q.occupation,
                                      q.category, q.education_level] if x)

    if not env("TAVILY_API_KEY"):
        warnings.append("Live search is off: add TAVILY_API_KEY to backend/.env.")
    else:
        try:
            results = tavily_search(query, OFFICIAL_DOMAINS)  # official domains first
            if len(results) < 4:
                seen = {r["url"] for r in results}
                results += [r for r in tavily_search(query) if r["url"] not in seen]
        except requests.RequestException as e:
            warnings.append(f"Tavily search failed ({http_error(e)}).")

    schemes = build_schemes(profile, results[:10], searched_at, warnings)
    pick = lambda c: [s for s in schemes if s["category"] == c]
    return {
        "profile": profile, "search_query": query, "searched_at": searched_at,
        "potential_matches": pick("potential"), "needs_verification": pick("verify"), "other_relevant": pick("other"),
        "datagov": datagov_records(q.state),
        "myscheme": {"portal": MYSCHEME, "search_url": f"{MYSCHEME}/search",
                     "note": "myScheme has no documented public API. Use the portal to verify schemes."},
        "warnings": warnings,
        "disclaimer": "These are possible matches from public sources, not confirmed eligibility. "
                      "Always confirm with the official department before applying.",
    }
