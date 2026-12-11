"""Print the AidBridge API configuration status. Never prints key values.

Usage (from the repo root):  python backend/check_config.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import ENV_FILE, configuration_summary, print_configuration_status  # noqa: E402


def main():
    if not ENV_FILE.exists():
        print(f"[ERROR] Missing {ENV_FILE}. Copy backend/.env.example to backend/.env.")
        return 1
    print_configuration_status()
    s = configuration_summary()
    if not s["llm"]:
        print("[WARN] No AI provider key found. The backend still starts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
