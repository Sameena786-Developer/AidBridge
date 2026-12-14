"""Smart eligibility checker: compare a profile with stored, sourced rules.

Only the rules that were read from an official page are used. The comparison is
plain Python (`eligibility.evaluate`), so the same details always give the same
answer. No AI model decides a result here.

Result values:
  eligible      every stated rule matches
  potential     some stated rules match, none fail, some are unchecked
  needs_info    a rule needs a detail the user did not give
  manual        the source states no rule, is unverified, or cannot be reached
  ineligible    a stated rule clearly fails
"""
from . import db, rules
from .config import env
from .discovery import deadline_status, is_official, today
from .eligibility import evaluate

CATEGORY_WORDS = (
    ("healthcare", ("health", "hospital", "medical", "ayushman", "insurance", "dialysis")),
    ("employment", ("employment", "skill", "apprentice", "job", "unemployment", "self employment")),
    ("education", ("education", "tuition", "hostel", "school", "college", "fellowship", "coaching")),
    ("scholarship", ("scholarship", "stipend", "bursary", "fee waiver")),
)


def category_of(row):
    text = f"{row['name']} {row['description']} {row['benefits']}".lower()
    for name, words in CATEGORY_WORDS:
        if any(w in text for w in words):
            return name
    return "other"


def government_of(row):
    level = str(row["education_level"] or "").lower()
    if level in ("central", "state"):
        return level
    if row["jurisdiction"]:
        return "state"
    return "central" if is_official(row["source_url"] or "") else "unknown"


def item_from_row(row, profile):
    """One result card. The shape matches a search result, so the page reuses it."""
    rule_rows = rules.active_rows(row["id"])
    criteria = rules.criteria_from(rule_rows) or db.load_json(row["criteria"], {})
    check = evaluate(profile, criteria)
    expired = bool(row["closing_date"] and row["closing_date"] < today())
    unreachable = row["source_status"] == "unavailable"
    verified_source = row["verification_status"] == "verified_source"

    if not check["rules_stated"]:
        status = "manual"
        check["reasons"].append("No eligibility rule could be read from the official page. "
                                "Open the source and check the rules by hand.")
    elif expired:
        # A closed scheme is not a match, but it is not a refusal either.
        status = "manual" if check["status"] in ("eligible", "potential") else (
            "ineligible" if check["status"] == "not_eligible" else "needs_info")
    elif check["status"] == "not_eligible":
        status = "ineligible"
    elif check["status"] == "eligible":
        status = "eligible" if verified_source and not unreachable else "manual"
    elif check["status"] == "potential":
        status = "potential"
    elif check["unknown"]:
        status = "needs_info"
    else:
        status = "manual"
    if not verified_source:
        check["reasons"].append("The source is not marked as checked by an admin, so confirm this result.")
    if unreachable:
        check["reasons"].append("The last source check failed. The rule text may be out of date.")
    if expired:
        check["reasons"].append(f"The stated last date ({row['closing_date']}) has passed.")

    return {
        "id": row["id"], "name": row["name"], "department": row["department"],
        "description": row["description"], "benefits": row["benefits"],
        "eligibility": row["eligibility"], "documents": row["documents"],
        "application_process": row["application_process"], "apply_url": row["apply_url"] or row["source_url"],
        "source_url": row["source_url"], "official": bool(row["official"]),
        "level": row["education_level"], "state": row["jurisdiction"], "criteria": criteria,
        "closing_date": row["closing_date"], "deadline_source": row["deadline_source"],
        "deadline_status": deadline_status(row),
        "opening_date": row["opening_date"], "deadline_verified_at": row["deadline_verified_at"],
        "verification_status": row["verification_status"],
        "verification_note": row["verification_note"],
        "verified_at": row["verified_at"], "source_status": row["source_status"],
        "last_verified": row["verified_at"] or row["last_checked_at"] or "",
        "search_date": (row["verified_at"] or row["last_checked_at"] or row["updated_at"] or "")[:10],
        "check_status": status, "expired": expired,
        "category": category_of(row), "government": government_of(row),
        "karnataka": "karnataka" in f"{row['jurisdiction']} {row['name']} {row['department']}".lower(),
        "rules": rules.public_rows(row["id"]),
        "rules_reviewed": any(r["status"] == "approved" for r in
                              db.query("SELECT status FROM scheme_rules WHERE scheme_id = ?", (row["id"],))),
        "eligibility_check": check,
    }


PROFILE_KEYS = ("age", "state", "district", "gender", "annual_income", "category", "occupation",
                "education_level", "course", "institution_type", "academic_year",
                "marks_percentage", "disability", "employment")


def clean_profile(profile):
    """Keep only the fields the check uses, with short, safe values."""
    out = {}
    for key in PROFILE_KEYS:
        value = (profile or {}).get(key)
        if value in (None, "", "null"):
            continue
        out[key] = str(value).strip()[:120]
    for key in ("age", "annual_income", "marks_percentage"):
        if key in out:
            try:
                out[key] = float(out[key].replace(",", "").replace("₹", ""))
            except ValueError:
                out.pop(key)
    return out


def check(profile):
    """Check every stored scheme against the profile. Group the results."""
    profile = clean_profile(profile)
    rows = db.query("SELECT * FROM schemes WHERE verification_status != 'rejected' "
                    "ORDER BY updated_at DESC LIMIT 300")
    items = [item_from_row(row, profile) for row in rows]
    groups = {name: [] for name in ("eligible", "potential", "needs_info", "manual", "ineligible")}
    for item in items:
        groups[item["check_status"]].append(item)
    without_rules = sum(1 for i in items if not i["eligibility_check"]["rules_stated"])
    warnings = []
    if not items:
        warnings.append("No scheme is stored yet. Run a search on the Discover page first.")
    elif without_rules == len(items):
        warnings.append("No scheme in the database has readable eligibility rules yet. "
                        "Open the official pages, or ask an admin to read the rules.")
    if any(i["source_status"] == "unavailable" for i in items):
        warnings.append("The last check could not open some official sources. "
                        "Those results need manual verification.")
    return {
        "checked_at": db.now(), "total": len(items),
        "summary": {name: len(list_items) for name, list_items in groups.items()},
        "groups": groups,
        "warnings": warnings,
        "data": {
            "schemes": len(items),
            "with_rules": len(items) - without_rules,
            "reviewed": sum(1 for i in items if i["rules_reviewed"]),
            "approval_required": rules.approval_required(),
            "last_source_check": (db.one("SELECT MAX(checked_at) AS at FROM source_checks") or {}).get("at", ""),
        },
        "disclaimer": ("These results compare your details with rules copied from official pages. "
                       "AidBridge does not approve you. Only the responsible department can do that."),
    }


def backfill_rules(limit=300):
    """Read rules for schemes that were stored before the rule table existed."""
    rows = db.query("SELECT s.id, s.criteria, s.eligibility, s.source_url, s.jurisdiction FROM schemes s "
                    "WHERE NOT EXISTS (SELECT 1 FROM scheme_rules r WHERE r.scheme_id = s.id) LIMIT ?",
                    (limit,))
    added = 0
    for row in rows:
        added += rules.sync(row["id"], db.load_json(row["criteria"], {}), row["eligibility"],
                            row["source_url"], row["jurisdiction"])
    return {"schemes": len(rows), "rules": added}


def refresh_due(due_hours=None, limit=6):
    """Open the official page of schemes that were not checked recently.

    A failed request keeps the stored rules and marks the source unavailable.
    Nothing is overwritten with data from a page that did not answer.
    """
    from datetime import datetime, timedelta, timezone

    from .discovery import check_source

    hours = int(env("REFRESH_HOURS", str(due_hours or 168)))
    cutoff = (datetime.now(timezone.utc) - timedelta(hours=hours)).isoformat(timespec="seconds")
    rows = db.query("SELECT id, name, source_url, source_status, verification_status, updated_at, "
                    "verified_at FROM schemes WHERE source_url != '' AND "
                    "(last_checked_at IS NULL OR last_checked_at < ?) "
                    "ORDER BY last_checked_at IS NOT NULL, last_checked_at LIMIT ?",
                    (cutoff, limit))
    changed, failed = 0, 0
    for row in rows:
        result = check_source(row["source_url"])
        status = "verified" if result["ok"] else "unavailable"
        db.execute("UPDATE schemes SET source_status = ?, last_checked_at = ? WHERE id = ?",
                   (status, db.now(), row["id"]))
        db.execute("INSERT INTO source_checks (scheme_id, url, ok, status_code, checked_at) VALUES (?,?,?,?,?)",
                   (row["id"], row["source_url"], int(result["ok"]), result["status_code"], db.now()))
        if status != row["source_status"]:
            db.execute("""INSERT INTO scheme_history (scheme_id, name, change, detail, source_url, created_at)
                          VALUES (?,?,?,?,?,?)""",
                       (row["id"], row["name"], "source_status",
                        f"{row['source_status']} -> {status}", row["source_url"], db.now()))
            changed += 1
        if not result["ok"]:
            failed += 1
    return {"checked": len(rows), "changed": changed, "failed": failed}
