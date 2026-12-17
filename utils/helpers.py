"""Shared helpers: validation, dates, money formatting, API errors."""
import re
from datetime import date, datetime, timedelta

from flask import request

ORDER_STATUSES = ["Order Placed", "Processing", "Shipped", "Out for Delivery", "Delivered", "Cancelled"]
PROGRESS_STEPS = ORDER_STATUSES[:5]
OPEN_STATUSES = ORDER_STATUSES[:4]          # not delivered, not cancelled
PAYMENT_METHODS = ["UPI", "Credit Card", "Debit Card", "Net Banking", "Cash on Delivery"]
PAYMENT_STATUSES = ["Paid", "Pending", "Refunded", "Failed", "Cancelled"]

EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{7,17}$")


class ApiError(Exception):
    def __init__(self, message, status=400, field=None):
        super().__init__(message)
        self.message = message
        self.status = status
        self.field = field


# ---------------------------------------------------------------- dates
def now() -> datetime:
    return datetime.now().replace(microsecond=0)


def today() -> date:
    return date.today()


def fmt_dt(value) -> str:
    return value.strftime("%Y-%m-%d %H:%M:%S")


def fmt_d(value) -> str:
    return value.strftime("%Y-%m-%d")


def as_dt(value):
    """Accept str / date / datetime from either DB backend and return datetime (or None)."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day)
    text = str(value).strip().replace("T", " ")
    for pattern in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(text[:19] if len(text) > 16 else text, pattern)
        except ValueError:
            continue
    return None


def as_date(value):
    d = as_dt(value)
    return d.date() if d else None


def parse_date(text, label="Date", required=False):
    if text in (None, ""):
        if required:
            raise ApiError(f"{label} is required.", field=label)
        return None
    d = as_dt(text)
    if d is None:
        raise ApiError(f"{label} is not a valid date (use YYYY-MM-DD).")
    return d.date()


def parse_datetime(text, label="Date", required=False):
    if text in (None, ""):
        if required:
            raise ApiError(f"{label} is required.", field=label)
        return None
    d = as_dt(text)
    if d is None:
        raise ApiError(f"{label} is not a valid date/time.")
    return d


def resolve_range(args, default="30"):
    """Return (start_date | None, end_date). None start == all time."""
    s = parse_date(args.get("start"), "Start date")
    e = parse_date(args.get("end"), "End date")
    t = today()
    if s and e:
        if s > e:
            raise ApiError("Start date must be before end date.")
        return s, e
    rng = str(args.get("range") or default)
    if rng == "all":
        return None, t
    try:
        days = max(1, min(int(rng), 3650))
    except ValueError:
        days = 30
    return t - timedelta(days=days - 1), t


def bounds(start, end):
    """Half-open string bounds for DATETIME comparisons: [start, end+1day)."""
    lo = fmt_d(start) if start else None
    hi = fmt_d(end + timedelta(days=1)) if end else None
    return lo, hi


def prev_period(start, end):
    length = (end - start).days + 1
    return start - timedelta(days=length), start - timedelta(days=1)


def pct_change(current, previous):
    current, previous = float(current or 0), float(previous or 0)
    if previous == 0:
        return None if current == 0 else 100.0
    return round((current - previous) / previous * 100, 1)


# ---------------------------------------------------------------- money
def inr(value, decimals=0, symbol="₹") -> str:
    v = float(value or 0)
    neg = v < 0
    v = abs(v)
    whole, _, frac = f"{v:.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = f"{head},{tail}"
    out = f"{symbol}{whole}" + (f".{frac}" if frac else "")
    return f"-{out}" if neg else out


# ---------------------------------------------------------------- validation
def json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ApiError("Invalid request data.")
    return data


def clean_text(value, label, max_len=255, required=True):
    text = "" if value is None else str(value).strip()
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    if not text:
        if required:
            raise ApiError(f"{label} is required.", field=label)
        return None
    if len(text) > max_len:
        raise ApiError(f"{label} must be at most {max_len} characters.", field=label)
    return text


def to_int(value, label, minimum=None, maximum=None, required=True):
    if value in (None, ""):
        if required:
            raise ApiError(f"{label} is required.", field=label)
        return None
    try:
        if isinstance(value, float) and not value.is_integer():
            raise ValueError
        n = int(str(value).strip())
    except (ValueError, TypeError):
        raise ApiError(f"{label} must be a whole number.", field=label)
    if minimum is not None and n < minimum:
        raise ApiError(f"{label} must be at least {minimum}.", field=label)
    if maximum is not None and n > maximum:
        raise ApiError(f"{label} must be at most {maximum}.", field=label)
    return n


def to_money(value, label, minimum=0.0, maximum=10_000_000.0):
    if value in (None, ""):
        raise ApiError(f"{label} is required.", field=label)
    try:
        n = round(float(str(value).strip()), 2)
    except (ValueError, TypeError):
        raise ApiError(f"{label} must be a number.", field=label)
    if n != n or n in (float("inf"), float("-inf")):
        raise ApiError(f"{label} must be a valid number.", field=label)
    if n < minimum:
        raise ApiError(f"{label} must be at least {minimum:g}.", field=label)
    if n > maximum:
        raise ApiError(f"{label} is too large.", field=label)
    return n


def valid_email(value, label="Email"):
    email = clean_text(value, label, 120).lower()
    if not EMAIL_RE.match(email):
        raise ApiError("Please enter a valid email address.", field=label)
    return email


def valid_phone(value, label="Phone"):
    phone = clean_text(value, label, 20)
    if not PHONE_RE.match(phone):
        raise ApiError("Please enter a valid phone number (8-15 digits).", field=label)
    return phone


def choice(value, options, label):
    if value not in options:
        raise ApiError(f"{label} must be one of: {', '.join(options)}.", field=label)
    return value


def page_args(default_per_page=10, max_per_page=100):
    try:
        page = max(1, int(request.args.get("page", 1)))
    except ValueError:
        page = 1
    try:
        per_page = int(request.args.get("per_page", default_per_page))
    except ValueError:
        per_page = default_per_page
    per_page = max(1, min(per_page, max_per_page))
    return page, per_page


def paged(items, total, page, per_page):
    pages = max(1, -(-total // per_page))
    return {"items": items, "total": total, "page": page, "pages": pages, "per_page": per_page}


def like(term: str) -> str:
    """Escape LIKE wildcards in user input and wrap for a contains-search.

    Always use together with:  ... LIKE %s ESCAPE '!'   (works on MySQL and SQLite)
    """
    term = term.replace("!", "!!").replace("%", "!%").replace("_", "!_")
    return f"%{term}%"
