from datetime import datetime

import pytest

from app import create_app
from app.permissions import UserContext, filter_report_for_role
from app.services.report_renderer import ReportDataError, ReportRenderError

REPORT = {
    "title": "Prueba",
    "currency": "PEN",
    "company": {"name": "Empresa X", "area": "Finanzas"},
    "period": {"start": "2026-11-01", "end": "2026-11-30"},
    "summary": {"revenue": 1000},
    "units": [{"name": "Unidad A", "revenue": 10, "status": "aprobado"}],
    "observations": "Texto reservado de seguimiento",
    "conclusions": "Texto reservado de gerencia",
    "secreto": "no declarado",
}
ADMIN = UserContext("admin")


@pytest.fixture
def renderer():
    app = create_app({"TESTING": True})
    with app.test_request_context():
        yield app.extensions["report_renderer"]


def test_report_inherits_base_and_includes_partials(renderer):
    html = renderer.render(REPORT, ADMIN, generated_at=datetime(2026, 12, 9))

    assert html.startswith("<!doctype html>")  # base.html
    assert 'class="report-header"' in html  # partials/header.html
    assert 'class="signature"' in html  # partials/footer.html
    assert "Resultados por unidad" in html  # bloque del reporte
    assert "09/12/2026" in html


def test_child_template_can_override_a_block_and_keep_the_rest(renderer):
    source = (
        '{% extends "base.html" %}'
        "{% block results %}<p>bloque propio</p>{% endblock %}"
    )

    html = renderer.render_source(source, REPORT, ADMIN)

    assert "<p>bloque propio</p>" in html
    assert 'class="report-header"' in html


def test_macros_are_reusable_with_different_data(renderer):
    source = (
        '{% from "macros/report_components.html" import summary_card %}'
        '{{ summary_card("A", "1", 5) }}{{ summary_card("B", "2", -3) }}'
        '{{ summary_card("C", "3", "dato malo") }}'
    )

    html = renderer.render_source(source, REPORT, ADMIN)

    assert html.count('class="summary-card"') == 3
    assert "summary-card__delta positive" in html
    assert "summary-card__delta negative" in html
    assert html.count("frente al periodo anterior") == 2


@pytest.mark.parametrize("template", ["monthly", "sales", "operations"])
def test_templates_tolerate_missing_and_wrong_data(renderer, template):
    report = {
        "title": "Incompleto",
        "units": [None, "texto", {"revenue": "abc"}],
        "channels": None,
        "processes": 5,
    }

    html = renderer.render(
        report, ADMIN, template_name=f"reports/{template}_report.html"
    )

    assert "Incompleto" in html
    assert "—" in html


def test_data_is_autoescaped(renderer):
    html = renderer.render({**REPORT, "title": "<script>alert(1)</script>"}, ADMIN)

    assert "<script>alert(1)</script>" not in html


@pytest.mark.parametrize("data", [None, [], "texto"])
def test_non_object_data_is_rejected(renderer, data):
    with pytest.raises(ReportDataError):
        renderer.render(data, ADMIN)


@pytest.mark.parametrize("name", ["base.html", "../README.md", 7])
def test_template_outside_reports_is_rejected(renderer, name):
    with pytest.raises((ReportDataError, ReportRenderError)):
        renderer.render(REPORT, ADMIN, template_name=name)


@pytest.mark.parametrize(
    "source",
    [
        "{{ cycler.__init__.__globals__.os.name }}",
        "{{ url_for.__globals__ }}",
        "{{ ''.__class__.__mro__ }}",
    ],
)
def test_sandbox_blocks_access_to_python_internals(renderer, source):
    try:
        output = renderer.render_source(source, REPORT, ADMIN)
    except ReportRenderError:
        return
    assert output == ""


def test_sandbox_prevents_mutating_data(renderer):
    with pytest.raises(ReportRenderError):
        renderer.render_source("{{ report.units.append(1) }}", REPORT, ADMIN)


def test_role_filter_removes_data_before_rendering():
    consulta = filter_report_for_role(REPORT, "consulta")
    analyst = filter_report_for_role(REPORT, "analyst")

    assert not {"summary", "units", "observations", "conclusions", "secreto"} & set(consulta)
    assert {"summary", "units", "observations"} <= set(analyst)
    assert not {"conclusions", "secreto"} & set(analyst)
    assert filter_report_for_role(REPORT, "admin") == REPORT


def test_unknown_role_cannot_build_a_user_context():
    with pytest.raises(ValueError):
        UserContext("root")
