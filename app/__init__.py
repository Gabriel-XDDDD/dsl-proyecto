from pathlib import Path

from flask import Flask

from .filters import register_filters
from .permissions import register_permissions
from .routes import reports_bp


def create_app(test_config=None):
    project_root = Path(__file__).resolve().parent.parent
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        REPORT_DATA_DIR=project_root / "data",
        REPORT_TEMPLATE_DIR=Path(app.root_path) / "templates",
        MAX_TEMPLATE_SIZE=200_000,
    )

    if test_config:
        app.config.update(test_config)

    register_filters(app)
    register_permissions(app)
    app.register_blueprint(reports_bp)
    return app

