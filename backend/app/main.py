"""AidBridge - Module 1: Scheme Discovery API."""
import io
import json
import logging
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone

import requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from pypdf import PdfReader

from . import datagov
from .config import (configuration_summary, env, gemini_models, llm_configured,
                     openai_model, print_configuration_status)
from .eligibility import evaluate

log = logging.getLogger("aidbridge")

MYSCHEME = "https://www.myscheme.gov.in"
OFFICIAL_DOMAINS = ["myscheme.gov.in", "gov.in", "nic.in"]
GROUPS = ("eligible", "potential", "verify", "not_eligible", "other")
NOT_FOUND = "Not stated in source - check the official page."


@asynccontextmanager
async def lifespan(_app):
    print_configuration_status()
    yield


app = FastAPI(title="AidBridge Scheme Discovery API", version="1.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=env("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_methods=["*"], allow_headers=["*"])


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
    name: str | None = None


def http_error(e):
    """Short error text that never includes URLs (which may contain keys)."""
    code = getattr(getattr(e, "response", None), "status_code", None)
    return f"HTTP {code}" if code else "network error"


# ---------- AI (Gemini first, OpenAI as fallback, via plain REST) ----------
class LLMUnavailable(Exception):
    """AI could not answer. The message has status codes only, never keys."""


class ModelMissing(Exception):
    """This Gemini model name is not open to the key's account."""


def _json_from(text):
    return json.loads(text.strip().removeprefix("```json").removesuffix("```"))


def _gemini(prompt, model):
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      headers={"x-goog-api-key": env("GEMINI_API_KEY")},
                      json={"contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"}},
                      timeout=90)
    if r.status_code == 404 and "model" in r.text.lower():
        raise ModelMissing(model)
    r.raise_for_status()
    return _json_from(r.json()["candidates"][0]["content"]["parts"][0]["text"])


def _openai(prompt):
    r = requests.post("https://api.openai.com/v1/chat/completions",
                      headers={"Authorization": f"Bearer {env('OPENAI_API_KEY')}"},
                      json={"model": openai_model(), "temperature": 0.1,
                            "response_format": {"type": "json_object"},
                            "messages": [{"role": "user", "content": prompt}]},
                      timeout=90)
    r.raise_for_status()
    return _json_from(r.json()["choices"][0]["message"]["content"])


def ask_llm(prompt):
    """Send a prompt, get JSON back. Returns None when no AI key is set.

    Gemini is tried with the configured model, then the fallback names.
    If Gemini cannot answer, OpenAI is tried when its key is set.
    """
    problems = []
    if env("GEMINI_API_KEY"):
        for model in gemini_models():
            try:
                return _gemini(prompt, model)
            except ModelMissing:
                problems.append(f"Gemini model {model} is not available")
            except (requests.RequestException, ValueError, KeyError, IndexError) as e:
                problems.append(f"Gemini failed ({http_error(e)})")
                break
    if env("OPENAI_API_KEY"):
        try:
            return _openai(prompt)
        except (requests.RequestException, ValueError, KeyError, IndexError) as e:
            problems.append(f"OpenAI failed ({http_error(e)})")
    if problems:
        log.warning("AI providers failed: %s", "; ".join(problems))
        raise LLMUnavailable("; ".join(problems))
    return None


# ---------- External sources ----------
def tavily_search(query, domains=None):
    body = {"query": query, "search_depth": "advanced", "max_results": 8}
    if domains:
        body["include_domains"] = domains
    r = requests.post("https://api.tavily.com/search", json=body, timeout=45,
                      headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"})
    r.raise_for_status()
    return r.json().get("results", [])


# ---------- Scheme cards ----------
def is_official(url):
    return any(d in url for d in (".gov.in", ".nic.in"))


LLM_PROMPT = """You help Indian citizens find government schemes.
Citizen profile: {profile}
Search results: {sources}

Using ONLY the search results, list each distinct government scheme they describe.
Rules: never invent facts, amounts, documents or links. If a detail is missing write "{missing}".
Use simple language. Do not decide who is eligible. Only report rules that a source states.

In "criteria" copy only the rules the source states, else use null or an empty list:
min_age (number|null), max_age (number|null), max_income (yearly rupees as number|null),
gender ("female"|"male"|null), states (list of state names or []),
occupations (list of lowercase words like ["farmer"] or []),
education_levels (list or []), categories (list like ["sc","st"] or []).

Return JSON: {{"schemes": [{{"name": "", "department": "", "description": "", "benefits": "",
"eligibility": "", "documents": "", "application_process": "", "apply_url": "",
"source_index": 0, "match_reason": "", "criteria": {{}}}}]}}"""


def build_schemes(profile, results, searched_at, warnings):
    if not results:
        return []
    urls = {r["url"] for r in results}
    date = lambda r: (r.get("published_date") or searched_at)[:10]
    ai = None
    if llm_configured():
        sources = [{"index": i, "title": r.get("title", ""), "url": r["url"], "text": r.get("content", "")[:1500]}
                   for i, r in enumerate(results)]
        prompt = LLM_PROMPT.format(profile=json.dumps(profile), sources=json.dumps(sources), missing=NOT_FOUND)
        try:
            ai = ask_llm(prompt)
        except LLMUnavailable as e:
            warnings.append(f"AI summary failed ({e}), so raw search results are shown instead.")
    else:
        warnings.append("No AI key set (GEMINI_API_KEY or OPENAI_API_KEY), so raw search results are shown.")

    cards = []
    if ai:
        for s in ai.get("schemes", []):
            i = s.get("source_index")
            if not isinstance(i, int) or not 0 <= i < len(results):
                continue  # drop anything not tied to a real source
            url = results[i]["url"]
            check = evaluate(profile, s.get("criteria"))
            category = check["status"]
            if category in ("eligible", "potential") and not is_official(url):
                category = "verify"  # unofficial source -> needs verification
            cards.append({k: s.get(k) or NOT_FOUND for k in
                          ("name", "department", "description", "benefits", "eligibility",
                           "documents", "application_process")} | {
                "match_reason": s.get("match_reason", ""), "category": category,
                "eligibility_check": check, "criteria": s.get("criteria") or {},
                "source_url": url, "apply_url": s.get("apply_url") if s.get("apply_url") in urls else url,
                "official": is_official(url), "search_date": date(results[i])})
        return cards
    return [{"name": r.get("title", "Untitled"), "department": NOT_FOUND,
             "description": r.get("content", "")[:400], "benefits": NOT_FOUND, "eligibility": NOT_FOUND,
             "documents": NOT_FOUND, "application_process": NOT_FOUND, "match_reason": "",
             "category": "verify" if is_official(r["url"]) else "other",
             "eligibility_check": {"status": "verify", "checked": [], "failed": [], "unknown": [],
                                   "reasons": ["No AI summary, so no eligibility rules were read."]},
             "source_url": r["url"], "apply_url": r["url"], "official": is_official(r["url"]),
             "search_date": date(r)} for r in results]


# ---------- Endpoints ----------
@app.get("/api/health")
def health():
    s = configuration_summary()
    return {"status": "ok", "configured": {
        "tavily": s["tavily"], "llm": s["llm"], "datagov": s["datagov"]}}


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
    except LLMUnavailable as e:
        log.info("PDF extraction used pattern matching only: %s", e)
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
        "eligible_matches": pick("eligible"), "potential_matches": pick("potential"),
        "needs_verification": pick("verify"), "not_eligible": pick("not_eligible"),
        "other_relevant": pick("other"),
        "datagov": datagov.collect(q.state or ""),
        "myscheme": {"portal": MYSCHEME, "search_url": f"{MYSCHEME}/search",
                     "note": "myScheme has no documented public API. Use the portal to verify schemes."},
        "warnings": warnings,
        "disclaimer": "These are possible matches from public sources, not confirmed eligibility. "
                      "Eligibility checks use only rules written on the official page. "
                      "Always confirm with the official department before applying.",
    }
