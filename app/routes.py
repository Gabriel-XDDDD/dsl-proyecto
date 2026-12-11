import csv
import json
import os
import re
import tempfile
import unicodedata
from datetime import date, datetime
from io import StringIO
from pathlib import Path
from uuid import uuid4

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    jsonify,
    render_template,
    request,
)
from werkzeug.exceptions import HTTPException
from openpyxl import load_workbook

from .permissions import DEFAULT_ROLE, ROLE_LABELS, UserContext
from .services.pdf_service import PdfGenerationError, html_to_pdf
from .services.report_renderer import (
    DEFAULT_TEMPLATE,
    ReportDataError,
    ReportRenderError,
)


reports_bp = Blueprint("reports", __name__)

REPORT_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,79}$")
EDITABLE_FIELDS = {"title", "category", "description", "currency", "company", "period"}
IMPORT_FORMATS = {
    ".xlsx": "Excel",
    ".xlsm": "Excel",
    ".csv": "CSV",
    ".json": "JSON",
}


@reports_bp.errorhandler(HTTPException)
def handle_http_error(error):
    if request.path.startswith("/api/"):
        return jsonify(error=error.description), error.code
    return error


def selected_role(payload=None):
    """Role requested for the demo; a real login must replace this source."""
    role = (payload or {}).get("role") or request.args.get("role", DEFAULT_ROLE)
    if not isinstance(role, str) or role not in ROLE_LABELS:
        abort(400, description="El rol indicado no es válido.")
    return role


def renderer():
    return current_app.extensions["report_renderer"]


def load_report(report_id):
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    if not REPORT_ID_PATTERN.fullmatch(report_id):
        abort(404)
    report_path = (data_dir / f"{report_id}.json").resolve()

    if report_path.parent != data_dir or not report_path.is_file():
        abort(404)

    try:
        with report_path.open(encoding="utf-8") as report_file:
            report = json.load(report_file)
    except (UnicodeDecodeError, json.JSONDecodeError):
        abort(422, description="El archivo de datos no es un JSON válido.")
    if not isinstance(report, dict):
        abort(422, description="Los datos del reporte deben ser un objeto JSON.")
    return report


def report_data_path(report_id):
    if not REPORT_ID_PATTERN.fullmatch(report_id):
        abort(404)
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    return data_dir / f"{report_id}.json"


def atomic_write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=path.parent,
        prefix=f".{path.name}.",
        delete=False,
    ) as temporary_file:
        json.dump(data, temporary_file, ensure_ascii=False, indent=2)
        temporary_file.write("\n")
        temporary_path = temporary_file.name
    try:
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def clean_text(value, field, *, maximum=180, allow_empty=False):
    if not isinstance(value, str):
        abort(400, description=f"{field} debe ser texto.")
    value = value.strip()
    if not value and not allow_empty:
        abort(400, description=f"{field} no puede estar vacío.")
    if len(value) > maximum:
        abort(400, description=f"{field} supera el tamaño permitido.")
    return value


def merge_visual_data(report, changes):
    if not isinstance(changes, dict):
        abort(400, description="Los datos visuales deben ser un objeto JSON.")
    unknown = set(changes) - EDITABLE_FIELDS
    if unknown:
        abort(400, description="Se enviaron campos visuales no permitidos.")

    updated = dict(report)
    if "title" in changes:
        updated["title"] = clean_text(changes["title"], "Título")
    if "category" in changes:
        updated["category"] = clean_text(changes["category"], "Categoría")
    if "description" in changes:
        updated["description"] = clean_text(
            changes["description"], "Descripción", maximum=500, allow_empty=True
        )
    if "currency" in changes:
        currency = clean_text(changes["currency"], "Moneda", maximum=3).upper()
        if currency not in {"PEN", "USD"}:
            abort(400, description="La moneda debe ser PEN o USD.")
        updated["currency"] = currency
    if "company" in changes:
        company = changes["company"]
        if not isinstance(company, dict):
            abort(400, description="Empresa debe ser un objeto.")
        updated["company"] = {
            "name": clean_text(company.get("name", ""), "Empresa"),
            "area": clean_text(company.get("area", ""), "Área"),
        }
    if "period" in changes:
        period = changes["period"]
        if not isinstance(period, dict):
            abort(400, description="Periodo debe ser un objeto.")
        start = clean_text(period.get("start", ""), "Fecha inicial", maximum=10)
        end = clean_text(period.get("end", ""), "Fecha final", maximum=10)
        try:
            start_date = date.fromisoformat(start)
            end_date = date.fromisoformat(end)
        except ValueError:
            abort(400, description="El periodo debe usar fechas válidas.")
        if end_date < start_date:
            abort(400, description="La fecha final no puede ser anterior a la inicial.")
        updated["period"] = {**report.get("period", {}), "start": start, "end": end}
    return updated


def imported_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def slugify(value):
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return slug[:48] or "reporte"


def upload_filename(upload):
    """Return only the user-visible basename, including Windows uploads."""
    return upload.filename.replace("\\", "/").rsplit("/", 1)[-1]


def validate_upload(upload, allowed_extensions=None):
    if upload is None or not upload.filename:
        abort(400, description="Selecciona un archivo de datos.")
    filename = upload_filename(upload)
    extension = Path(filename).suffix.lower()
    allowed = allowed_extensions or set(IMPORT_FORMATS)
    if extension not in allowed:
        formats = ", ".join(sorted(allowed))
        abort(415, description=f"El archivo debe tener formato {formats}.")
    if request.content_length and request.content_length > current_app.config["MAX_UPLOAD_SIZE"]:
        abort(413, description="El archivo supera el límite de 5 MB.")
    return filename, extension


def tabular_data_from_rows(raw_rows):
    rows = [list(row) for row in raw_rows]
    if not rows:
        abort(422, description="El archivo no contiene datos.")

    header_values = rows[0]
    while header_values and header_values[-1] in (None, ""):
        header_values.pop()
    if not header_values or not any(value not in (None, "") for value in header_values):
        abort(422, description="La primera fila debe contener encabezados.")

    max_columns = current_app.config["MAX_IMPORT_COLUMNS"]
    if len(header_values) > max_columns:
        abort(422, description=f"El archivo supera el límite de {max_columns} columnas.")

    columns = [
        {
            "key": f"column_{index}",
            "label": str(value).strip() if value not in (None, "") else f"Columna {index}",
        }
        for index, value in enumerate(header_values, start=1)
    ]
    imported_rows = []
    for raw_row in rows[1:]:
        values = list(raw_row[: len(columns)])
        if not any(value not in (None, "") for value in values):
            continue
        imported_rows.append(
            {
                column["key"]: imported_value(value)
                for column, value in zip(columns, values)
            }
        )

    max_rows = current_app.config["MAX_IMPORT_ROWS"]
    if len(imported_rows) > max_rows:
        abort(422, description=f"El archivo supera el límite de {max_rows} registros.")
    return columns, imported_rows


def tabular_data_from_records(records):
    if not isinstance(records, list) or not records:
        abort(422, description="El JSON debe contener una lista no vacía de registros.")
    if not all(isinstance(record, dict) for record in records):
        abort(422, description="Cada registro del JSON debe ser un objeto.")

    max_rows = current_app.config["MAX_IMPORT_ROWS"]
    if len(records) > max_rows:
        abort(422, description=f"El archivo supera el límite de {max_rows} registros.")

    field_names = []
    for record in records:
        for name in record:
            if name not in field_names:
                field_names.append(name)
    max_columns = current_app.config["MAX_IMPORT_COLUMNS"]
    if not field_names:
        abort(422, description="Los registros JSON no contienen campos.")
    if len(field_names) > max_columns:
        abort(422, description=f"El archivo supera el límite de {max_columns} columnas.")

    columns = [
        {"key": f"column_{index}", "label": str(name)}
        for index, name in enumerate(field_names, start=1)
    ]
    imported_rows = [
        {
            column["key"]: imported_value(record.get(name))
            for column, name in zip(columns, field_names)
        }
        for record in records
    ]
    return columns, imported_rows


def read_excel_table(upload):
    try:
        workbook = load_workbook(upload.stream, read_only=True, data_only=True)
        sheet = workbook.active
        raw_rows = list(
            sheet.iter_rows(
                max_row=current_app.config["MAX_IMPORT_ROWS"] + 2,
                max_col=current_app.config["MAX_IMPORT_COLUMNS"] + 1,
                values_only=True,
            )
        )
    except Exception:
        abort(422, description="No se pudo leer el archivo Excel.")
    finally:
        try:
            workbook.close()
        except UnboundLocalError:
            pass
    return tabular_data_from_rows(raw_rows)


def read_csv_table(upload):
    try:
        content = upload.stream.read().decode("utf-8-sig")
    except UnicodeDecodeError:
        abort(422, description="El CSV debe utilizar codificación UTF-8.")
    if not content.strip():
        abort(422, description="El archivo CSV está vacío.")
    try:
        dialect = csv.Sniffer().sniff(content[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    try:
        raw_rows = list(csv.reader(StringIO(content), dialect))
    except csv.Error:
        abort(422, description="No se pudo leer el archivo CSV.")
    return tabular_data_from_rows(raw_rows)


def read_json_import(upload):
    try:
        payload = json.loads(upload.stream.read().decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        abort(422, description="El archivo no contiene un JSON válido.")

    if isinstance(payload, list):
        return "table", tabular_data_from_records(payload)
    if not isinstance(payload, dict):
        abort(422, description="El JSON debe ser un objeto o una lista de objetos.")
    if "template" in payload:
        return "report", payload
    if "rows" in payload:
        return "table", tabular_data_from_records(payload["rows"])
    return "table", tabular_data_from_records([payload])


def build_tabular_report(filename, format_name, title, columns, rows):
    today = date.today().isoformat()
    return {
        "template": "reports/tabular_report.html",
        "title": title,
        "category": f"{format_name} importado",
        "description": f"Datos importados desde {filename}.",
        "currency": "PEN",
        "company": {"name": "Andes Operaciones", "area": "Análisis de datos"},
        "period": {"start": today, "end": today, "type": "imported"},
        "executive_summary": f"El archivo contiene {len(rows)} registros y {len(columns)} columnas.",
        "source_format": format_name,
        "columns": columns,
        "rows": rows,
        "signature": {"name": "Análisis de datos", "position": "Responsable del reporte"},
    }


def normalize_complete_report(report, filename):
    normalized = dict(report)
    source_name = Path(filename).stem
    normalized.setdefault("title", source_name[:180] or "Reporte importado")
    normalized.setdefault("category", "JSON importado")
    normalized.setdefault("description", f"Reporte importado desde {filename}.")
    normalized.setdefault("currency", "PEN")
    normalized.setdefault("company", {"name": "Empresa", "area": "Análisis de datos"})
    today = date.today().isoformat()
    normalized.setdefault("period", {"start": today, "end": today, "type": "imported"})
    normalized.setdefault(
        "signature",
        {"name": "Análisis de datos", "position": "Responsable del reporte"},
    )
    clean_text(normalized["title"], "Título")
    if not isinstance(normalized.get("company"), dict) or not isinstance(
        normalized.get("period"), dict
    ):
        abort(422, description="El JSON del reporte contiene una estructura inválida.")
    return normalized


def render_report(report_id):
    report = load_report(report_id)
    try:
        return renderer().render(
            report, UserContext(selected_role()), report_id=report_id
        )
    except (ReportDataError, ReportRenderError) as error:
        current_app.logger.warning("No se pudo renderizar %s: %s", report_id, error)
        abort(422, description="No se pudo renderizar el reporte.")


def editable_template_path(report):
    templates_dir = Path(current_app.config["REPORT_TEMPLATE_DIR"]).resolve()
    template_name = report.get("template", DEFAULT_TEMPLATE)
    template_path = (templates_dir / template_name).resolve()

    if (
        templates_dir not in template_path.parents
        or template_path.suffix != ".html"
        or not template_path.is_file()
    ):
        abort(404)
    return template_path


def json_payload():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict):
        abort(400, description="El cuerpo debe ser un objeto JSON.")
    return payload


def template_source_from_request(payload):
    source = payload.get("template")
    if not isinstance(source, str) or not source.strip():
        abort(400, description="La plantilla no puede estar vacía.")
    if len(source.encode("utf-8")) > current_app.config["MAX_TEMPLATE_SIZE"]:
        abort(413, description="La plantilla supera el tamaño permitido.")
    return source


def render_template_source(source, report, report_id, current_role):
    return renderer().render_source(
        source, report, UserContext(current_role), report_id=report_id
    )


@reports_bp.get("/")
def index():
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    reports = []
    for report_path in sorted(data_dir.glob("*.json")):
        try:
            with report_path.open(encoding="utf-8") as report_file:
                report = json.load(report_file)
        except (UnicodeDecodeError, json.JSONDecodeError):
            current_app.logger.warning("JSON inválido: %s", report_path.name)
            continue
        if not isinstance(report, dict):
            continue
        reports.append(
            {
                "id": report_path.stem,
                "title": report.get("title", report_path.stem),
                "category": report.get("category", "Reporte empresarial"),
                "description": report.get(
                    "description", "Reporte generado con Jinja2."
                ),
            }
        )
    return render_template("reports_index.html", reports=reports)


@reports_bp.get("/reports/<report_id>")
def preview_report(report_id):
    return render_report(report_id)


@reports_bp.get("/reports/<report_id>.pdf")
def download_report(report_id):
    html = render_report(report_id)
    try:
        pdf = html_to_pdf(html, current_app.static_folder)
    except PdfGenerationError as error:
        current_app.logger.error("%s", error)
        abort(503, description="No se pudo generar el PDF en este servidor.")
    return Response(
        pdf,
        mimetype="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{report_id}.pdf"'
        },
    )


@reports_bp.get("/editor/<report_id>")
def edit_report_template(report_id):
    report = load_report(report_id)
    current_role = selected_role()
    template_path = editable_template_path(report)
    return render_template(
        "editor.html",
        report=report,
        report_id=report_id,
        current_role=current_role,
        roles=ROLE_LABELS,
        template_source=template_path.read_text(encoding="utf-8"),
    )


@reports_bp.post("/api/reports/<report_id>/preview")
def preview_template_source(report_id):
    report = load_report(report_id)
    payload = json_payload()
    source = template_source_from_request(payload)
    current_role = selected_role(payload)
    if "data" in payload:
        report = merge_visual_data(report, payload["data"])
    try:
        html = render_template_source(source, report, report_id, current_role)
    except ReportRenderError as error:
        return jsonify(error=str(error)), 422
    return jsonify(html=html)


@reports_bp.put("/api/reports/<report_id>/template")
def save_report_template(report_id):
    report = load_report(report_id)
    template_path = editable_template_path(report)
    payload = json_payload()
    source = template_source_from_request(payload)
    current_role = selected_role(payload)
    if current_role != "admin":
        return jsonify(error="Solo el administrador puede guardar plantillas."), 403

    try:
        render_template_source(source, report, report_id, current_role)
    except ReportRenderError as error:
        return jsonify(error=str(error)), 422

    with tempfile.NamedTemporaryFile(
        mode="w",
        encoding="utf-8",
        dir=template_path.parent,
        prefix=f".{template_path.name}.",
        delete=False,
    ) as temporary_file:
        temporary_file.write(source)
        temporary_path = temporary_file.name

    try:
        os.replace(temporary_path, template_path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)
    return jsonify(message="Plantilla guardada correctamente.")


@reports_bp.put("/api/reports/<report_id>/data")
def save_report_data(report_id):
    report = load_report(report_id)
    payload = json_payload()
    current_role = selected_role(payload)
    if current_role != "admin":
        return jsonify(error="Solo el administrador puede guardar datos."), 403
    updated = merge_visual_data(report, payload.get("data"))
    atomic_write_json(report_data_path(report_id), updated)
    return jsonify(message="Datos del reporte guardados correctamente.")


def import_report(allowed_extensions=None):
    current_role = selected_role(request.form)
    if current_role != "admin":
        return jsonify(error="Solo el administrador puede importar datos."), 403

    upload = request.files.get("file")
    filename, extension = validate_upload(upload, allowed_extensions)
    format_name = IMPORT_FORMATS[extension]
    source_name = Path(filename).stem
    requested_title = clean_text(
        request.form.get("title") or source_name[:180] or "Reporte importado", "Título"
    )

    if format_name == "Excel":
        columns, rows = read_excel_table(upload)
        report = build_tabular_report(
            filename, format_name, requested_title, columns, rows
        )
    elif format_name == "CSV":
        columns, rows = read_csv_table(upload)
        report = build_tabular_report(
            filename, format_name, requested_title, columns, rows
        )
    else:
        import_type, imported = read_json_import(upload)
        if import_type == "report":
            report = normalize_complete_report(imported, filename)
        else:
            columns, rows = imported
            report = build_tabular_report(
                filename, format_name, requested_title, columns, rows
            )

    report_id = f"{format_name.lower()}-{slugify(source_name)}-{uuid4().hex[:8]}"
    try:
        renderer().render(report, UserContext(current_role), report_id=report_id)
    except (ReportDataError, ReportRenderError) as error:
        return jsonify(error=f"El archivo no puede generar un reporte: {error}"), 422
    atomic_write_json(report_data_path(report_id), report)
    return jsonify(
        message=f"{format_name} importado y guardado correctamente.",
        report_id=report_id,
        editor_url=f"/editor/{report_id}?role=admin",
    ), 201


@reports_bp.post("/api/reports/import-data")
def import_data_report():
    return import_report()


@reports_bp.post("/api/reports/import-excel")
def import_excel_report():
    """Compatibility route retained for clients created before multi-format imports."""
    return import_report({".xlsx", ".xlsm"})

