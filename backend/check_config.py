"""Print the AidBridge API configuration status. Never prints key values.

Usage (from the repo root):  python backend/check_config.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app.config import ENV_FILE, configuration_summary, print_configuration_status  # noqa: E402


def main():
    if not ENV_FILE.exists():
        print(f"[WARN] Missing {ENV_FILE}. Run 'npm run setup' to create it from backend/.env.example.")
    print_configuration_status()
    s = configuration_summary()
    if not s["llm"]:
        print("[WARN] No AI provider key found. The backend still starts.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
