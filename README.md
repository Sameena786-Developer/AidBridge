# AidBridge – Module 1: Scheme Discovery

Find government schemes from official sources using a citizen profile (form or PDF).

## Requirements
Python 3.10+, Node.js 18+

## Quick start (Windows)
Double-click `start-aidbridge.bat`, or run `.\start-aidbridge.ps1` in PowerShell.
The script finds Python, creates `backend/venv` if needed, installs requirements only when they changed,
creates `backend/.env` from `backend/.env.example` if it is missing, prints which APIs are configured,
then starts the backend on port 8000 and the frontend on port 5173. It never overwrites your keys.

You can also run `npm run dev` from the repo root (run `npm install` there once) to start both servers.
API keys always live in `backend/.env`; the backend loads that file by absolute path, so you never set
environment variables by hand. Check the current state with `backend/venv/Scripts/python.exe backend/check_config.py`.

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
| `GEMINI_API_KEY` or `OPENAI_API_KEY` | aistudio.google.com / platform.openai.com | Raw search results shown, no AI summary |
| `DATAGOV_API_KEY` + `DATAGOV_RESOURCE_ID` | data.gov.in → My Account; resource ID from a dataset's API page | data.gov.in section shows a config message |

Keys stay in the backend only. myScheme.gov.in has no documented public API, so it is linked for verification.

## API contract (for Modules 2–4)
- `GET /api/health` → `{status, configured: {tavily, llm, datagov}}`
- `POST /api/profile/pdf` (multipart `file`) → `{filename, pages, text, profile, method}`; 422 for scanned PDFs (no OCR)
- `POST /api/schemes/search`
```json
{ "query": "Scholarship schemes", "state": "Karnataka", "age": 20, "annual_income": 200000,
  "occupation": "Student", "category": "OBC", "education_level": "Undergraduate" }
```
Returns `potential_matches`, `needs_verification`, `other_relevant` (each scheme: `name, department, description, benefits, eligibility, documents, application_process, apply_url, source_url, official, search_date, match_reason`), plus `datagov`, `myscheme`, `warnings`, `disclaimer`.

Results are possible matches, not confirmed eligibility.

## Push to GitHub
```bash
cd AidBridge
git init
git add .
git commit -m "AidBridge Module 1: scheme discovery"
git branch -M main
git remote add origin https://github.com/<your-username>/AidBridge.git
git push -u origin main
```
`.gitignore` keeps `.env`, `node_modules` and `venv` out of the repo.
