import json
import os
import tempfile
from pathlib import Path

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

from .permissions import DEFAULT_ROLE, ROLE_LABELS, UserContext
from .services.pdf_service import PdfGenerationError, html_to_pdf
from .services.report_renderer import (
    DEFAULT_TEMPLATE,
    ReportDataError,
    ReportRenderError,
)


reports_bp = Blueprint("reports", __name__)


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

