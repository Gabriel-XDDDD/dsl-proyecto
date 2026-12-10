from pathlib import Path

from flask import Flask

from .filters import register_filters
from .routes import reports_bp


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        REPORT_DATA_DIR=project_root / "data",
    )

    if test_config:
        app.config.update(test_config)

    register_filters(app)
    app.register_blueprint(reports_bp)
    return app

