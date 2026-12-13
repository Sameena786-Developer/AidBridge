"""External providers with fallbacks.

Every provider is optional. When it is missing or fails, the caller gets a
clear, short error text and the app keeps working with a deterministic or
cached result. Keys are never logged.
"""
import json
import logging

import requests

from .config import env, gemini_models, llm_configured, llm_provider, openai_model

log = logging.getLogger("aidbridge.providers")


class LLMUnavailable(Exception):
    """No AI provider answered. The message holds status codes only."""


class ModelMissing(Exception):
    """This Gemini model name is not open to the key's account."""


def http_error(exc):
    code = getattr(getattr(exc, "response", None), "status_code", None)
    return f"HTTP {code}" if code else "network error"


def _json_from(text):
    return json.loads(text.strip().removeprefix("```json").removesuffix("```"))


def _gemini(prompt, model):
    r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                      headers={"x-goog-api-key": env("GEMINI_API_KEY")},
                      json={"contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {"temperature": 0.1,
                                                 "responseMimeType": "application/json"}},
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


# A busy or overloaded model is worth retrying with another name.
RETRY_OTHER_MODEL = {500, 502, 503, 504}


def ask_llm(prompt):
    """Send a prompt and get JSON back. Returns None when no AI key is set."""
    problems = []
    if env("GEMINI_API_KEY"):
        for model in gemini_models():
            try:
                return _gemini(prompt, model)
            except ModelMissing:
                problems.append(f"Gemini model {model} is not available")
                continue
            except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
                code = getattr(getattr(exc, "response", None), "status_code", None)
                problems.append(f"Gemini model {model} failed ({http_error(exc)})")
                if code in RETRY_OTHER_MODEL:
                    continue
                break
    if env("OPENAI_API_KEY"):
        try:
            return _openai(prompt)
        except (requests.RequestException, ValueError, KeyError, IndexError) as exc:
            problems.append(f"OpenAI failed ({http_error(exc)})")
    if problems:
        log.warning("AI providers failed: %s", "; ".join(problems))
        raise LLMUnavailable("; ".join(problems))
    return None


def tavily_search(query, domains=None, max_results=8):
    body = {"query": query, "search_depth": "advanced", "max_results": max_results}
    if domains:
        body["include_domains"] = domains
    r = requests.post("https://api.tavily.com/search", json=body, timeout=45,
                      headers={"Authorization": f"Bearer {env('TAVILY_API_KEY')}"})
    r.raise_for_status()
    return r.json().get("results", [])


def provider_status():
    return {
        "llm": {"configured": llm_configured(), "provider": llm_provider(),
                "models": gemini_models() if llm_provider() == "gemini" else [openai_model()],
                "fallback": "Template summaries from saved scheme records."},
        "search": {"configured": bool(env("TAVILY_API_KEY")),
                   "fallback": "Saved scheme records and official portal links."},
    }
