"""Smoke test the running API with a throwaway user.

Uses only the HTTP API, so it tests the same paths the web page uses.
Run it while the backend is up:
  backend/venv/Scripts/python.exe scripts/smoke-test.py [base_url]
It writes a temporary PDF and prints status codes. It never prints a token.
"""
import json
import os
import sys
import tempfile

import fitz
import requests

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8010").rstrip("/")
EMAIL = "smoke@example.com"
PASSWORD = "smoke-pass-123"

ok, failed = 0, 0


def check(name, response, want=200):
    global ok, failed
    good = response.status_code == want
    body = ""
    try:
        body = json.dumps(response.json())[:160]
    except ValueError:
        body = response.text[:160]
    print(f"{'PASS' if good else 'FAIL'} {name}: {response.status_code} {body}")
    if good:
        ok += 1
    else:
        failed += 1
    return response


print(f"Testing {BASE}")
health = check("health", requests.get(f"{BASE}/api/health", timeout=10))
print("  configured:", health.json().get("configured"))

r = requests.post(f"{BASE}/api/auth/register", json={"email": EMAIL, "password": PASSWORD}, timeout=20)
if r.status_code == 409:
    r = requests.post(f"{BASE}/api/auth/login", json={"email": EMAIL, "password": PASSWORD}, timeout=20)
check("register or login", r)
token = r.json()["token"]
H = {"Authorization": f"Bearer {token}"}

check("me", requests.get(f"{BASE}/api/auth/me", headers=H, timeout=10))
check("bad token is refused", requests.get(f"{BASE}/api/auth/me", headers={"Authorization": "Bearer abc.def"}, timeout=10), 401)

check("upload without consent", requests.post(f"{BASE}/api/documents", headers=H,
                                             files={"file": ("x.pdf", b"%PDF-1.4 test", "application/pdf")}, timeout=20), 403)
check("consent", requests.post(f"{BASE}/api/consent", headers=H, timeout=10))

path = os.path.join(tempfile.gettempdir(), "aidbridge-smoke-income.pdf")
doc = fitz.open()
page = doc.new_page()
page.insert_text((60, 80), "GOVERNMENT OF KARNATAKA\nINCOME CERTIFICATE", fontsize=14)
page.insert_text((60, 120), "Name: Ravi Kumar\nAnnual Income: 150000\nCaste: OBC", fontsize=11)
doc.save(path)
doc.close()

with open(path, "rb") as fh:
    upload = check("upload document", requests.post(f"{BASE}/api/documents", headers=H,
                                                    files={"file": ("income.pdf", fh, "application/pdf")},
                                                    data={"language": "en"}, timeout=120))
document = upload.json().get("document", {}) if upload.ok else {}
print("  type:", document.get("doc_type"), "confidence:", document.get("confidence"),
      "fields:", {k: v for k, v in (document.get("fields") or {}).items() if v})

check("list documents", requests.get(f"{BASE}/api/documents", headers=H, timeout=15))
if document.get("id"):
    check("confirm document", requests.patch(f"{BASE}/api/documents/{document['id']}", headers=H,
                                             json={"fields": document.get("fields"), "review_status": "confirmed"}, timeout=15))
    check("download document", requests.get(f"{BASE}/api/documents/{document['id']}/file", headers=H, timeout=15))

check("profile save", requests.put(f"{BASE}/api/profile", headers=H,
                                   json={"data": {"age": 20, "state": "Karnataka", "annual_income": 150000,
                                                  "education_level": "Undergraduate"}}, timeout=15))
check("readiness (empty)", requests.get(f"{BASE}/api/readiness", headers=H, timeout=15))
check("saved (empty)", requests.get(f"{BASE}/api/saved", headers=H, timeout=15))
check("deadlines (empty)", requests.get(f"{BASE}/api/deadlines", headers=H, timeout=15))
check("applications (empty)", requests.get(f"{BASE}/api/applications", headers=H, timeout=15))
check("admin is blocked for citizens", requests.get(f"{BASE}/api/admin/health", headers=H, timeout=15), 403)
check("portals", requests.get(f"{BASE}/api/portals", timeout=15))
check("search", requests.post(f"{BASE}/api/schemes/search", headers=H, timeout=240,
                              json={"query": "post matric scholarship", "state": "Karnataka",
                                    "age": 20, "annual_income": 150000,
                                    "education_level": "Undergraduate"}))

if os.path.exists(path):
    os.remove(path)

print(f"\n{ok} passed, {failed} failed")
sys.exit(1 if failed else 0)
