from io import BytesIO
import json
import re

from openpyxl import Workbook
from pypdf import PdfReader
import pytest

from app import create_app


@pytest.fixture
def editable_report(tmp_path):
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
    return app, template_path


def test_preview_renders_report():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/reports/sample_report?role=admin")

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
    assert "Diseñador de reportes" in response.text
    assert "Editor visual" in response.text
    assert "Código Jinja2" in response.text
    assert "Importar archivo de datos" in response.text
    assert 'accept=".xlsx,.xlsm,.csv,.json"' in response.text
    assert "Vista previa en tiempo real" in response.text
    assert "{% extends" in response.text
    assert "base.html" in response.text


def test_visual_preview_accepts_unsaved_common_data():
    app = create_app({"TESTING": True})
    source = "<h1>{{ report.title }}</h1><p>{{ report.company.name }}</p>"

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={
                "template": source,
                "role": "admin",
                "data": {"title": "Borrador visual", "company": {"name": "UNI", "area": "DSL"}},
            },
        )

    assert response.status_code == 200
    assert "Borrador visual" in response.json["html"]
    assert "UNI" in response.json["html"]


def test_visual_data_is_saved_as_json(editable_report):
    app, template_path = editable_report
    report_path = template_path.parents[2] / "data" / "editable.json"
    payload = {
        "role": "admin",
        "data": {
            "title": "Reporte editado visualmente",
            "category": "Operaciones",
            "description": "Actualizado desde el formulario.",
            "currency": "PEN",
            "company": {"name": "UNI", "area": "Ingeniería"},
            "period": {"start": "2026-12-01", "end": "2026-12-31"},
        },
    }

    with app.test_client() as client:
        response = client.put("/api/reports/editable/data", json=payload)

    saved = json.loads(report_path.read_text(encoding="utf-8"))
    assert response.status_code == 200
    assert saved["title"] == "Reporte editado visualmente"
    assert saved["company"] == {"name": "UNI", "area": "Ingeniería"}


def test_excel_import_creates_persistent_tabular_report(tmp_path):
    workbook = Workbook()
    sheet = workbook.active
    sheet.append(["Producto", "Ventas", "Fecha"])
    sheet.append(["Laptop", 3500, "2026-12-01"])
    sheet.append(["Monitor", 1200, "2026-12-02"])
    excel_file = BytesIO()
    workbook.save(excel_file)
    excel_file.seek(0)
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app({"TESTING": True, "REPORT_DATA_DIR": data_dir})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-excel",
            data={
                "file": (excel_file, "ventas.xlsx"),
                "title": "Ventas importadas",
                "role": "admin",
            },
            content_type="multipart/form-data",
        )
        report_id = response.json["report_id"]
        rendered = client.get(f"/reports/{report_id}?role=admin")
        pdf = client.get(f"/reports/{report_id}.pdf?role=admin")

    saved = json.loads((data_dir / f"{report_id}.json").read_text(encoding="utf-8"))
    assert response.status_code == 201
    assert saved["template"] == "reports/tabular_report.html"
    assert saved["title"] == "Ventas importadas"
    assert len(saved["rows"]) == 2
    assert "Laptop" in rendered.text
    assert "3500" in rendered.text
    assert pdf.status_code == 200
    assert pdf.data.startswith(b"%PDF")


def test_excel_import_rejects_non_excel_file():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-excel",
            data={"file": (BytesIO(b"not excel"), "datos.csv"), "role": "admin"},
            content_type="multipart/form-data",
        )

    assert response.status_code == 415
    assert "formato" in response.json["error"]


def test_csv_import_accepts_semicolon_delimiter_and_persists_json(tmp_path):
    csv_file = BytesIO(
        "Producto;Ventas;Región\nLaptop;3500;Lima\nMonitor;1200;Cusco\n".encode()
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app({"TESTING": True, "REPORT_DATA_DIR": data_dir})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-data",
            data={
                "file": (csv_file, "ventas.csv"),
                "title": "Ventas desde CSV",
                "role": "admin",
            },
            content_type="multipart/form-data",
        )
        report_id = response.json["report_id"]
        rendered = client.get(f"/reports/{report_id}?role=admin")

    saved = json.loads((data_dir / f"{report_id}.json").read_text(encoding="utf-8"))
    assert response.status_code == 201
    assert saved["source_format"] == "CSV"
    assert saved["title"] == "Ventas desde CSV"
    assert len(saved["rows"]) == 2
    assert "Cusco" in rendered.text
    assert "CSV" in rendered.text


def test_json_record_list_is_converted_to_tabular_report(tmp_path):
    json_file = BytesIO(
        json.dumps(
            [
                {"producto": "Laptop", "ventas": 3500},
                {"producto": "Monitor", "ventas": 1200, "estado": "Activo"},
            ]
        ).encode()
    )
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app({"TESTING": True, "REPORT_DATA_DIR": data_dir})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-data",
            data={"file": (json_file, "ventas.json"), "role": "admin"},
            content_type="multipart/form-data",
        )

    report_id = response.json["report_id"]
    saved = json.loads((data_dir / f"{report_id}.json").read_text(encoding="utf-8"))
    assert response.status_code == 201
    assert saved["template"] == "reports/tabular_report.html"
    assert saved["source_format"] == "JSON"
    assert [column["label"] for column in saved["columns"]] == [
        "producto",
        "ventas",
        "estado",
    ]
    assert saved["rows"][1]["column_3"] == "Activo"


def test_complete_json_report_preserves_its_jinja_template(tmp_path):
    complete_report = {
        "template": "reports/tabular_report.html",
        "title": "Reporte JSON completo",
        "category": "Operaciones",
        "company": {"name": "UNI", "area": "Sistemas"},
        "period": {"start": "2026-12-01", "end": "2026-12-31", "type": "monthly"},
        "columns": [{"key": "total", "label": "Total"}],
        "rows": [{"total": 42}],
        "source_format": "JSON",
    }
    data_dir = tmp_path / "data"
    data_dir.mkdir()
    app = create_app({"TESTING": True, "REPORT_DATA_DIR": data_dir})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-data",
            data={
                "file": (BytesIO(json.dumps(complete_report).encode()), "completo.json"),
                "role": "admin",
            },
            content_type="multipart/form-data",
        )

    report_id = response.json["report_id"]
    saved = json.loads((data_dir / f"{report_id}.json").read_text(encoding="utf-8"))
    assert response.status_code == 201
    assert saved["template"] == "reports/tabular_report.html"
    assert saved["title"] == "Reporte JSON completo"
    assert saved["rows"] == [{"total": 42}]


@pytest.mark.parametrize(
    ("filename", "content"),
    [("invalido.json", b"{sin cierre"), ("datos.txt", b"dato")],
)
def test_data_import_rejects_invalid_or_unsupported_files(filename, content):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/import-data",
            data={"file": (BytesIO(content), filename), "role": "admin"},
            content_type="multipart/form-data",
        )

    assert response.status_code in {415, 422}
    assert "error" in response.json


@pytest.mark.parametrize(
    ("role", "save_disabled"),
    [("admin", False), ("analyst", True), ("consulta", True)],
)
def test_editor_actions_respect_selected_role(role, save_disabled):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get(f"/editor/sample_report?role={role}")

    assert response.status_code == 200
    assert f'/reports/sample_report?role={role}' in response.text
    save_button = re.search(r'<button id="save-button"[^>]*>', response.text).group()
    assert (" disabled" in save_button) is save_disabled


def test_editor_preview_is_rendered_in_a_sandboxed_frame():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get("/editor/sample_report")

    preview_frame = re.search(
        r'<iframe id="report-preview"[^>]*>', response.text
    ).group()
    assert " sandbox" in preview_frame


def test_live_preview_renders_edited_source():
    app = create_app({"TESTING": True})
    source = "<h1>{{ report.title }}</h1><p>{{ report.summary.profit|currency(report.currency) }}</p>"

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={"template": source, "role": "admin"},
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


def test_editor_saves_valid_template_atomically(editable_report):
    app, template_path = editable_report
    updated_source = "<h1>{{ report.title }}</h1>"

    with app.test_client() as client:
        response = client.put(
            "/api/reports/editable/template",
            json={"template": updated_source, "role": "admin"},
        )

    assert response.status_code == 200
    assert template_path.read_text(encoding="utf-8") == updated_source


@pytest.mark.parametrize("role", ["analyst", "consulta"])
def test_editor_does_not_save_for_unauthorized_roles(editable_report, role):
    app, template_path = editable_report

    with app.test_client() as client:
        response = client.put(
            "/api/reports/editable/template",
            json={"template": "<h1>Modificada</h1>", "role": role},
        )

    assert response.status_code == 403
    assert response.json["error"] == "Solo el administrador puede guardar plantillas."
    assert template_path.read_text(encoding="utf-8") == "<h1>Original</h1>"


def test_editor_does_not_save_template_with_syntax_errors(editable_report):
    app, template_path = editable_report

    with app.test_client() as client:
        response = client.put(
            "/api/reports/editable/template",
            json={"template": "{% if report %}", "role": "admin"},
        )

    assert response.status_code == 422
    assert "error" in response.json
    assert template_path.read_text(encoding="utf-8") == "<h1>Original</h1>"


def test_editor_removes_temporary_file_when_replace_fails(
    editable_report, monkeypatch
):
    app, template_path = editable_report

    def fail_replace(source, destination):
        raise OSError("No se pudo reemplazar la plantilla")

    monkeypatch.setattr("app.routes.os.replace", fail_replace)

    with app.test_client() as client, pytest.raises(OSError):
        client.put(
            "/api/reports/editable/template",
            json={"template": "<h1>Modificada</h1>", "role": "admin"},
        )

    assert template_path.read_text(encoding="utf-8") == "<h1>Original</h1>"
    assert list(template_path.parent.glob(".editable.html.*")) == []


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        (None, 400),
        ([], 400),
        ({"template": ""}, 400),
        ({"template": "<h1>x</h1>", "role": "unknown"}, 400),
    ],
)
def test_editor_api_validation_errors_are_json(payload, status):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post("/api/reports/sample_report/preview", json=payload)

    assert response.status_code == status
    assert response.is_json
    assert "error" in response.json


def test_editor_rejects_templates_over_the_size_limit():
    app = create_app({"TESTING": True, "MAX_TEMPLATE_SIZE": 10})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={"template": "x" * 11},
        )

    assert response.status_code == 413
    assert response.is_json
    assert "error" in response.json


def test_editor_api_returns_json_for_unknown_report():
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/does-not-exist/preview",
            json={"template": "<h1>x</h1>"},
        )

    assert response.status_code == 404
    assert response.is_json
    assert "error" in response.json


@pytest.mark.parametrize(
    ("role", "visible"),
    [
        ("admin", {"executive", "indicators", "results", "observations", "conclusions"}),
        ("analyst", {"executive", "indicators", "results", "observations"}),
        ("consulta", {"executive"}),
        (None, {"executive"}),
    ],
)
def test_sections_visible_by_role(role, visible):
    app = create_app({"TESTING": True})
    query = f"?role={role}" if role else ""

    with app.test_client() as client:
        response = client.get(f"/reports/sample_report{query}")

    assert response.status_code == 200
    assert set(re.findall(r'data-section="([^"]+)"', response.text)) == visible
    assert ("S/ 485,320.75" in response.text) == ("indicators" in visible)


@pytest.mark.parametrize("role", ["analyst", "consulta"])
def test_editor_preview_cannot_read_restricted_data(role):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.post(
            "/api/reports/sample_report/preview",
            json={"template": "[{{ report.conclusions }}]", "role": role},
        )

    assert response.json["html"] == "[]"


@pytest.mark.parametrize("role", ["analyst", "consulta", None])
def test_only_admin_can_save_templates(role):
    app = create_app({"TESTING": True})
    payload = {"template": "<h1>x</h1>"}
    if role:
        payload["role"] = role

    with app.test_client() as client:
        response = client.put("/api/reports/sample_report/template", json=payload)

    assert response.status_code == 403
    assert "error" in response.json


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
    assert "4 plantillas" in response.text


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
def test_each_business_report_generates_a_short_pdf(report_id):
    app = create_app({"TESTING": True})

    with app.test_client() as client:
        response = client.get(f"/reports/{report_id}.pdf?role=admin")

    assert response.status_code == 200
    assert response.data.startswith(b"%PDF")
    assert 1 <= len(PdfReader(BytesIO(response.data)).pages) <= 2

