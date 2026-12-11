"""data.gov.in dataset reader.

This part is optional. If the key or the resource IDs are missing, AidBridge
still works with Tavily and Gemini.

Each dataset comes from a resource ID on its data.gov.in API page. We never
guess a resource ID, and we never invent a field value: records are shown as
they come from the portal.
"""
import hashlib
import json
import logging
import time

import requests

from .config import datagov_resources, env

log = logging.getLogger("aidbridge.datagov")

API = "https://api.data.gov.in/resource/{resource_id}"
# data.gov.in does not answer the default python-requests user agent.
HEADERS = {"User-Agent": "AidBridge/1.1 (data.gov.in client)", "Accept": "application/json"}
PAGE_SIZE = 100
MAX_RECORDS = 300
DATASET_URL = "https://data.gov.in/resource/{resource_id}"


def _http_note(response):
    """Short text for one failed response. Never contains the key or the URL."""
    code = getattr(response, "status_code", None)
    if code in (401, 403):
        return "data.gov.in rejected the API key (HTTP %s)." % code
    if code == 404:
        return "data.gov.in has no dataset with this resource ID (HTTP 404)."
    if code == 429:
        return "data.gov.in rate limit reached (HTTP 429)."
    return f"data.gov.in request failed (HTTP {code})."


def _fetch_page(resource_id, api_key, offset, state):
    """One page of one dataset. Returns (payload, error_text)."""
    params = {"api-key": api_key, "format": "json", "limit": PAGE_SIZE, "offset": offset}
    state_field = env("DATAGOV_STATE_FIELD")
    if state_field and state:
        params[f"filters[{state_field}]"] = state

    for attempt in range(3):
        try:
            r = requests.get(API.format(resource_id=resource_id), params=params,
                             headers=HEADERS, timeout=30)
        except requests.Timeout:
            if attempt < 2:
                time.sleep(1.5)
                continue
            return None, "data.gov.in did not answer in time."
        except requests.RequestException:
            if attempt < 2:
                time.sleep(1.5)
                continue
            return None, "data.gov.in could not be reached (network error)."
        if r.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            wait = 2
            try:
                wait = min(float(r.headers.get("Retry-After", 2)), 5)
            except (TypeError, ValueError):
                pass
            time.sleep(wait)  # back off, then retry
            continue
        if r.status_code != 200:
            return None, _http_note(r)
        try:
            return r.json(), ""
        except ValueError:
            return None, "data.gov.in sent a reply that is not JSON."
    return None, "data.gov.in rate limit reached."


def _record_key(record):
    return hashlib.sha1(json.dumps(record, sort_keys=True, default=str).encode()).hexdigest()


def fetch_resource(resource_id, api_key, state=""):
    """All pages of one dataset, up to MAX_RECORDS. Returns (dataset, error_text)."""
    records, fields, title, total = [], [], "", 0
    offset, seen, note = 0, set(), ""
    while offset < MAX_RECORDS:
        payload, error = _fetch_page(resource_id, api_key, offset, state)
        if error and state and env("DATAGOV_STATE_FIELD") and "HTTP 400" in error:
            # This dataset has no such column, so show every state instead.
            if not note:
                note = (f"State filter '{env('DATAGOV_STATE_FIELD')}' is not a column of this dataset, "
                        "so all states are shown.")
            payload, error = _fetch_page(resource_id, api_key, offset, "")
        if error:
            return None, error
        title = title or payload.get("title", "")
        if not fields:
            fields = [f.get("id") for f in payload.get("field", []) if f.get("id")]
        total = int(payload.get("total") or total or 0)
        page = payload.get("records") or []
        for record in page:
            key = _record_key(record)
            if key not in seen:  # drop duplicates across pages and datasets
                seen.add(key)
                records.append(record)
        if len(page) < PAGE_SIZE or (total and offset + PAGE_SIZE >= total):
            break
        offset += PAGE_SIZE

    dataset = {
        "resource_id": resource_id,
        "status": "ok",
        "title": title or f"data.gov.in dataset {resource_id}",
        "total": total,
        "fields": fields,
        "records": records,
        "note": note,
        "source_url": DATASET_URL.format(resource_id=resource_id),
    }
    return dataset, ""


def collect(state=""):
    """Read every configured dataset and return one flat result.

    The shape keeps the old keys (status, title, total, fields, records,
    resource_id, message) so the frontend keeps working. `datasets` holds the
    per-dataset details, including the official source link.
    """
    api_key = env("DATAGOV_API_KEY")
    resources = datagov_resources()
    empty = {"records": [], "fields": [], "total": 0, "title": "",
             "resource_id": "", "datasets": []}
    if not api_key or not resources:
        return {"status": "not_configured", **empty,
                "message": "Add DATAGOV_API_KEY and DATAGOV_RESOURCE_IDS to backend/.env "
                           "to show data.gov.in data."}

    datasets, records, fields, seen, messages = [], [], [], set(), []
    for resource_id in resources:
        dataset, error = fetch_resource(resource_id, api_key, state)
        if error:
            log.warning("data.gov.in resource %s failed: %s", resource_id, error)
            datasets.append({"resource_id": resource_id, "status": "error", "message": error,
                             "source_url": DATASET_URL.format(resource_id=resource_id)})
            messages.append(f"{resource_id}: {error}")
            continue
        datasets.append({k: dataset[k] for k in ("resource_id", "status", "title", "total", "source_url")})
        for name in dataset["fields"]:
            if name not in fields:
                fields.append(name)
        for record in dataset["records"]:
            key = _record_key(record)
            if key in seen:
                continue
            seen.add(key)
            records.append({**record, "_dataset": dataset["title"],
                            "_resource_id": resource_id, "_source_url": dataset["source_url"]})

    ok = [d for d in datasets if d["status"] == "ok"]
    return {
        "status": "ok" if ok else "error",
        "message": " ".join(messages) if not ok else "",
        "title": " · ".join(d["title"] for d in ok),
        "total": sum(d.get("total", 0) for d in ok),
        "fields": fields,
        "records": records[:MAX_RECORDS],
        "resource_id": ", ".join(d["resource_id"] for d in ok),
        "datasets": datasets,
        "source_url": "https://data.gov.in",
        "note": "Records are copied from data.gov.in. A dataset can show funds, "
                "beneficiaries or counts, not eligibility rules.",
    }
