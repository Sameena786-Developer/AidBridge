# AidBridge

Find government schemes from official sources. AidBridge works for students in Karnataka and for other Indian states.

You can search with a form or with one sentence. You can upload a certificate and check what AidBridge reads. You can see which documents a scheme needs, and save your applications. Every result keeps its official source link.

## Requirements
Python 3.10+, Node.js 18+

## Quick start (any OS)
All settings live in `backend/.env`. The backend loads that file by absolute path. It creates the file from
`backend/.env.example` when it is missing, so you never run `set`, `export` or `$env:`.

```bash
cd AidBridge
npm run setup     # once: env file, venv, packages, database
npm run dev       # backend on :8000, frontend on :5173
```

Open http://localhost:5173.

Windows shortcut: double-click `start-aidbridge.bat`, or run `.\start-aidbridge.ps1` in PowerShell.

Check your keys at any time. The script prints status codes only, never a key:
```bash
backend/venv/Scripts/python.exe scripts/check-providers.py
```

## What the app does
- **Account.** Email and password. Tokens last 7 days. No Aadhaar or bank details are collected.
- **Discover.** Fill a form, or write one sentence. The AI reads the sentence and fills the form.
- **Results.** Schemes are grouped: eligible by stated rules, potential, needs verification, not eligible.
  Each card shows the rule check, the source domain and the date. You can save a scheme.
- **Agent activity.** Each search shows the real agent runs: name, task, status, duration.
- **Documents.** Upload a PDF, JPG or PNG up to 5 MB. AidBridge reads the text, uses OCR on scans,
  guesses the document type and shows the fields it read. You confirm or delete each file.
- **Readiness.** For a saved scheme, AidBridge compares the scheme's document list with your uploads,
  then lists the application steps. You can print the checklist.
- **Deadlines.** A date shows only when a source states it.
- **Applications.** Keep your own record of applications and their status. AidBridge tells you that
  the status is what you entered. It has no link to government tracking.
- **Saved and combinations.** Select two to four saved schemes to see whether a source allows them together.
- **Admin.** A user with the `admin` role can mark schemes as checked, needs check or rejected.

## Accounts and admin
Register in the page. The first user is a normal citizen.
To make an administrator, run this once with the email you registered:
```bash
backend/venv/Scripts/python.exe scripts/make-admin.py you@example.com
```
Then log in again. The Admin tab appears.

## API keys (backend/.env)
| Key | Where to get it | Without it |
|---|---|---|
| `TAVILY_API_KEY` | tavily.com | No live search. Saved schemes and official portal links are shown |
| `GEMINI_API_KEY` (or `OPENAI_API_KEY`) | aistudio.google.com / platform.openai.com | Raw search results are shown, with no summary |
| `DATAGOV_API_KEY` + `DATAGOV_RESOURCE_IDS` | data.gov.in → My Account | The data.gov.in section shows a note |

`GEMINI_MODEL` defaults to `gemini-3.5-flash`. Google sometimes answers `503` for a busy model, so the
backend tries the next model name: `gemini-3.5-flash-lite`, `gemini-3-flash-preview`,
`gemini-flash-lite-latest`. Set `GEMINI_MODEL` to a faster name if searches feel slow.

Keys stay in `backend/.env`. They are never sent to the browser, never logged and never committed.

## Change AI model or search provider
Edit `backend/.env` and restart the backend. No code change is needed.
```bash
GEMINI_MODEL=gemini-3.5-flash-lite
```

## Data storage
- Database: `backend/aidbridge.db` (SQLite, created on first start, gitignored)
- Uploads: `backend/uploads/` (gitignored)
- Token secret: `backend/.aidbridge-secret` or `AIDBRIDGE_SECRET`
- Change the paths with `AIDBRIDGE_DB`, `AIDBRIDGE_UPLOADS`, `AIDBRIDGE_SECRET`.

## Tests
Start the backend, then run the smoke test. It uses the HTTP API, so it tests the same paths as the page.
```bash
backend/venv/Scripts/python.exe scripts/smoke-test.py http://127.0.0.1:8000
```
It registers a throwaway user (`smoke@example.com`) in the database you point it at.

## What AidBridge does not do
- It does not approve eligibility. Status `eligible` means "the rules written on the page match your details".
- `verified_source` means "the text was copied from a government page that answered". It is not legal approval.
- It cannot confirm that a document is genuine. OCR is a helper, and you can correct every field.
- It does not submit applications and cannot track them.
- It cannot decide combination of schemes. It reports what a source says, or asks you to check.
- Kannada and Hindi scans need Tesseract language packs. The built-in OCR engine reads English text only.

## API
- `GET /api/health` → status, configured providers, database, OCR
- `POST /api/auth/register`, `POST /api/auth/login`, `GET /api/auth/me`
- `POST /api/consent`
- `GET /api/profile`, `PUT /api/profile`
- `POST /api/schemes/search`, `POST /api/assistant`
- `GET /api/schemes`, `GET /api/schemes/{id}`, `POST|DELETE /api/schemes/{id}/save`
- `GET /api/saved`, `POST /api/combinations`
- `POST|GET /api/documents`, `PATCH|DELETE /api/documents/{id}`, `GET /api/documents/{id}/file`
- `GET /api/readiness`, `GET /api/schemes/{id}/readiness`
- `GET /api/deadlines`, `GET /api/notifications`, `POST /api/notifications/read`
- `POST|GET /api/applications`, `PATCH /api/applications/{id}`
- `GET /api/agent-runs/{request_id}`, `GET /api/portals`
- `GET /api/admin/schemes`, `PATCH /api/admin/schemes/{id}`, `GET /api/admin/health`

Interactive docs: http://localhost:8000/docs

## Share the keys with a friend (private, not GitHub)
```bash
backend/venv/Scripts/python.exe scripts/make-keys-file.py
```
This writes `AIDBRIDGE-KEYS.txt` with the same settings as `backend/.env`, plus a short run guide. The file is
gitignored. Do not post it online.

## Manual start
```bash
cd backend
python -m venv venv
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
```bash
cd frontend
npm install
npm run dev
```
