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

