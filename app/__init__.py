from pathlib import Path

from flask import Flask

from .routes import reports_bp
from .services.report_renderer import ReportRenderer


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        REPORT_DATA_DIR=project_root / "data",
        REPORT_TEMPLATE_DIR=Path(app.root_path) / "templates",
        MAX_TEMPLATE_SIZE=200_000,
        MAX_UPLOAD_SIZE=5_000_000,
        MAX_IMPORT_ROWS=1_000,
        MAX_IMPORT_COLUMNS=30,
    )

    if test_config:
        app.config.update(test_config)

    # La carpeta configurada tiene prioridad; los parciales y macros de la
    # aplicación quedan como respaldo.
    app.extensions["report_renderer"] = ReportRenderer(
        [app.config["REPORT_TEMPLATE_DIR"], Path(app.root_path) / "templates"]
    )
    app.register_blueprint(reports_bp)
    return app

