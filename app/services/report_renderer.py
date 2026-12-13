"""Renderiza reportes: plantilla Jinja2 + datos JSON + contexto de usuario → HTML."""

from datetime import datetime

from flask import url_for
from jinja2 import ChainableUndefined, ChoiceLoader, FileSystemLoader, TemplateError
from jinja2.sandbox import ImmutableSandboxedEnvironment

from ..filters import register_filters
from ..permissions import filter_report_for_role, register_permissions

DEFAULT_TEMPLATE = "reports/monthly_report.html"


class ReportDataError(ValueError):
    """The JSON data cannot be used to build a report."""


class ReportRenderError(Exception):
    """The template could not be rendered."""


class ReportRenderer:
    """Public interface of the templates module.

    El entorno está aislado (*sandbox*) porque el editor permite renderizar
    plantillas escritas por el usuario. Tampoco expone ``config`` ni
    ``request`` de Flask.
    """

    def __init__(self, template_dirs):
        self.environment = ImmutableSandboxedEnvironment(
            loader=ChoiceLoader(
                [FileSystemLoader(directory) for directory in template_dirs]
            ),
            autoescape=True,
            # Un dato ausente se muestra vacío o "—" en lugar de romper el reporte.
            undefined=ChainableUndefined,
        )
        register_filters(self.environment)
        register_permissions(self.environment)
        self.environment.globals["url_for"] = url_for

    def render(self, report, user, *, report_id="", template_name=None,
               generated_at=None):
        """Render ``report`` with its template (or ``template_name``)."""
        context = self._context(report, user, report_id, generated_at)
        name = template_name or report.get("template") or DEFAULT_TEMPLATE
        if not isinstance(name, str) or not name.startswith("reports/"):
            raise ReportDataError("La plantilla debe pertenecer a 'reports/'.")
        return self._render(lambda: self.environment.get_template(name), context)

    def render_source(self, source, report, user, *, report_id="",
                      generated_at=None):
        """Render template source code, as sent by the editor."""
        context = self._context(report, user, report_id, generated_at)
        return self._render(lambda: self.environment.from_string(source), context)

    @staticmethod
    def _context(report, user, report_id, generated_at):
        if not isinstance(report, dict):
            raise ReportDataError("Los datos del reporte deben ser un objeto JSON.")
        return {
            "report": filter_report_for_role(report, user.role),
            "report_id": report_id,
            "current_role": user.role,
            "generated_at": generated_at or datetime.now(),
        }

    @staticmethod
    def _render(load_template, context):
        try:
            return load_template().render(context)
        except TemplateError as error:
            raise ReportRenderError(str(error)) from error
        except Exception as error:
            # Una plantilla puede provocar TypeError, ZeroDivisionError, etc.
            raise ReportRenderError(f"{type(error).__name__}: {error}") from error
