"""Create AIDBRIDGE-KEYS.txt (gitignored) from backend/.env. Never prints keys."""

from pathlib import Path

root = Path(__file__).resolve().parent.parent
env_file = root / "backend" / ".env"
out_file = root / "AIDBRIDGE-KEYS.txt"

header = """# AidBridge - keys and run guide
# ================================
# KEEP THIS FILE PRIVATE. Do not upload it to GitHub, a website, a chat group
# or cloud storage that other people can see. Send it only to people you trust.
# The keys can be used up and can cost money if they leak.
#
#
# WHAT YOU NEED FIRST
# -------------------
# 1. Node.js 18 or newer. Check: node -v
# 2. Python 3.11 or newer. Check: python --version
#    (On Windows try: py --version)
# 3. The AidBridge project folder. Get it from:
#    https://github.com/Sameena786-Developer/AidBridge
#    Command: git clone https://github.com/Sameena786-Developer/AidBridge.git
#
#
# HOW TO RUN IT (4 steps)
# ----------------------
# Step 1. Copy this file into the backend folder and name it .env
#    Windows (Command Prompt), in the AidBridge folder:
#        copy AIDBRIDGE-KEYS.txt backend\\.env
#    Windows (PowerShell), in the AidBridge folder:
#        Copy-Item AIDBRIDGE-KEYS.txt backend\\.env
#    macOS / Linux, in the AidBridge folder:
#        cp AIDBRIDGE-KEYS.txt backend/.env
#    Do not rename or edit the keys. Keep one key on one line.
#
# Step 2. Install everything. In the AidBridge folder:
#        npm run setup
#    This makes the Python environment and installs backend and frontend
#    packages. It needs internet. It takes 2 to 5 minutes.
#
# Step 3. Start the app. In the same folder:
#        npm run dev
#    Wait until you see "Uvicorn running" and "Local: http://localhost:5173".
#
# Step 4. Open the app in a browser:
#        http://localhost:5173
#    Use this exact address. If it does not open, try
#        http://127.0.0.1:5173
#
#
# HOW TO CHECK THE KEYS WORK
# --------------------------
# In the AidBridge folder run:
#        cd backend
#        venv/Scripts/python.exe check_config.py      (Windows)
#        venv/bin/python check_config.py              (macOS / Linux)
#    You must see "Tavily: configured" and "LLM: configured".
#    If you see "missing", the .env file is in the wrong place.
#    It must be exactly  backend/.env  (not .env.txt, not .env.example).
#
# To stop the app, press Ctrl+C in the terminal.
#
#
# WHAT EACH KEY DOES
# ------------------
# TAVILY_API_KEY   live web search for schemes and news. Needed.
# GEMINI_API_KEY   writes the plain-English answer. Needed.
# OPENAI_API_KEY   only a fallback. Leave it empty. It has no credit.
# DATAGOV_API_KEY  data.gov.in data. Leave it empty for now.
#                  The app works without it. The health check shows
#                  "datagov": false. That is normal.
#
#
# IF SOMETHING FAILS
# ------------------
# "npm not found"        Install Node.js from https://nodejs.org
# "python not found"     Install Python from https://python.org and tick
#                        "Add Python to PATH" during setup.
# Port 8000 or 5173 busy Stop other apps. Or restart the computer.
# Backend shows 500      The .env file is missing or a key line is broken.
#                        Copy the file again as in Step 1.
# Page loads, no answer  Check that the backend window has no red errors.
#
#
# RULES FOR SHARING
# -----------------
# 1. Do not upload this file to GitHub.
# 2. Do not post it in public chats or screenshots.
# 3. Do not change the keys. Other people use the same keys.
# 4. Tell the owner at once if the file leaks. The owner must then make
#    new keys at tavily.com and aistudio.google.com.
#
#
# The settings below are the same as backend/.env.
# Lines that start with # are notes. The app ignores them.

"""

text = env_file.read_text(encoding="utf-8")
out_file.write_text(header + text, encoding="utf-8")
print(
    f"Wrote {out_file.name} ({len(text.splitlines())} setting lines). Keys were not printed."
)
