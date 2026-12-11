"""Single source of truth for AidBridge configuration.

`backend/.env` is loaded from an absolute path, so the backend always reads the
same settings no matter which folder the terminal is in. Real environment
variables still win over the file. Key values are never printed.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent
# AIDBRIDGE_ENV_FILE lets a test use another file, so real keys stay untouched.
ENV_FILE = Path(os.getenv("AIDBRIDGE_ENV_FILE") or (BACKEND_DIR / ".env"))

# Load once, before any API client is created.
load_dotenv(ENV_FILE, override=False)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
# Older Gemini names are retired for new accounts. Try them only if the
# configured model is not available to this key.
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash", "gemini-2.5-flash")


def env(key, default=""):
    """Read one setting as a trimmed string."""
    return os.getenv(key, default).strip()


def llm_provider():
    """Return the active LLM provider: 'gemini', 'openai' or ''."""
    if env("GEMINI_API_KEY"):
        return "gemini"
    if env("OPENAI_API_KEY"):
        return "openai"
    return ""


def llm_configured():
    return bool(llm_provider())


def gemini_model():
    """The Gemini model from .env, or the current default."""
    return env("GEMINI_MODEL") or DEFAULT_GEMINI_MODEL


def gemini_models():
    """Models to try in order: the configured one first, then known-good names."""
    models = [gemini_model()]
    for name in GEMINI_FALLBACK_MODELS:
        if name not in models:
            models.append(name)
    return models


def openai_model():
    return env("OPENAI_MODEL") or DEFAULT_OPENAI_MODEL


def datagov_resources():
    """Resource IDs from DATAGOV_RESOURCE_IDS, or the older single ID setting."""
    raw = env("DATAGOV_RESOURCE_IDS") or env("DATAGOV_RESOURCE_ID")
    return [part.strip() for part in raw.replace(";", ",").split(",") if part.strip()]


def configuration_summary():
    """Booleans and safe values only. Never includes a key."""
    resources = datagov_resources()
    return {
        "tavily": bool(env("TAVILY_API_KEY")),
        "llm": llm_configured(),
        "llm_provider": llm_provider(),
        "gemini_model": gemini_model(),
        "gemini_models": gemini_models() if env("GEMINI_API_KEY") else [],
        "openai_model": openai_model(),
        "datagov": bool(env("DATAGOV_API_KEY") and resources),
        "datagov_resource_id": resources[0] if resources else "",
        "datagov_resources": resources,
        "datagov_state_field": env("DATAGOV_STATE_FIELD"),
        "cors_origins": env("CORS_ORIGINS", "http://localhost:5173"),
    }


def print_configuration_status():
    """Print a short, secret-free status block and warnings at startup."""
    s = configuration_summary()
    print(f"\nAidBridge configuration")
    print(f"  .env file : {ENV_FILE} ({'found' if ENV_FILE.exists() else 'MISSING - copy .env.example to .env'})")
    print(f"  Tavily    : {'configured' if s['tavily'] else 'missing (TAVILY_API_KEY)'}")
    if s["llm_provider"] == "gemini":
        print(f"  AI        : Gemini ({s['gemini_model']})")
    elif s["llm_provider"] == "openai":
        print(f"  AI        : OpenAI ({s['openai_model']})")
    else:
        print("  AI        : missing (GEMINI_API_KEY or OPENAI_API_KEY)")
    if s["datagov"]:
        extra = f", state field {s['datagov_state_field']}" if s["datagov_state_field"] else ""
        print(f"  data.gov.in: configured ({len(s['datagov_resources'])} dataset(s){extra})")
    else:
        print("  data.gov.in: missing (needs DATAGOV_API_KEY and DATAGOV_RESOURCE_IDS)")
    print(f"  CORS      : {s['cors_origins']}")

    warnings = []
    if not s["tavily"]:
        warnings.append("Live search is off until TAVILY_API_KEY is set.")
    if not s["llm"]:
        warnings.append("AI summaries are off until GEMINI_API_KEY or OPENAI_API_KEY is set.")
    if not s["datagov"]:
        warnings.append("data.gov.in data is off until DATAGOV_API_KEY and DATAGOV_RESOURCE_IDS are set.")
    for w in warnings:
        print(f"  WARNING   : {w}")
    print()
