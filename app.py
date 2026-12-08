"""MediStock Flask application factory and entry point."""

from __future__ import annotations

import os
from typing import Any

from flask import Flask

import config
from db import close_db, init_db
from routes import bp
from security import configure_security


def create_app(test_config: dict[str, Any] | None = None) -> Flask:
    """Create, configure, and return the MediStock Flask application."""
    app = Flask(__name__)
    app.config.from_mapping(
        SECRET_KEY=config.get_secret_key(),
        DATABASE=config.DEFAULT_DB_PATH,
        SEED_DEFAULT_DATA=True,
        DEBUG=False,
        TESTING=False,
    )
    if test_config:
        app.config.update(test_config)

    configure_security(app)
    app.teardown_appcontext(close_db)
    app.register_blueprint(bp)

    seed = bool(app.config.get("SEED_DEFAULT_DATA", True))
    init_db(app, seed=seed)

    return app


app = create_app()

if __name__ == "__main__":
    port_env = os.environ.get("PORT", "").strip()
    if port_env:
        app.run(host="0.0.0.0", port=int(port_env), debug=False)
    else:
        app.run(host="127.0.0.1", port=5000, debug=False)
