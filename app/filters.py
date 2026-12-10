from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from markupsafe import Markup, escape


def currency(value, code="PEN"):
    """Format a numeric value as PEN or USD."""
    symbols = {"PEN": "S/", "USD": "$"}
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    symbol = symbols.get(str(code).upper(), str(code).upper())
    return f"{symbol} {amount:,.2f}"


def percent_delta(value, show_sign=True):
    """Format a variation and keep its sign for business reports."""
    try:
        delta = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return "—"
    sign = "+" if show_sign and delta > 0 else ""
    return f"{sign}{delta:.1f}%"


def number_abbrev(value):
    """Abbreviate large numbers using K, M and B."""
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return "—"

    for divisor, suffix in (
        (Decimal("1000000000"), "B"),
        (Decimal("1000000"), "M"),
        (Decimal("1000"), "K"),
    ):
        if abs(number) >= divisor:
            compact = number / divisor
            rendered = f"{compact:.1f}".rstrip("0").rstrip(".")
            return f"{rendered}{suffix}"
    return f"{number:,.0f}"


def date_period(start, end=None):
    """Render one date or a start/end period in Spanish-friendly format."""
    def parse(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return datetime.fromisoformat(str(value)).date()

    try:
        start_date = parse(start)
        if end is None:
            return start_date.strftime("%d/%m/%Y")
        end_date = parse(end)
    except (TypeError, ValueError):
        return "—"
    return f"{start_date:%d/%m/%Y} – {end_date:%d/%m/%Y}"


def status_badge(value):
    """Return a safe HTML badge for known report states."""
    normalized = str(value).strip().lower()
    labels = {
        "ok": ("success", "En objetivo"),
        "warning": ("warning", "Atención"),
        "critical": ("danger", "Crítico"),
    }
    css_class, label = labels.get(normalized, ("neutral", str(value)))
    return Markup(
        '<span class="status status--{}">{}</span>'
    ).format(escape(css_class), escape(label))


def register_filters(app):
    app.jinja_env.filters.update(
        currency=currency,
        percent_delta=percent_delta,
        number_abbrev=number_abbrev,
        date_period=date_period,
        status_badge=status_badge,
    )

