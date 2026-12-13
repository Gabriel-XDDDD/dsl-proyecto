"""Filtros personalizados de Jinja2 para reportes empresariales.

Todos devuelven ``PLACEHOLDER`` ante valores nulos o inválidos, de modo que un
dato defectuoso nunca interrumpe la generación de un reporte.
"""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from markupsafe import Markup

PLACEHOLDER = "—"

# Evita desbordar la precisión de Decimal con entradas absurdas (p. ej. 1e999).
MAX_MAGNITUDE = Decimal("1e18")

CURRENCY_SYMBOLS = {"PEN": "S/", "USD": "$"}

MONTHS = (
    "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio",
    "Agosto", "Setiembre", "Octubre", "Noviembre", "Diciembre",
)

STATUS_LABELS = {
    "ok": ("success", "En objetivo"),
    "warning": ("warning", "Atención"),
    "critical": ("danger", "Crítico"),
    "aprobado": ("success", "Aprobado"),
    "approved": ("success", "Aprobado"),
    "pendiente": ("pending", "Pendiente"),
    "pending": ("pending", "Pendiente"),
    "rechazado": ("danger", "Rechazado"),
    "rejected": ("danger", "Rechazado"),
    "riesgo": ("warning", "En riesgo"),
    "risk": ("warning", "En riesgo"),
}


def _to_decimal(value):
    """Convert to a finite ``Decimal``; return ``None`` when it is not possible."""
    if value is None or isinstance(value, bool):
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, TypeError, ValueError):
        return None
    if not number.is_finite() or abs(number) > MAX_MAGNITUDE:
        return None
    return number


def currency(value, code="PEN"):
    """Format an amount in PEN or USD: ``1234.5|currency("USD")``."""
    amount = _to_decimal(value)
    symbol = CURRENCY_SYMBOLS.get(str(code).upper())
    if amount is None or symbol is None:
        return PLACEHOLDER
    rendered = f"{abs(amount):,.2f}"
    sign = "-" if amount < 0 and rendered != "0.00" else ""
    return f"{sign}{symbol} {rendered}"


def percent_delta(value, show_sign=True, previous=None):
    """Format a percentage variation, keeping its sign.

    ``value`` is already a percentage. When ``previous`` is given, ``value`` is
    the current amount and the variation against ``previous`` is calculated.
    """
    delta = _to_decimal(value)
    if previous is not None:
        base = _to_decimal(previous)
        if delta is None or base is None or base == 0:
            return PLACEHOLDER
        delta = (delta - base) / abs(base) * 100
    if delta is None:
        return PLACEHOLDER
    rendered = f"{delta:.1f}"
    if rendered == "-0.0":
        rendered = "0.0"
    sign = "+" if show_sign and float(rendered) > 0 else ""
    return f"{sign}{rendered}%"


def number_abbrev(value):
    """Abbreviate large numbers using K, M and B."""
    number = _to_decimal(value)
    if number is None:
        return PLACEHOLDER

    suffixes = ("", "K", "M", "B")
    scaled = abs(number)
    index = 0
    # Se compara el valor ya redondeado para que 999 999 sea "1M" y no "1000K".
    while index < len(suffixes) - 1 and round(scaled, 1 if index else 0) >= 1000:
        scaled /= 1000
        index += 1

    if index:
        rendered = f"{scaled:.1f}".removesuffix(".0")
    else:
        rendered = f"{scaled:.0f}"
    sign = "-" if number < 0 and rendered != "0" else ""
    return f"{sign}{rendered}{suffixes[index]}"


def _parse_date(value):
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    return datetime.fromisoformat(str(value)).date()


def date_period(start, end=None, granularity=None):
    """Format a date or period.

    ``granularity`` may be ``None``/``"daily"`` (dates), ``"weekly"`` (ISO week)
    or ``"monthly"`` (month names).
    """
    try:
        first = _parse_date(start)
        last = None if end is None or str(end) == "" else _parse_date(end)
    except (TypeError, ValueError):
        return PLACEHOLDER
    if last is not None and last < first:
        return PLACEHOLDER

    if granularity in (None, "daily"):
        if last is None or (granularity == "daily" and last == first):
            return f"{first:%d/%m/%Y}"
        return f"{first:%d/%m/%Y} – {last:%d/%m/%Y}"

    if granularity == "weekly":
        if last is None:
            first -= timedelta(days=first.weekday())
            last = first + timedelta(days=6)
        return (
            f"Semana {first.isocalendar().week} · "
            f"{first:%d/%m/%Y} – {last:%d/%m/%Y}"
        )

    if granularity == "monthly":
        opening = f"{MONTHS[first.month - 1]} {first.year}"
        if last is None or (last.year, last.month) == (first.year, first.month):
            return opening
        return f"{opening} – {MONTHS[last.month - 1]} {last.year}"

    return PLACEHOLDER


def status_badge(value):
    """Return a safe HTML badge for a report state."""
    text = "" if value is None else str(value).strip()
    css_class, label = STATUS_LABELS.get(
        text.lower(), ("neutral", text or "Sin estado")
    )
    # Markup.format escapa los argumentos.
    return Markup('<span class="status status--{}">{}</span>').format(css_class, label)


def register_filters(environment):
    """Register the custom filters in a Jinja2 environment."""
    environment.filters.update(
        currency=currency,
        percent_delta=percent_delta,
        number_abbrev=number_abbrev,
        date_period=date_period,
        status_badge=status_badge,
    )
