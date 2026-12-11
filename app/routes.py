import json
import os
import re
import tempfile
import unicodedata
from datetime import date, datetime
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


def excel_value(value):
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    return str(value)


def slugify(value):
    normalized = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode()
    slug = re.sub(r"[^a-z0-9]+", "-", normalized.lower()).strip("-")
    return slug[:48] or "reporte"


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


@reports_bp.post("/api/reports/import-excel")
def import_excel_report():
    current_role = selected_role(request.form)
    if current_role != "admin":
        return jsonify(error="Solo el administrador puede importar datos."), 403

    upload = request.files.get("file")
    if upload is None or not upload.filename:
        return jsonify(error="Selecciona un archivo Excel."), 400
    if Path(upload.filename).suffix.lower() not in {".xlsx", ".xlsm"}:
        return jsonify(error="El archivo debe tener formato .xlsx o .xlsm."), 415
    if request.content_length and request.content_length > current_app.config["MAX_UPLOAD_SIZE"]:
        return jsonify(error="El archivo supera el límite de 5 MB."), 413

    try:
        workbook = load_workbook(upload.stream, read_only=True, data_only=True)
        sheet = workbook.active
        raw_rows = list(
            sheet.iter_rows(
                max_row=current_app.config["MAX_EXCEL_ROWS"] + 1,
                max_col=current_app.config["MAX_EXCEL_COLUMNS"],
                values_only=True,
            )
        )
    except Exception:
        return jsonify(error="No se pudo leer el archivo Excel."), 422
    finally:
        try:
            workbook.close()
        except UnboundLocalError:
            pass

    if not raw_rows or not any(value is not None for value in raw_rows[0]):
        return jsonify(error="La primera fila debe contener encabezados."), 422

    header_values = list(raw_rows[0])
    while header_values and header_values[-1] is None:
        header_values.pop()
    columns = [
        {"key": f"column_{index}", "label": str(value or f"Columna {index}")}
        for index, value in enumerate(header_values, start=1)
    ]
    rows = []
    for raw_row in raw_rows[1:]:
        values = list(raw_row[: len(columns)])
        if not any(value is not None for value in values):
            continue
        rows.append(
            {
                column["key"]: excel_value(value)
                for column, value in zip(columns, values)
            }
        )

    source_name = Path(upload.filename).stem
    title = clean_text(request.form.get("title") or source_name, "Título")
    today = date.today().isoformat()
    report_id = f"excel-{slugify(source_name)}-{uuid4().hex[:8]}"
    report = {
        "template": "reports/tabular_report.html",
        "title": title,
        "category": "Excel importado",
        "description": f"Datos importados desde {upload.filename}.",
        "currency": "PEN",
        "company": {"name": "Andes Operaciones", "area": "Análisis de datos"},
        "period": {"start": today, "end": today, "type": "imported"},
        "executive_summary": f"El archivo contiene {len(rows)} registros y {len(columns)} columnas.",
        "columns": columns,
        "rows": rows,
        "signature": {"name": "Análisis de datos", "position": "Responsable del reporte"},
    }
    atomic_write_json(report_data_path(report_id), report)
    return jsonify(
        message="Excel importado y guardado correctamente.",
        report_id=report_id,
        editor_url=f"/editor/{report_id}?role=admin",
    ), 201

