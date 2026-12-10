from io import BytesIO

from pypdf import PdfReader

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

