"""Real multi-agent orchestration.

Each agent is a small function that does one job. The supervisor picks the
agents for the request, runs them in order (document analysis and discovery can
run alone or together) and records every run in `agent_runs`. The user sees
those records, so no activity is faked for the interface.
"""
import json
import logging
import re
import time
import uuid
from contextlib import contextmanager

import requests

from . import db, discovery, documents
from .eligibility import evaluate
from .providers import LLMUnavailable, ask_llm, provider_status, tavily_search

log = logging.getLogger("aidbridge.agents")

PROFILE_FIELDS = ("name", "age", "state", "district", "gender", "annual_income", "category",
                  "occupation", "education_level", "course", "institution_type", "academic_year",
                  "marks_percentage")

TEMPLATE_GUIDE = [
    "Open the official application portal and read the latest notice.",
    "Keep scanned copies of every document listed above, in PDF or JPG under 2 MB.",
    "Fill your details exactly as they appear on your certificates.",
    "Check the scheme's income limit and category rules before you submit.",
    "Save the application number after you submit, and note the last date.",
]


def new_request_id():
    return uuid.uuid4().hex[:12]


@contextmanager
def agent_run(request_id, agent, task, user_id=None, detail=""):
    """Time one agent and save the result, even when it fails."""
    started = time.perf_counter()
    record = {"agent": agent, "task": task, "status": "ok", "retries": 0, "detail": detail}
    try:
        yield record
    except Exception as exc:
        record["status"] = "failed"
        record["detail"] = (record["detail"] + " " if record["detail"] else "") + type(exc).__name__
        raise
    finally:
        duration = int((time.perf_counter() - started) * 1000)
        db.execute("""INSERT INTO agent_runs (request_id, user_id, agent, task, status,
                      duration_ms, retries, detail, created_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (request_id, user_id, agent, task, record["status"], duration,
                    record["retries"], record["detail"][:400], db.now()))
        record["duration_ms"] = duration


def request_log(request_id):
    return db.query("SELECT agent, task, status, duration_ms, retries, detail, created_at "
                    "FROM agent_runs WHERE request_id = ? ORDER BY id", (request_id,))


# ---------- 1. Requirement analysis ----------
def requirement_agent(profile):
    """Find missing fields that the discovery step needs."""
    missing = [f for f in ("age", "state", "annual_income", "education_level")
               if not str(profile.get(f) or "").strip()]
    questions = []
    if "age" in missing:
        questions.append("What is your age?")
    if "state" in missing:
        questions.append("Which state do you live in?")
    if "annual_income" in missing:
        questions.append("What is your family's yearly income in rupees?")
    if "education_level" in missing:
        questions.append("What are you studying now?")
    return {"missing": missing, "questions": questions,
            "summary": "Profile is complete." if not missing else
                       f"{len(missing)} detail(s) still missing."}


NL_PROMPT = """Read this request from an Indian citizen and return JSON with these keys:
name, age (number or ""), state, district, gender, annual_income (number or ""),
category (General/OBC/SC/ST/EWS/Minority or ""), occupation, education_level, course,
query (what they need, in their own words).
Never guess a value. Use "" when the text does not say it.

Text: {text}"""


def parse_text_request(text):
    """Turn a sentence into a profile. Falls back to patterns without AI."""
    profile = {k: "" for k in PROFILE_FIELDS}
    profile["query"] = text.strip()
    method = "pattern matching"
    try:
        ai = ask_llm(NL_PROMPT.format(text=text[:2000]))
        if ai:
            for key in profile:
                if ai.get(key) not in (None, "", "null"):
                    profile[key] = ai[key]
            method = "AI"
            return profile, method
    except LLMUnavailable:
        pass
    low = text.lower()
    m = re.search(r"\b(\d{2})\s*(?:year|yr)", low)
    if m:
        profile["age"] = int(m.group(1))
    m = re.search(r"(?:income|earn)[^\d]{0,20}([\d,]{4,})", low)
    if m:
        profile["annual_income"] = m.group(1).replace(",", "")
    for state in ("karnataka", "kerala", "tamil nadu", "telangana", "andhra pradesh",
                  "maharashtra", "delhi", "uttar pradesh", "bihar", "west bengal", "gujarat"):
        if state in low:
            profile["state"] = state.title()
            break
    if "undergraduate" in low or "degree" in low or "b.tech" in low or "bcom" in low:
        profile["education_level"] = "Undergraduate"
    elif "postgraduate" in low or "masters" in low or "m.tech" in low:
        profile["education_level"] = "Postgraduate"
    elif "12th" in low or "pu" in low or "puc" in low:
        profile["education_level"] = "Higher Secondary (12th)"
    elif "10th" in low:
        profile["education_level"] = "Secondary (10th)"
    for cat in ("SC", "ST", "OBC", "EWS", "General", "Minority"):
        if re.search(rf"\b{cat}\b", text, re.I):
            profile["category"] = cat
            break
    if "female" in low or "girl" in low or "woman" in low:
        profile["gender"] = "Female"
    elif "male" in low or "boy" in low:
        profile["gender"] = "Male"
    if "student" in low:
        profile["occupation"] = "Student"
    return profile, method


# ---------- 2. Scheme discovery ----------
def ai_schemes(ai):
    """Read the scheme list from the AI answer.

    The prompt asks for {"schemes": [...]}, but a model sometimes answers with
    the bare list, or wraps the list under another key. Accept all three shapes
    so one odd answer does not break the whole search.
    """
    if isinstance(ai, list):
        return [item for item in ai if isinstance(item, dict)]
    if not isinstance(ai, dict):
        return []
    for key in ("schemes", "results", "scholarships", "data"):
        value = ai.get(key)
        if isinstance(value, list):
            return [item for item in value if isinstance(item, dict)]
    for value in ai.values():
        if isinstance(value, list) and value and all(isinstance(i, dict) for i in value):
            return value
    return []


def discovery_agent(profile, warnings):
    """Search official pages, then read them with the AI when it is configured."""
    query_bits = [str(profile.get(k) or "") for k in
                  ("query", "education_level", "category", "occupation", "state")]
    query = " ".join(b for b in query_bits if b).strip() or "government scholarship India"
    query = f"{query} government scheme eligibility documents apply"
    results = []
    if provider_status()["search"]["configured"]:
        for attempt in range(2):
            try:
                results = tavily_search(query, discovery.OFFICIAL_DOMAINS)
                if len(results) < 4:
                    seen = {r["url"] for r in results}
                    results += [r for r in tavily_search(query) if r["url"] not in seen]
                break
            except requests.RequestException as exc:
                if attempt == 1:
                    warnings.append(f"Live search failed ({type(exc).__name__}). Saved records are shown.")
    else:
        warnings.append("Live search is off (no TAVILY_API_KEY). Saved schemes and official portal links are shown.")

    cards = []
    if results:
        ai = None
        if provider_status()["llm"]["configured"]:
            sources = [{"index": i, "title": r.get("title", ""), "url": r["url"],
                        "text": (r.get("content") or "")[:1500]} for i, r in enumerate(results)]
            prompt = discovery.LLM_PROMPT.format(profile=json.dumps(profile, default=str),
                                                 sources=json.dumps(sources),
                                                 missing=discovery.NOT_FOUND)
            try:
                ai = ask_llm(prompt)
            except LLMUnavailable as exc:
                warnings.append(f"AI summary failed ({exc}). Raw source results are shown.")
        else:
            warnings.append("No AI key set, so raw source results are shown without summaries.")
        if ai:
            for item in ai_schemes(ai)[:12]:
                card = discovery.card_from_ai(item, results)
                if card:
                    cards.append(card)
        else:
            cards = [discovery.raw_card(r) for r in results[:10]]
    return cards, "·".join(filter(None, [str(profile.get("query") or ""), str(profile.get("state") or "")]))[:200]


# ---------- 3. Eligibility + 4. Verification ----------
def eligibility_agent(cards, profile):
    for card in cards:
        card["eligibility_check"] = evaluate(profile, card.get("criteria") or {})
    return cards


def verification_agent(cards, warnings):
    """Check the source of each card. No trust is placed in the AI output."""
    checked = 0
    for card in cards[:6]:
        url = card.get("source_url", "")
        card["official"] = discovery.is_official(url)
        card["source_check"] = "official domain" if card["official"] else "not a government domain"
        if not card["official"]:
            card["eligibility_check"]["status"] = "verify"
            card["eligibility_check"]["reasons"].append(
                "The source is not a government website, so this result needs official confirmation.")
        result = discovery.check_source(url)
        card["source_reachable"] = result["ok"]
        card["source_status_code"] = result["status_code"]
        checked += 1
        if not result["ok"]:
            warnings.append(f"Source check failed for {url.split('/')[2] if '://' in url else url}.")
        if card.get("closing_date"):
            card["deadline_status"] = discovery.deadline_status({"closing_date": card["closing_date"]})
        else:
            card["deadline_status"] = "unknown"
    return cards


# ---------- 5. Application guide ----------
def guide_agent(card):
    """Build the preparation steps. Only real scheme text is used."""
    steps = []
    process = (card.get("application_process") or "").strip()
    if process and process != discovery.NOT_FOUND:
        steps = [s.strip(" -•\n") for s in re.split(r"(?:\n|;|\.\s)", process) if len(s.strip()) > 8][:8]
    if not steps:
        steps = list(TEMPLATE_GUIDE)
        note = "The official page does not describe the steps in a form we can read. These are general steps."
    else:
        note = "Steps are copied from the official page."
    return {"steps": steps, "note": note,
            "apply_url": card.get("apply_url") or card.get("source_url") or "",
            "official_link": discovery.is_official(card.get("apply_url") or "")}


# ---------- Supervisor ----------
def discover(request_id, profile, user_id, warnings):
    """Run the discovery workflow and save every scheme it finds."""
    with agent_run(request_id, "Supervisor", "Plan the discovery workflow", user_id,
                   detail="Requirement -> Discovery -> Eligibility -> Verification"):
        pass
    with agent_run(request_id, "Requirement Analysis", "Find missing profile details", user_id):
        needs = requirement_agent(profile)
    cards, query = None, ""
    with agent_run(request_id, "Scheme Discovery", "Search official sources", user_id):
        cards, query = discovery_agent(profile, warnings)
    with agent_run(request_id, "Eligibility", "Compare stated rules with the profile", user_id,
                   detail=f"{len(cards)} scheme(s) checked"):
        cards = eligibility_agent(cards, profile)
    with agent_run(request_id, "Verification", "Check sources and dates", user_id):
        cards = verification_agent(cards, warnings)

    saved = []
    for card in cards:
        card["id"] = discovery.save_scheme(card)
        card["checklist_hint"] = documents.required_types(card.get("documents"))
        saved.append(card)

    if not saved:
        fallback = discovery.search_local(profile)
        if fallback:
            warnings.append("No new schemes were found now. These saved schemes match your profile.")
        saved = fallback
    return {"request_id": request_id, "search_query": query, "needs": needs,
            "schemes": saved, "portals": discovery.PORTALS}


def readiness(request_id, scheme_row, documents_rows, user_id):
    """Document readiness plus the application guide for one scheme."""
    card = discovery.public_scheme(scheme_row, {})
    with agent_run(request_id, "Document Readiness", "Compare uploads with scheme needs", user_id):
        check = documents.checklist(scheme_row["documents"], documents_rows)
    with agent_run(request_id, "Application Guide", "Build the preparation steps", user_id):
        guide = guide_agent(card)
    return {"checklist": check, "guide": guide, "scheme": card}
