from datetime import date

from markupsafe import Markup
import pytest

from app import create_app
from app.filters import currency, date_period, number_abbrev, percent_delta, status_badge


def test_currency_formats_pen_and_usd():
    assert currency(1234.5, "PEN") == "S/ 1,234.50"
    assert currency(1234.5, "USD") == "$ 1,234.50"
    assert currency("invalid", "PEN") == "—"


def test_percent_delta_supports_variations_and_plain_percentages():
    assert percent_delta(8.25) == "+8.2%"
    assert percent_delta(-2.14) == "-2.1%"
    assert percent_delta(96.4, show_sign=False) == "96.4%"


def test_number_abbrev_uses_business_suffixes():
    assert number_abbrev(950) == "950"
    assert number_abbrev(18420) == "18.4K"
    assert number_abbrev(2500000) == "2.5M"


def test_date_period_formats_iso_dates():
    assert date_period("2026-11-01") == "01/11/2026"
    assert date_period("2026-11-01", "2026-11-30") == "01/11/2026 – 30/11/2026"


def test_status_badge_returns_safe_known_badge_and_escapes_unknown_label():
    assert isinstance(status_badge("ok"), Markup)
    assert "En objetivo" in status_badge("ok")
    assert "&lt;script&gt;" in status_badge("<script>")



@pytest.mark.parametrize("bad", [None, "", "abc", "nan", "inf", True, "1e999", [], {}])
def test_numeric_filters_use_placeholder_for_invalid_values(bad):
    assert currency(bad) == "—"
    assert percent_delta(bad) == "—"
    assert number_abbrev(bad) == "—"


def test_currency_handles_negative_amounts_and_unsupported_codes():
    assert currency(-5, "USD") == "-$ 5.00"
    assert currency("-0.001") == "S/ 0.00"
    assert currency(10, "EUR") == "—"


def test_percent_delta_calculates_variation_from_previous_value():
    assert percent_delta(110, previous=100) == "+10.0%"
    assert percent_delta(75, previous=100) == "-25.0%"
    assert percent_delta(-50, previous=-100) == "+50.0%"
    assert percent_delta(10, previous=0) == "—"
    assert percent_delta(-0.01) == "0.0%"


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (999.4, "999"),
        (999.6, "1K"),
        (1000, "1K"),
        (999_999, "1M"),
        (999_999_999, "1B"),
        (3_400_000_000, "3.4B"),
        (-2500, "-2.5K"),
    ],
)
def test_number_abbrev_boundaries(value, expected):
    assert number_abbrev(value) == expected


def test_date_period_granularities():
    assert date_period("2026-11-04", granularity="daily") == "04/11/2026"
    assert date_period("2026-11-04", granularity="weekly") == "Semana 45 · 02/11/2026 – 08/11/2026"
    assert date_period("2026-11-01", "2026-11-30", "monthly") == "Noviembre 2026"
    assert date_period("2026-11-01", "2026-12-31", "monthly") == "Noviembre 2026 – Diciembre 2026"
    assert date_period(date(2026, 11, 1)) == "01/11/2026"


@pytest.mark.parametrize(
    "args", [(None,), ("ayer",), ("2026-11-30", "2026-11-01"), ("2026-11-01", None, "anual")]
)
def test_date_period_rejects_invalid_input(args):
    assert date_period(*args) == "—"


@pytest.mark.parametrize(
    ("state", "label"),
    [
        ("aprobado", "Aprobado"),
        ("Pendiente", "Pendiente"),
        (" rechazado ", "Rechazado"),
        ("riesgo", "En riesgo"),
        (None, "Sin estado"),
        ("", "Sin estado"),
    ],
)
def test_status_badge_business_states(state, label):
    assert f">{label}</span>" in status_badge(state)


def test_filters_are_registered_in_the_report_environment():
    environment = create_app({"TESTING": True}).extensions["report_renderer"].environment
    names = {"currency", "percent_delta", "number_abbrev", "date_period", "status_badge"}

    assert names <= set(environment.filters)
