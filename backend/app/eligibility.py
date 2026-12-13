"""Deterministic eligibility checks.

The AI only reports the rules that the official page states. This module
compares those rules with the user profile, so the result is repeatable and
never invented. A rule that is not stated is never assumed, and an unknown
value is never treated as a pass.

Each rule is also returned as structured data (`rules`), so the interface can
explain the decision in English, Kannada or Hindi without translating prose.

Status values:
  eligible      every stated rule passes
  potential     some stated rules pass and none fail, but some are unread
  verify        a stated rule needs data we do not have, or no rule is stated
  not_eligible  a stated rule clearly fails
"""
NOT_STATED = {"", "not stated", "not stated in source", "none", "null", "n/a", "na",
              "prefer not to say", "not given", "unknown"}


def _text(value):
    return "" if value is None else str(value).strip()


def _given(value):
    return _text(value).lower() not in NOT_STATED


def _number(value):
    try:
        return float(str(value).replace(",", "").replace("₹", "").strip())
    except (TypeError, ValueError):
        return None


def _items(value):
    if not value:
        return []
    if isinstance(value, str):
        value = [value]
    try:
        return [str(v).strip().lower() for v in value if _given(v)]
    except TypeError:
        return []


def _money(amount):
    return f"₹{amount:,.0f}"


def _matches(mine, wanted):
    return any(w in mine or mine in w for w in wanted)


def _rule(field, state, expected, actual, text):
    return {"field": field, "state": state, "expected": expected, "actual": actual, "text": text}


def evaluate(profile, criteria):
    """Compare a profile with rules taken from the official page."""
    criteria = criteria if isinstance(criteria, dict) else {}
    checked, failed, unknown, rules = [], [], [], []
    stated = 0

    age = _number(profile.get("age"))
    min_age, max_age = _number(criteria.get("min_age")), _number(criteria.get("max_age"))
    if min_age is not None:
        stated += 1
        if age is None:
            unknown.append(f"The source states a minimum age of {min_age:g}.")
            rules.append(_rule("min_age", "unknown", min_age, None,
                               f"Minimum age is {min_age:g}. Add your age to check it."))
        elif age < min_age:
            failed.append(f"Minimum age is {min_age:g}; your age is {age:g}.")
            rules.append(_rule("min_age", "fail", min_age, age, f"Minimum age is {min_age:g}."))
        else:
            checked.append(f"Your age {age:g} meets the minimum age of {min_age:g}.")
            rules.append(_rule("min_age", "pass", min_age, age, f"Minimum age is {min_age:g}."))
    if max_age is not None:
        stated += 1
        if age is None:
            unknown.append(f"The source states a maximum age of {max_age:g}.")
            rules.append(_rule("max_age", "unknown", max_age, None, f"Maximum age is {max_age:g}."))
        elif age > max_age:
            failed.append(f"Maximum age is {max_age:g}; your age is {age:g}.")
            rules.append(_rule("max_age", "fail", max_age, age, f"Maximum age is {max_age:g}."))
        else:
            checked.append(f"Your age {age:g} is within the maximum age of {max_age:g}.")
            rules.append(_rule("max_age", "pass", max_age, age, f"Maximum age is {max_age:g}."))

    income = _number(profile.get("annual_income"))
    max_income = _number(criteria.get("max_income"))
    if max_income is not None:
        stated += 1
        if income is None:
            unknown.append(f"The source states an income limit of {_money(max_income)} a year.")
            rules.append(_rule("max_income", "unknown", max_income, None,
                               f"Yearly income limit is {_money(max_income)}."))
        elif income > max_income:
            failed.append(f"Yearly income limit is {_money(max_income)}; your income is {_money(income)}.")
            rules.append(_rule("max_income", "fail", max_income, income,
                               f"Yearly income limit is {_money(max_income)}."))
        else:
            checked.append(f"Your yearly income {_money(income)} is within the limit of {_money(max_income)}.")
            rules.append(_rule("max_income", "pass", max_income, income,
                               f"Yearly income limit is {_money(max_income)}."))

    wanted_gender = _items(criteria.get("gender"))
    if wanted_gender:
        stated += 1
        mine = _text(profile.get("gender")).lower()
        if not _given(mine) or mine not in ("female", "male", "other"):
            unknown.append(f"The source limits this scheme to {', '.join(wanted_gender)} applicants.")
            rules.append(_rule("gender", "unknown", ", ".join(wanted_gender), mine or None,
                               f"Only for {', '.join(wanted_gender)} applicants."))
        elif _matches(mine, wanted_gender):
            checked.append(f"Your gender ({mine}) matches the scheme rule.")
            rules.append(_rule("gender", "pass", ", ".join(wanted_gender), mine,
                               f"Only for {', '.join(wanted_gender)} applicants."))
        else:
            failed.append(f"The scheme is for {', '.join(wanted_gender)} applicants.")
            rules.append(_rule("gender", "fail", ", ".join(wanted_gender), mine,
                               f"Only for {', '.join(wanted_gender)} applicants."))

    for key, label, field in (("states", "state", "state"),
                              ("occupations", "occupation", "occupation"),
                              ("education_levels", "education level", "education_level"),
                              ("categories", "category", "category")):
        wanted = _items(criteria.get(key))
        if not wanted:
            continue
        stated += 1
        mine = _text(profile.get(field)).lower()
        expected = ", ".join(wanted)
        if not _given(mine):
            unknown.append(f"The source limits this scheme by {label}: {expected}.")
            rules.append(_rule(key, "unknown", expected, None, f"Limited by {label}: {expected}."))
        elif _matches(mine, wanted):
            checked.append(f"Your {label} ({mine}) matches the scheme rule.")
            rules.append(_rule(key, "pass", expected, mine, f"Limited by {label}: {expected}."))
        elif key == "education_levels":
            unknown.append(f"The source asks for education level: {expected}. "
                           f"Check that your level ({mine}) counts.")
            rules.append(_rule(key, "unknown", expected, mine, f"Education level: {expected}."))
        else:
            failed.append(f"The scheme is limited to {label}: {expected}.")
            rules.append(_rule(key, "fail", expected, mine, f"Limited by {label}: {expected}."))

    if failed:
        status = "not_eligible"
    elif unknown:
        status = "verify"
    elif checked:
        status = "eligible" if stated == len(checked) else "potential"
    else:
        status = "verify"

    reasons = []
    if not stated:
        reasons.append("The official page does not state clear eligibility rules. Check the source.")
    else:
        reasons.append(f"Checked {stated} rule(s) from the official page. No AI guess is used.")
    return {"status": status, "checked": checked, "failed": failed,
            "unknown": unknown, "reasons": reasons, "rules": rules,
            "rules_stated": stated}
