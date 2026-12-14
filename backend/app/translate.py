"""Translate official English text into the language chosen in the page.

The app must work without any key. The free MyMemory API is tried first: it
needs no key and answers in about a second. A configured AI key is the backup
for text that MyMemory cannot take. Every translated sentence is stored in the
database, so the same sentence is sent to a provider only once.

Translation is a help, not a source. The English text stays on the official
page, and the page tells the user that the text is machine translated.
"""
import hashlib
import json
import logging
import re

import requests

from . import db
from .config import env, llm_configured
from .providers import LLMUnavailable, ask_llm

log = logging.getLogger("aidbridge.translate")

SUPPORTED = {"kn": "Kannada", "hi": "Hindi"}
# MyMemory accepts at most 500 bytes per request.
CHUNK_BYTES = 450
AI_BATCH = 10


def _key(text, lang):
    return hashlib.sha256(f"{lang}\x00{text}".encode("utf-8")).hexdigest()


def _cache_read(texts, lang):
    """Rows already translated, keyed by the English text."""
    if not texts:
        return {}
    keys = {_key(t, lang): t for t in texts}
    marks = ",".join("?" * len(keys))
    rows = db.query(
        f"SELECT source_hash, target FROM translations WHERE lang = ? AND source_hash IN ({marks})",
        (lang, *keys.keys()),
    )
    return {keys[r["source_hash"]]: r["target"] for r in rows if r["source_hash"] in keys}


def _cache_write(pairs, lang, provider):
    for text, translated in pairs.items():
        db.execute(
            """INSERT OR REPLACE INTO translations
               (source_hash, lang, source, target, provider, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (_key(text, lang), lang, text, translated, provider, db.now()),
        )


def has_letters(text):
    """True when a text has English letters. Numbers and dates need no work."""
    return bool(re.search(r"[A-Za-z]", text or ""))


def _chunks(text):
    """Split a long text into parts that MyMemory accepts."""
    if len(text.encode("utf-8")) <= CHUNK_BYTES:
        return [text]
    parts, current = [], ""
    for word in text.split():
        trial = f"{current} {word}".strip()
        if current and len(trial.encode("utf-8")) > CHUNK_BYTES:
            parts.append(current)
            current = word
        else:
            current = trial
    if current:
        parts.append(current)
    return parts or [text]


def _mymemory(text, lang):
    params = {"q": text, "langpair": f"en|{lang}"}
    email = env("TRANSLATE_CONTACT_EMAIL")
    if email:
        # A contact email raises the free limit from 5,000 to 50,000 characters a day.
        params["de"] = email
    r = requests.get("https://api.mymemory.translated.net/get", params=params, timeout=25)
    r.raise_for_status()
    data = r.json()
    if str(data.get("responseStatus")) != "200":
        raise ValueError(f"MyMemory said {data.get('responseStatus')}")
    out = ((data.get("responseData") or {}).get("translatedText") or "").strip()
    if not out or "MYMEMORY WARNING" in out.upper():
        raise ValueError("MyMemory gave no translation")
    return out


def _free(texts, lang):
    """Translate with the free API. Stop early when the daily quota is used up."""
    done, misses = {}, 0
    for text in texts:
        try:
            done[text] = " ".join(_mymemory(part, lang) for part in _chunks(text))
            misses = 0
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            misses += 1
            log.info("MyMemory could not translate one text (%s).", type(exc).__name__)
            if misses >= 2:
                break
    return done


def _ai(texts, lang):
    """Translate what is left with the configured AI key, in small batches."""
    done = {}
    for start in range(0, len(texts), AI_BATCH):
        batch = texts[start:start + AI_BATCH]
        prompt = (
            f"Translate each item into {SUPPORTED[lang]}. Keep numbers, dates, amounts and the "
            "official scheme name in Latin letters. Do not add advice or new facts. "
            'Reply with JSON only: {"items": ["translated item 1", "translated item 2"]} '
            "with the same number of items and the same order.\n"
            + json.dumps(batch, ensure_ascii=False)
        )
        try:
            data = ask_llm(prompt) or {}
        except LLMUnavailable:
            break
        items = data.get("items") if isinstance(data, dict) else None
        if not isinstance(items, list) or len(items) != len(batch):
            break
        if not all(isinstance(item, str) and item.strip() for item in items):
            break
        done.update({src: out.strip() for src, out in zip(batch, items)})
    return done


def translate_texts(texts, lang):
    """Translate a list of strings. Returns (items, provider name).

    Each item is {"source", "text", "ok"}. When a text cannot be translated,
    "text" is the English text and "ok" is False.
    """
    lang = (lang or "").strip().lower()[:2]
    wanted = [t for t in dict.fromkeys(t.strip() for t in texts if t and t.strip())]
    if lang not in SUPPORTED:
        return [{"source": t, "text": t, "ok": False} for t in wanted], "none"

    found = _cache_read(wanted, lang)
    todo = [t for t in wanted if t not in found and has_letters(t)]
    provider = "cache" if found else ""

    if todo:
        got = _free(todo, lang)
        used = "mymemory" if got else ""
        rest = [t for t in todo if t not in got]
        if rest and llm_configured():
            by_ai = _ai(rest, lang)
            if by_ai:
                got.update(by_ai)
                used = f"{used}+ai" if used else "ai"
        if got:
            try:
                _cache_write(got, lang, used)
            except Exception:  # a full disk must not break the page
                log.warning("Could not store the translation cache.")
            found.update(got)
        provider = used or provider

    return ([{"source": t, "text": found.get(t, t), "ok": t in found} for t in wanted],
            provider or "none")


def translator_status():
    """Safe values only. Used by /api/health."""
    return {"languages": sorted(SUPPORTED), "free_api": True,
            "contact_email": bool(env("TRANSLATE_CONTACT_EMAIL")),
            "ai_backup": llm_configured()}
