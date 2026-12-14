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
- **Languages.** The page text and the result text are in English, Kannada and Hindi. Pick the
  language in the top bar. Scheme names, departments and rule texts come from official English pages.
- **Voice help.** The button "Speak" reads your words into the sentence box with the microphone.
  The button "Read aloud" reads the page text back. These use the voice features of the browser,
  so they need no key. Chrome and Edge support the microphone. Some browsers have no Kannada voice.
- **Result text and audio in your language.** With Kannada or Hindi selected, the card text and the
  read-aloud voice use that language. The server machine translates the English text and stores it,
  so each sentence is translated once. The page says the text is machine translated, and
  **Show English original** puts the official text back. No key is needed: the free MyMemory API is
  used (5,000 characters a day, or 50,000 when `TRANSLATE_CONTACT_EMAIL` in `backend/.env` holds a
  contact email). A configured AI key is a backup. The audio needs a Kannada or Hindi voice on the
  computer; the page tells you when that voice is missing.
- **Discover.** Fill a form, or write one sentence. The AI reads the sentence and fills the form.
- **Results.** Schemes are grouped: eligible by stated rules, potential, needs verification, not eligible.
  Each card shows the rule check, the source domain and the date. You can save a scheme.
- **Smart eligibility checker.** Fill a short form and AidBridge compares your details with the
  eligibility rules it reads from the stored official text. The reading uses fixed patterns in
  `backend/app/rules.py`, never an AI model, and the comparison is plain Python in
  `backend/app/eligibility.py`. Every rule keeps the exact sentence (quote) and the source URL.
  Results are grouped: potentially eligible, needs more information, needs manual verification, and
  not eligible by verified rules. Filters cover Karnataka, Central, and the scheme category.
  A rule is never guessed: a missing value gives "needs more information". A scheme whose last date
  has passed, or whose source says no clear rule, is never shown as eligible. Your details are used
  for the check and are not stored unless you tick **Remember these details**; **Clear saved
  details** removes them. An admin can approve or reject each rule, and can re-open the official
  pages. A background task checks the official pages again every `REFRESH_INTERVAL_MINUTES` and
  marks a scheme "unavailable" when the page does not answer, without changing the stored text.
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

The eligibility checker needs no key. `AUTO_REFRESH=0` stops the background source check,
`REFRESH_HOURS` sets how old a check may be (default 168), and `REQUIRE_RULE_APPROVAL=1` makes
an admin approve each new rule before the checker uses it.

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
- `POST /api/eligibility/check`, `DELETE /api/eligibility/details`
- `GET /api/admin/schemes`, `PATCH /api/admin/schemes/{id}`, `GET /api/admin/health`
- `GET /api/admin/rules`, `PATCH /api/admin/rules/{id}`, `POST /api/admin/schemes/{id}/rules`,
  `POST /api/admin/refresh`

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
