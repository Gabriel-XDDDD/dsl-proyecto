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
from jinja2 import TemplateError
from weasyprint import CSS, HTML

from .permissions import ROLE_LABELS


reports_bp = Blueprint("reports", __name__)


def selected_role(payload=None):
    role = (payload or {}).get("role") or request.args.get("role", "admin")
    if role not in ROLE_LABELS:
        abort(400, description="El rol indicado no es válido.")
    return role


def load_report(report_id):
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    report_path = (data_dir / f"{report_id}.json").resolve()

    if report_path.parent != data_dir or not report_path.is_file():
        abort(404)

    with report_path.open(encoding="utf-8") as report_file:
        return json.load(report_file)


def render_report(report_id, *, pdf_mode=False):
    report = load_report(report_id)
    current_role = selected_role()
    template_name = report.get("template", "reports/monthly_report.html")
    return render_template(
        template_name,
        report=report,
        report_id=report_id,
        current_role=current_role,
        pdf_mode=pdf_mode,
    )


def editable_template_path(report):
    templates_dir = Path(current_app.config["REPORT_TEMPLATE_DIR"]).resolve()
    template_name = report.get("template", "reports/monthly_report.html")
    template_path = (templates_dir / template_name).resolve()

    if (
        templates_dir not in template_path.parents
        or template_path.suffix != ".html"
        or not template_path.is_file()
    ):
        abort(404)
    return template_path


def template_source_from_request(payload=None):
    payload = payload or request.get_json(silent=True) or {}
    source = payload.get("template")
    if not isinstance(source, str) or not source.strip():
        abort(400, description="La plantilla no puede estar vacía.")
    if len(source.encode("utf-8")) > current_app.config["MAX_TEMPLATE_SIZE"]:
        abort(413, description="La plantilla supera el tamaño permitido.")
    return source


def render_template_source(source, report, report_id, current_role):
    template = current_app.jinja_env.from_string(source)
    return template.render(
        report=report,
        report_id=report_id,
        current_role=current_role,
        pdf_mode=False,
    )


@reports_bp.get("/")
def index():
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    reports = []
    for report_path in sorted(data_dir.glob("*.json")):
        with report_path.open(encoding="utf-8") as report_file:
            report = json.load(report_file)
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
    html = render_report(report_id, pdf_mode=True)
    stylesheet = Path(current_app.root_path) / "static" / "css" / "report.css"
    pdf = HTML(string=html, base_url=current_app.root_path).write_pdf(
        stylesheets=[CSS(filename=stylesheet)]
    )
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
    payload = request.get_json(silent=True) or {}
    source = template_source_from_request(payload)
    current_role = selected_role(payload)
    try:
        html = render_template_source(source, report, report_id, current_role)
    except TemplateError as error:
        return jsonify(error=str(error)), 422
    return jsonify(html=html)


@reports_bp.put("/api/reports/<report_id>/template")
def save_report_template(report_id):
    report = load_report(report_id)
    template_path = editable_template_path(report)
    payload = request.get_json(silent=True) or {}
    source = template_source_from_request(payload)
    current_role = selected_role(payload)

    try:
        render_template_source(source, report, report_id, current_role)
    except TemplateError as error:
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

    os.replace(temporary_path, template_path)
    return jsonify(message="Plantilla guardada correctamente.")

