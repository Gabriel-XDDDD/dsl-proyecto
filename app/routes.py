import json
from pathlib import Path

from flask import Blueprint, Response, abort, current_app, redirect, render_template, url_for
from weasyprint import CSS, HTML


reports_bp = Blueprint("reports", __name__)


def load_report(report_id):
    data_dir = Path(current_app.config["REPORT_DATA_DIR"]).resolve()
    report_path = (data_dir / f"{report_id}.json").resolve()

    if report_path.parent != data_dir or not report_path.is_file():
        abort(404)

    with report_path.open(encoding="utf-8") as report_file:
        return json.load(report_file)


def render_report(report_id, *, pdf_mode=False):
    report = load_report(report_id)
    template_name = report.get("template", "reports/monthly_report.html")
    return render_template(template_name, report=report, pdf_mode=pdf_mode)


@reports_bp.get("/")
def index():
    return redirect(url_for("reports.preview_report", report_id="sample_report"))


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

