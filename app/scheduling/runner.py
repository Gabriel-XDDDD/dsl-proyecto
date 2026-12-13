"""Genera el PDF de una programación y lo envía, reintentando si falla."""

import json
import logging
import time
from pathlib import Path

from ..permissions import UserContext
from ..services.pdf_service import html_to_pdf
from ..services.report_renderer import ReportDataError, ReportRenderError
from .delivery import PermanentDeliveryError, build_message

logger = logging.getLogger(__name__)

# Errores de datos o de plantilla: fallarían igual en cada intento.
PERMANENT_ERRORS = (ReportDataError, ReportRenderError, PermanentDeliveryError)


class ReportJobRunner:
    def __init__(self, app, delivery, history, *, sleep=time.sleep,
                 pdf_builder=html_to_pdf):
        self.app = app
        self.delivery = delivery
        self.history = history
        self.sleep = sleep
        self.pdf_builder = pdf_builder

    def run(self, schedule):
        """Return ``True`` if the report was sent."""
        for attempt in range(1, schedule.max_attempts + 1):
            try:
                destination = self._send_once(schedule)
            except Exception as error:
                final = (
                    isinstance(error, PERMANENT_ERRORS)
                    or attempt == schedule.max_attempts
                )
                self.history.record(
                    schedule.id,
                    attempt,
                    "failed" if final else "retrying",
                    f"{type(error).__name__}: {error}",
                )
                logger.warning(
                    "%s: intento %s de %s falló: %s",
                    schedule.id, attempt, schedule.max_attempts, error,
                )
                if final:
                    return False
                # Espera exponencial: base, 2×base, 4×base...
                self.sleep(schedule.retry_delay_seconds * 2 ** (attempt - 1))
            else:
                self.history.record(schedule.id, attempt, "sent", destination)
                logger.info("%s: enviado (%s)", schedule.id, destination)
                return True
        return False

    def _send_once(self, schedule):
        report = self._load_report(schedule.report_id)
        with self.app.test_request_context():
            html = self.app.extensions["report_renderer"].render(
                report, UserContext(schedule.role)
            )
            pdf = self.pdf_builder(html, self.app.static_folder)

        title = " ".join(str(report.get("title") or schedule.report_id).split())
        message = build_message(
            self.delivery.sender,
            schedule.recipients,
            title,
            f"Adjuntamos el reporte «{title}».\n\n"
            "Mensaje generado automáticamente por JINJA-RPT.",
            pdf,
            f"{schedule.report_id}.pdf",
        )
        return self.delivery.send(message)

    def _load_report(self, report_id):
        path = Path(self.app.config["REPORT_DATA_DIR"]) / f"{report_id}.json"
        try:
            report = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError as error:
            raise ReportDataError(f"No existe el reporte '{report_id}'.") from error
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ReportDataError("El archivo de datos no es un JSON válido.") from error
        if not isinstance(report, dict):
            raise ReportDataError("Los datos del reporte deben ser un objeto JSON.")
        return report
