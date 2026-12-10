from io import BytesIO

from pypdf import PdfReader
import pytest

from app import create_app


def test_preview_renders_report():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report")

    assert response.status_code == 200
    assert "Reporte financiero mensual" in response.text
    assert "S/ 485,320.75" in response.text
    assert "Canal digital" in response.text


def test_pdf_download_is_valid_pdf():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report.pdf")

    assert response.status_code == 200
    assert response.mimetype == "application/pdf"
    assert response.data.startswith(b"%PDF")
    assert len(PdfReader(BytesIO(response.data)).pages) >= 1


def test_unknown_report_returns_404():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/does-not-exist")

    assert response.status_code == 404


def test_editor_loads_registered_template():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/editor/sample_report")

    assert response.status_code == 200
    assert "Editor de plantilla" in response.text
    assert "Vista previa en tiempo real" in response.text
    assert "{% extends" in response.text
    assert "base.html" in response.text


def test_live_preview_renders_edited_source():
    app = create_app({"TESTING": True})
    source = "<h1>{{ report.title }}</h1><p>{{ report.summary.profit|currency(report.currency) }}</p>"

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={"template": source},
        )

    assert response.status_code == 200
    assert "Reporte financiero mensual" in response.json["html"]
    assert "S/ 172,560.35" in response.json["html"]


def test_live_preview_reports_jinja_syntax_error():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={"template": "{% if report %}sin cierre"},
        )

    assert response.status_code == 422
    assert "error" in response.json


def test_editor_saves_valid_template_atomically(tmp_path):
    template_dir = tmp_path / "templates"
    report_dir = tmp_path / "data"
    template_path = template_dir / "reports" / "editable.html"
    template_path.parent.mkdir(parents=True)
    report_dir.mkdir()
    template_path.write_text("<h1>Original</h1>", encoding="utf-8")
    (report_dir / "editable.json").write_text(
        '{"template":"reports/editable.html","title":"Editable"}',
        encoding="utf-8",
    )
    app = create_app(
        {
            "TESTING": True,
            "REPORT_DATA_DIR": report_dir,
            "REPORT_TEMPLATE_DIR": template_dir,
        }
    )
    updated_source = "<h1>{{ report.title }}</h1>"

    with app.test_client() as client:
        response = client.put(
            "/api/reports/editable/template",
            json={"template": updated_source},
        )

    assert response.status_code == 200
    assert template_path.read_text(encoding="utf-8") == updated_source


def test_admin_can_view_every_protected_section():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report?role=admin")

    assert response.status_code == 200
    assert 'data-section="financial-summary"' in response.text
    assert 'data-section="management-observations"' in response.text


def test_manager_cannot_view_admin_only_observations():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report?role=manager")

    assert response.status_code == 200
    assert 'data-section="financial-summary"' in response.text
    assert 'data-section="management-observations"' not in response.text
    assert "Resultados por unidad" in response.text


def test_analyst_only_views_operational_section():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report?role=analyst")

    assert response.status_code == 200
    assert 'data-section="financial-summary"' not in response.text
    assert 'data-section="management-observations"' not in response.text
    assert "Resultados por unidad" in response.text


def test_unknown_role_is_rejected():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report?role=unknown")

    assert response.status_code == 400


def test_report_catalog_lists_all_available_templates():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/")

    assert response.status_code == 200
    assert "Reporte financiero mensual" in response.text
    assert "Reporte mensual de ventas" in response.text
    assert "Reporte mensual de operaciones" in response.text
    assert "3 plantillas" in response.text


@pytest.mark.parametrize(
    ("report_id", "expected_title", "expected_detail"),
    [
        ("sample_report", "Reporte financiero mensual", "Resultados por unidad"),
        ("sales_report", "Reporte mensual de ventas", "Ventas por canal"),
        ("operations_report", "Reporte mensual de operaciones", "Resultados por proceso"),
    ],
)
def test_business_report_templates_render(report_id, expected_title, expected_detail):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get(f"/reports/{report_id}?role=admin")

    assert response.status_code == 200
    assert expected_title in response.text
    assert expected_detail in response.text
    assert "Andes Operaciones" in response.text
    assert "Documento generado automáticamente" in response.text


@pytest.mark.parametrize("report_id", ["sample_report", "sales_report", "operations_report"])
def test_each_business_report_generates_one_page_pdf(report_id):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get(f"/reports/{report_id}.pdf?role=admin")

    assert response.status_code == 200
    assert response.data.startswith(b"%PDF")
    assert len(PdfReader(BytesIO(response.data)).pages) == 1

