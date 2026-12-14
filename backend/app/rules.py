"""Structured eligibility rules, read from the official scheme text.

A rule is created only when the official text states it. The exact sentence is
kept as the quote, so any person can compare the rule with the source page.
Fixed patterns do the reading, never an AI model, so the result repeats.

Status of a rule:
  approved  the rule may be used by the checker
  pending   a person must approve it first (when REQUIRE_RULE_APPROVAL=1)
  rejected  an admin found the rule wrong; the checker ignores it
"""
import json
import re

from . import db
from .config import env

SUPPORTED = ("min_age", "max_age", "max_income", "gender", "states",
             "education_levels", "categories", "occupations")

INCOME = re.compile(r"income[^.\n\d₹]{0,60}?(?:rs\.?|₹|inr)?\s*"
                    r"(\d[\d,]{2,9}(?:\.\d+)?|\d+(?:\.\d+)?)\s*(lakh|lakhs|lac|crore|crores)?", re.I)
AGE_RANGE = re.compile(r"age[ds]?[^.\n\d]{0,30}(\d{1,2})\s*"
                       r"(?:to|-|–|and|or)\s*(\d{1,2})\s*(?:years|yrs)?", re.I)
MIN_AGE = re.compile(r"(?:minimum|min\.?|not less than|below)\s*age[^.\d]{0,20}(\d{1,2})", re.I)
MIN_AGE_2 = re.compile(r"(\d{1,2})\s*(?:years|yrs)\s*(?:or more|and above|of age|completed)", re.I)
MAX_AGE = re.compile(r"(?:maximum|max\.?|not more than|up to|upper age)[^.\d]{0,25}(\d{1,2})", re.I)

LEVELS = (
    (("10th", "sslc", "matric"), "secondary (10th)"),
    (("12th", "puc", "pu ", "higher secondary", "intermediate", "plus two"), "higher secondary (12th)"),
    (("diploma", "iti", "polytechnic"), "diploma"),
    (("post graduate", "postgraduate", "pg ", "masters", "m.tech", "m.com", "m.a."), "postgraduate"),
    (("graduate", "graduation", "degree", "undergraduate", "b.tech", "b.com", "b.a.", "b.sc"), "undergraduate"),
)
CATEGORIES = (("scheduled caste", "sc"), ("scheduled tribe", "st"), ("obc", "obc"),
              ("other backward", "obc"), ("ews", "ews"), ("minority", "minority"))
OCCUPATIONS = (("farmer", "farmer"), ("agricultur", "farmer"), ("student", "student"))
# Words such as SC, ST and OBC also appear inside other words, so the short
# forms need word boundaries.
SHORT_FORMS = {"sc": r"\bsc\b", "st": r"\bst\b", "obc": r"\bobc\b", "ews": r"\bews\b"}
INDIAN_STATES = ("karnataka", "kerala", "tamil nadu", "telangana", "andhra pradesh",
                 "maharashtra", "delhi", "uttar pradesh", "bihar", "west bengal",
                 "gujarat", "rajasthan", "odisha", "punjab", "haryana", "assam")


# A full stop inside an abbreviation must not end a sentence, or the quote
# would be cut in the middle of the rule.
ABBREV = re.compile(r"\b(Rs|No|Sr|Dr|Smt|Shri|viz|e\.g|i\.e|w\.e\.f)\.", re.I)


def _sentences(text):
    text = ABBREV.sub(r"\1", str(text or ""))
    parts = re.split(r"(?<=[.;])\s+|\n+", text)
    return [p.strip() for p in parts if len(p.strip()) > 12]


def _quote(sentences, pattern):
    """The first sentence that holds the stated value, or an empty string."""
    if not pattern:
        return ""
    for sentence in sentences:
        if pattern in sentence.lower():
            return sentence[:300]
    return ""


def _amount(number, unit):
    try:
        value = float(str(number).replace(",", ""))
    except (TypeError, ValueError):
        return None
    unit = (unit or "").lower()
    if unit.startswith("crore"):
        value *= 10000000
    elif unit.startswith("lac") or unit.startswith("lakh"):
        value *= 100000
    return value if value > 0 else None


def extract(text, criteria=None, jurisdiction=""):
    """Read rules from the official text. Returns [{field, expected, quote}]."""
    text = str(text or "")
    sentences = _sentences(text)
    low = text.lower()
    found = []

    def sane(field, value):
        """A rule from a stray word is worse than no rule."""
        if field == "min_age":
            return 5 <= value <= 90
        if field == "max_age":
            return 6 <= value <= 100
        if field == "max_income":
            return 1000 <= value <= 50000000
        return True

    def add(field, value, quote):
        if field not in SUPPORTED or value in (None, "", [], 0):
            return
        if not sane(field, value):
            return
        if any(f["field"] == field and f["expected"] == value for f in found):
            return
        found.append({"field": field, "expected": value, "quote": quote})

    criteria = criteria if isinstance(criteria, dict) else {}

    # Age
    pair = AGE_RANGE.search(text)
    if pair:
        add("min_age", int(pair.group(1)), _quote(sentences, pair.group(1)))
        add("max_age", int(pair.group(2)), _quote(sentences, pair.group(2)))
    else:
        for pattern, field in ((MIN_AGE, "min_age"), (MIN_AGE_2, "min_age"), (MAX_AGE, "max_age")):
            hit = pattern.search(text)
            if hit:
                add(field, int(hit.group(1)), _quote(sentences, hit.group(1)))

    # Income
    hit = INCOME.search(text)
    if hit:
        value = _amount(hit.group(1), hit.group(2))
        if value:
            add("max_income", int(value), _quote(sentences, hit.group(1).replace(",", "")) or
                next((s for s in sentences if "income" in s.lower()), ""))

    # Gender
    if re.search(r"\b(girls?|women|female|widow)\b", low):
        add("gender", "female", next((s for s in sentences if re.search(r"girls?|women|female", s, re.I)), ""))
    elif re.search(r"only for boys|only for male|male students only", low):
        add("gender", "male", next((s for s in sentences if "male" in s.lower() or "boys" in s.lower()), ""))

    # Education level
    for words, level in LEVELS:
        if any(w in low for w in words):
            add("education_levels", level,
                next((s for s in sentences if any(w in s.lower() for w in words)), ""))

    # Category
    for words, value in CATEGORIES:
        pattern = SHORT_FORMS.get(value, re.escape(words))
        if words in low or re.search(pattern, text, re.I):
            quote = next((s for s in sentences if re.search(re.escape(words) if words in s.lower() else pattern,
                                                             s, re.I)), "")
            add("categories", value, quote)

    # Occupation
    for words, value in OCCUPATIONS:
        if words in low:
            add("occupations", value, next((s for s in sentences if words in s.lower()), ""))

    # State, only when the text states it
    stated_state = next((s for s in INDIAN_STATES if s in low), "")
    if stated_state:
        add("states", stated_state, next((s for s in sentences if stated_state in s.lower()), ""))
    else:
        name = str(jurisdiction or "").lower().strip()
        if name in INDIAN_STATES:
            add("states", name, "")

    # A value that only the AI extraction found is kept when the text shows it too.
    for field in ("min_age", "max_age", "max_income"):
        value = criteria.get(field)
        if value in (None, ""):
            continue
        if str(value).split(".")[0] in text.replace(",", ""):
            add(field, int(float(value)), _quote(sentences, "eligibility") or "")
    for field in ("states", "occupations", "education_levels", "categories", "gender"):
        for value in criteria.get(field) or []:
            label = str(value).lower()
            if label and label.split("(")[0].strip() in low:
                add(field, label, next((s for s in sentences if label.split("(")[0].strip() in s.lower()), ""))
    return found


def approval_required():
    return env("REQUIRE_RULE_APPROVAL", "0") == "1"


def active_rows(scheme_id):
    rows = db.query("SELECT * FROM scheme_rules WHERE scheme_id = ? ORDER BY id", (scheme_id,))
    if approval_required():
        return [r for r in rows if r["status"] == "approved"]
    return [r for r in rows if r["status"] != "rejected"]


def read_expected(row):
    try:
        return json.loads(row["expected"])
    except (TypeError, ValueError):
        return row["expected"]


def criteria_from(rows):
    """Turn rule rows into the criteria shape that eligibility.evaluate reads."""
    criteria = {}
    for row in rows:
        value = read_expected(row)
        if row["field"] in ("min_age", "max_age", "max_income"):
            criteria[row["field"]] = value
        else:
            criteria.setdefault(row["field"], []).append(value)
    return criteria


def sync(scheme_id, criteria, text, source_url, jurisdiction=""):
    """Refresh the extracted rules of one scheme. Decisions of an admin stay."""
    found = extract(text, criteria, jurisdiction)
    kept = db.query("SELECT id, field, expected FROM scheme_rules WHERE scheme_id = ? "
                    "AND status != 'pending'", (scheme_id,))
    known = {(r["field"], json.dumps(read_expected(r), sort_keys=True)) for r in kept}
    new_rows = [f for f in found if (f["field"], json.dumps(f["expected"], sort_keys=True)) not in known]
    if not new_rows:
        return 0
    status = "pending" if approval_required() else "approved"
    stamp = db.now()
    for item in new_rows:
        db.execute("""INSERT INTO scheme_rules (scheme_id, field, expected, mandatory, quote,
                      source_url, status, retrieved_at, verified_at) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (scheme_id, item["field"], json.dumps(item["expected"]), 1, item["quote"],
                    source_url, status, stamp, stamp if status == "approved" else None))
    db.execute("""INSERT INTO scheme_history (scheme_id, name, change, detail, source_url, created_at)
                  VALUES (?,?,?,?,?,?)""",
               (scheme_id, "", "rules_synced", f"{len(new_rows)} rule(s) read from the official text",
                source_url, stamp))
    return len(new_rows)


def set_status(rule_id, status):
    if status not in ("approved", "pending", "rejected"):
        return False
    db.execute("UPDATE scheme_rules SET status = ?, verified_at = ? WHERE id = ?",
               (status, db.now() if status == "approved" else None, rule_id))
    return True


def public_rows(scheme_id):
    return [{"id": r["id"], "field": r["field"], "expected": read_expected(r),
             "mandatory": bool(r["mandatory"]), "quote": r["quote"],
             "source_url": r["source_url"], "status": r["status"],
             "retrieved_at": r["retrieved_at"], "verified_at": r["verified_at"]}
            for r in db.query("SELECT * FROM scheme_rules WHERE scheme_id = ? ORDER BY id", (scheme_id,))]
