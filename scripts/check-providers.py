"""Check the Tavily, Gemini and OpenAI keys from backend/.env.

Prints status codes and short error text. Never prints a key.
Run: backend/venv/Scripts/python.exe scripts/check-providers.py
"""
import os
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
ENV = ROOT / "backend" / ".env"

values = {}
for line in ENV.read_text(encoding="utf-8", errors="replace").splitlines():
    line = line.strip()
    if not line or line.startswith("#") or "=" not in line:
        continue
    k, v = line.split("=", 1)
    values[k.strip()] = v.strip()

def short(text, n=220):
    text = " ".join(str(text).split())
    return text[:n]

print("== keys ==")
for k in ("TAVILY_API_KEY", "GEMINI_API_KEY", "OPENAI_API_KEY"):
    v = values.get(k, "")
    print(f"{k}: {'set, length ' + str(len(v)) if v else 'MISSING'}")

tav = values.get("TAVILY_API_KEY", "")
print("\n== Tavily ==")
if not tav:
    print("no key")
else:
    try:
        r = requests.post("https://api.tavily.com/search",
                          headers={"Authorization": f"Bearer {tav}"},
                          json={"query": "Karnataka scholarship official", "max_results": 2},
                          timeout=45)
        print("status", r.status_code)
        if r.ok:
            data = r.json()
            print("results", len(data.get("results", [])))
            for item in data.get("results", [])[:2]:
                print(" -", short(item.get("url"), 90))
        else:
            print("body", short(r.text))
    except requests.RequestException as exc:
        print("network error", exc.__class__.__name__)

gem = values.get("GEMINI_API_KEY", "")
model = values.get("GEMINI_MODEL") or "gemini-2.5-flash"
print("\n== Gemini ==")
if not gem:
    print("no key")
else:
    try:
        r = requests.get("https://generativelanguage.googleapis.com/v1beta/models",
                         headers={"x-goog-api-key": gem}, timeout=45)
        print("list models status", r.status_code)
        if r.ok:
            names = [m.get("name", "") for m in r.json().get("models", [])]
            print("model count", len(names))
            print("flash models", [n for n in names if "flash" in n][:8])
        else:
            print("list body", short(r.text))
    except requests.RequestException as exc:
        print("list network error", exc.__class__.__name__)

    for name in [model, "gemini-2.5-flash", "gemini-2.0-flash"]:
        try:
            r = requests.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{name}:generateContent",
                headers={"x-goog-api-key": gem},
                json={"contents": [{"parts": [{"text": "Reply with {\"ok\": true} only."}]}],
                      "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}},
                timeout=60)
            print(f"generate {name}: status {r.status_code}")
            if not r.ok:
                print("  body", short(r.text))
            else:
                try:
                    print("  text", short(r.json()["candidates"][0]["content"]["parts"][0]["text"], 80))
                except (KeyError, IndexError):
                    print("  unexpected shape", short(r.text, 160))
        except requests.RequestException as exc:
            print(f"generate {name}: network error {exc.__class__.__name__}")

opn = values.get("OPENAI_API_KEY", "")
print("\n== OpenAI ==")
if not opn:
    print("no key")
else:
    try:
        r = requests.get("https://api.openai.com/v1/models",
                         headers={"Authorization": f"Bearer {opn}"}, timeout=45)
        print("status", r.status_code)
        if not r.ok:
            print("body", short(r.text))
    except requests.RequestException as exc:
        print("network error", exc.__class__.__name__)
