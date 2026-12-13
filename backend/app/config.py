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


def ensure_env_file():
    """Create backend/.env from .env.example when it is missing.

    The app then starts with defaults and no manual environment variables.
    An existing .env is never touched, and a test file is never created.
    """
    if ENV_FILE.exists() or os.getenv("AIDBRIDGE_ENV_FILE"):
        return False
    example = BACKEND_DIR / ".env.example"
    if not example.exists():
        return False
    try:
        ENV_FILE.write_text(example.read_text(encoding="utf-8"), encoding="utf-8")
        return True
    except OSError:
        return False


CREATED_ENV_FILE = ensure_env_file()

# Load once, before any API client is created.
load_dotenv(ENV_FILE, override=False)

DEFAULT_GEMINI_MODEL = "gemini-3.5-flash"
DEFAULT_OPENAI_MODEL = "gpt-4o-mini"
# Google retires old Gemini names and sometimes answers 503 for a busy model.
# These names were checked against the current key and answered 200.
GEMINI_FALLBACK_MODELS = ("gemini-3.5-flash-lite", "gemini-3-flash-preview",
                          "gemini-flash-lite-latest")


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
    state = "found" if ENV_FILE.exists() else "MISSING"
    if CREATED_ENV_FILE:
        state = "created from .env.example - add your keys"
    print(f"  .env file : {ENV_FILE} ({state})")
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
