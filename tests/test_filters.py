from markupsafe import Markup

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

