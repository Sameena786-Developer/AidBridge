# AidBridge – Module 1: Scheme Discovery

Find government schemes from official sources using a citizen profile (form or PDF).

## Requirements
Python 3.10+, Node.js 18+

## Quick start (any OS)
All settings live in `backend/.env`. The backend loads that file by absolute path, and it creates the file
from `backend/.env.example` when it is missing. You never run `set`, `export` or `$env:` commands.

```bash
cd AidBridge
npm run setup     # once: env file, venv, backend + frontend packages
npm run dev       # starts backend on :8000 and frontend on :5173
```

Then open http://localhost:5173.
Check the configuration at any time (it prints booleans only, never keys):
`backend/venv/Scripts/python.exe backend/check_config.py` (Windows) or
`backend/venv/bin/python backend/check_config.py` (macOS/Linux).

Windows shortcut: double-click `start-aidbridge.bat`, or run `.\start-aidbridge.ps1` in PowerShell.
It does the same setup, never overwrites your keys, and starts both servers.

## Share the project with keys (private, not GitHub)
Copy the keys into one local file and share the folder with people you trust:

```bash
backend/venv/Scripts/python.exe scripts/make-keys-file.py
```

This writes `AIDBRIDGE-KEYS.txt` in the project root. The file holds the same settings as `backend/.env`.
It also holds a short guide for your friends, in its top comments:
what to install, how to copy the file to `backend/.env`, how to start the app,
how to check the keys, and what to do if a command fails.

`.gitignore` blocks this file, so GitHub never gets it. Do not post the file online.
To use it on another computer, open the file and follow Step 1 to Step 4 in its top comments.

## 1. Backend
```bash
cd backend
python -m venv venv
# Windows: venv\Scripts\activate    macOS/Linux: source venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows: copy .env.example .env
# open .env and add your API keys
uvicorn app.main:app --reload --port 8000
```
API docs: http://localhost:8000/docs

## 2. Frontend (new terminal)
```bash
cd frontend
npm install
npm run dev
```
Open http://localhost:5173 (calls to `/api` are proxied to port 8000).

## API keys (backend/.env)
| Key | Where to get it | Without it |
|---|---|---|
| `TAVILY_API_KEY` | tavily.com | No live search; a config message is shown |
| `GEMINI_API_KEY` (or `OPENAI_API_KEY`) | aistudio.google.com / platform.openai.com | Raw search results shown, no AI summary |
| `DATAGOV_API_KEY` + `DATAGOV_RESOURCE_IDS` | data.gov.in → My Account; resource ID from a dataset's API page | data.gov.in section shows a config message |

`GEMINI_MODEL` defaults to `gemini-3.5-flash`. If the key cannot open that model, the backend tries the
older names, then OpenAI (when `OPENAI_API_KEY` is set).

Keys stay in the backend only. myScheme.gov.in has no documented public API, so it is linked for verification.

## data.gov.in (optional)
Set `DATAGOV_RESOURCE_IDS` to one or more resource IDs, separated by commas. Each ID comes from a dataset's
API page (`https://data.gov.in/apis` → open a dataset → `GET /resource/<id>`). AidBridge reads every page
(up to 300 records), drops duplicate rows, and keeps the dataset title and source link.
`DATAGOV_STATE_FIELD` filters by state, but set it only when the dataset really has that column.
Check any ID before you add it:

```bash
backend/venv/Scripts/python.exe backend/check_datagov.py <resource-id>
```

data.gov.in holds scheme statistics (funds, beneficiaries, counts), not the eligibility rules.
Scheme rules come from the official scheme pages that Tavily finds.

## API contract (for Modules 2–4)
- `GET /api/health` → `{status, configured: {tavily, llm, datagov}}`
- `POST /api/profile/pdf` (multipart `file`) → `{filename, pages, text, profile, method}`; 422 for scanned PDFs (no OCR)
- `POST /api/schemes/search`
```json
{ "query": "Scholarship schemes", "state": "Karnataka", "age": 20, "annual_income": 200000,
  "occupation": "Student", "category": "OBC", "education_level": "Undergraduate", "gender": "Female" }
```
Returns `eligible_matches`, `potential_matches`, `needs_verification`, `not_eligible`, `other_relevant`
(each scheme: `name, department, description, benefits, eligibility, documents, application_process,
apply_url, source_url, official, search_date, match_reason, eligibility_check`), plus `datagov`,
`myscheme`, `warnings`, `disclaimer`.

## Eligibility checks
The AI only copies the rules written on the official page (age, income limit, gender, state, occupation,
education level, category). `backend/app/eligibility.py` compares those rules with the profile, so the
result is repeatable:
- `eligible` – every stated rule passes.
- `potential` – some stated rules pass, none fails.
- `verify` – a stated rule needs details we do not have, the education level name differs, or the page states no rule.
- `not_eligible` – a stated rule clearly fails.

`eligibility_check` holds `checked`, `failed` and `unknown` lines, so the user can see why.
Unofficial sources are never marked `eligible`; they go to `needs_verification`.
Results are still possible matches, not a government decision.

## Push to GitHub
```bash
cd AidBridge
git add .
git commit -m "AidBridge Module 1: scheme discovery"
git push
```
`.gitignore` keeps `.env`, `node_modules` and `venv` out of the repo.
