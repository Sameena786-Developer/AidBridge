"""Check data.gov.in resources. Never prints the API key.

Usage (from the repo root):
    backend/venv/Scripts/python.exe backend/check_datagov.py                 # check configured IDs
    backend/venv/Scripts/python.exe backend/check_datagov.py <resource-id>   # check one ID
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import datagov  # noqa: E402
from app.config import datagov_resources, env  # noqa: E402


def show(resource_id):
    key = env("DATAGOV_API_KEY")
    if not key:
        print("[ERROR] DATAGOV_API_KEY is not set in backend/.env.")
        print("        Get a key at https://data.gov.in -> My Account -> API key.")
        return 1
    print(f"\nResource {resource_id}")
    page, error = datagov._fetch_page(resource_id, key, 0, "")
    if error:
        print(f"  [FAIL] {error}")
        return 1
    fields = [f.get("id") for f in page.get("field", []) if f.get("id")]
    print(f"  [OK]   {page.get('title', 'untitled')}")
    print(f"  total  {page.get('total', 0)} record(s)")
    print(f"  fields {', '.join(fields[:12])}")
    for record in (page.get("records") or [])[:2]:
        print("  sample " + json.dumps(record, ensure_ascii=False)[:240])
    return 0


def main():
    ids = sys.argv[1:] or datagov_resources()
    if not ids:
        print("[ERROR] No resource ID. Add DATAGOV_RESOURCE_IDS to backend/.env "
              "or pass an ID as an argument.")
        return 1
    results = [show(resource_id) for resource_id in ids]
    return 0 if all(r == 0 for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
