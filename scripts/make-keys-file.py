"""Create AIDBRIDGE-KEYS.txt (gitignored) from backend/.env. Never prints keys."""
from pathlib import Path

root = Path(__file__).resolve().parent.parent
env_file = root / "backend" / ".env"
out_file = root / "AIDBRIDGE-KEYS.txt"

header = """# AidBridge - API keys for sharing
# ================================
# Keep this file private. Do not upload it to GitHub or any public website.
#
# How to use it on another computer:
# 1. Put the AidBridge folder on the computer.
# 2. Copy this file to backend/.env
#    Windows:     copy AIDBRIDGE-KEYS.txt backend\\.env
#    macOS/Linux: cp AIDBRIDGE-KEYS.txt backend/.env
# 3. Run:  npm run setup
# 4. Run:  npm run dev
# 5. Open http://localhost:5173
#
# The settings below are the same as backend/.env.

"""

text = env_file.read_text(encoding="utf-8")
out_file.write_text(header + text, encoding="utf-8")
print(f"Wrote {out_file.name} ({len(text.splitlines())} setting lines). Keys were not printed.")
