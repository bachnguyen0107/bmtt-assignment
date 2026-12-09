# Server-side input validation: reject invalid input with 400
import re
from decimal import Decimal, InvalidOperation

from flask import abort

USERNAME_RE = re.compile(r"^[A-Za-z0-9_.-]{3,64}$")
EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9]{8,15}$")
STUDENT_CODE_RE = re.compile(r"^[A-Z]{2}[0-9]{4,8}$")
VALID_ROLES = {"student", "lecturer", "registrar", "auditor", "admin"}


def require_int(value):
    #Return a positive int or reject the request with 400.
    try:
        number = int(value)
    except (TypeError, ValueError):
        abort(400)
    if number <= 0:
        abort(400)
    return number


def require_score(value):
    #Return the score as Decimal between 0 and 10 with at most 2 decimals.
    try:
        score = Decimal(str(value).strip())
    except (InvalidOperation, ValueError):
        abort(400)
    if not score.is_finite() or not (0 <= score <= 10):
        abort(400)
    if score.as_tuple().exponent < -2:
        abort(400)
    return score


def require_match(pattern, value):
    value = (value or "").strip()
    if not pattern.fullmatch(value):
        abort(400)
    return value


def require_text(value, max_len):
    value = (value or "").strip()
    if not (1 <= len(value) <= max_len):
        abort(400)
    return value


def optional_match(pattern, value):
    #Empty input becomes None; anything else must match the pattern.
    value = (value or "").strip()
    if value == "":
        return None
    if not pattern.fullmatch(value):
        abort(400)
    return value


def require_role(value):
    value = (value or "").strip()
    if value not in VALID_ROLES:
        abort(400)
    return value