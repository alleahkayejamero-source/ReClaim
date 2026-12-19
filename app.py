"""ReClaim - Intelligent Lost and Found Item Matching and Recovery System.

Run:  python app.py        (first run creates and seeds instance/reclaim.db)
"""
import json
import os
import secrets
from datetime import datetime

import click
from flask import Flask, g, redirect, render_template, request, session, url_for

import config as cfg
import database
import security
from config import Config
from models import notifications as notif_model
from models import users as users_model


def create_app(test_config=None):
    app = Flask(__name__, instance_path=str(cfg.INSTANCE_DIR))
    app.config.from_object(Config)
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    app.config["SECRET_KEY"] = _secret_key(app)

    app.teardown_appcontext(database.close_db)
    with app.app_context():
        database.init_db()

    from routes import admin, auth, claims, main, reports, sysadmin
    for module in (auth, main, reports, claims, admin, sysadmin):
        app.register_blueprint(module.bp)

    @app.before_request
    def load_user():
        security.validate_csrf()
        uid = session.get("user_id")
        g.user = users_model.get_by_id(uid) if uid else None
        if g.user is not None and not g.user["is_active"]:
            session.clear()
            g.user = None

    @app.after_request
    def secure_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy",
                                "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
                                "script-src 'self'; frame-ancestors 'self'")
        return resp

    @app.context_processor
    def inject_globals():
        unread = notif_model.unread_count(g.user["id"]) if g.get("user") else 0
        return {"csrf_token": security.csrf_token, "unread_count": unread, "app_name": cfg.Config.APP_NAME,
                "CATEGORIES": cfg.CATEGORIES, "STATUSES": cfg.STATUSES, "SENSITIVE": cfg.SENSITIVE_CATEGORIES,
                "COLOR_CHOICES": cfg.COLOR_CHOICES, "USER_TYPES": cfg.USER_TYPES,
                "campus_name": app.config["CAMPUS_NAME"]}

    app.jinja_env.globals["csrf_token"] = security.csrf_token
    _register_filters(app)
    _register_errors(app)
    _register_cli(app)
    return app


def _secret_key(app):
    env = os.environ.get("RECLAIM_SECRET_KEY")
    if env:
        return env
    path = cfg.INSTANCE_DIR / "secret.key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip()


def _parse(value):
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(value, fmt)
        except (TypeError, ValueError):
            continue
    return None


def _register_filters(app):
    @app.template_filter("dt")
    def dt(value):
        d = _parse(value)
        return d.strftime("%b %d, %Y, %I:%M %p").replace(" 0", " ") if d else (value or "")

    @app.template_filter("dateonly")
    def dateonly(value):
        d = _parse(value)
        return d.strftime("%b %d, %Y").replace(" 0", " ") if d else (value or "")

    @app.template_filter("ago")
    def ago(value):
        d = _parse(value)
        if not d:
            return value or ""
        secs = (database.now_ph() - d).total_seconds()
        if secs < 60:
            return "just now"
        for size, unit in ((86400 * 30, "mo"), (86400, "d"), (3600, "h"), (60, "min")):
            if secs >= size:
                return f"{int(secs // size)} {unit} ago"
        return "just now"

    @app.template_filter("slug")
    def slug(value):
        return (value or "").lower().replace(" ", "-")

    @app.template_filter("fromjson")
    def fromjson(value):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return []

    @app.template_filter("inputdate")
    def inputdate(value):
        d = _parse(value)
        return d.strftime("%Y-%m-%d") if d else ""

    @app.template_filter("inputtime")
    def inputtime(value):
        d = _parse(value)
        return d.strftime("%H:%M") if d else ""


def _register_errors(app):
    def page(code, title, message):
        def handler(err):
            msg = getattr(err, "description", message) if code == 400 else message
            return render_template("errors/error.html", code=code, title=title, message=msg), code
        return handler

    app.register_error_handler(400, page(400, "That request could not be processed", ""))
    app.register_error_handler(403, page(403, "You do not have access to this page",
                                         "Your account does not have permission to view this page."))
    app.register_error_handler(404, page(404, "We could not find that page",
                                         "The page may have moved, or the report is not available to you."))
    app.register_error_handler(413, page(413, "That upload is too large",
                                         "Photos must be 6 MB or smaller. Please choose a smaller image."))
    app.register_error_handler(500, page(500, "Something went wrong",
                                         "An unexpected error occurred. Please try again in a moment."))


def _register_cli(app):
    @app.cli.command("init-db")
    def init_db_cmd():
        """Create tables and reference data."""
        database.init_db()
        click.echo("Database initialised.")

    @app.cli.command("seed")
    @click.option("--reset", is_flag=True, help="Delete existing data first.")
    def seed_cmd(reset):
        """Load realistic sample campus data."""
        import seed
        seed.run(reset=reset)
        click.echo("Sample data loaded.")


app = create_app()


if __name__ == "__main__":
    with app.app_context():
        import seed
        seed.run_if_empty()
    app.run(debug=os.environ.get("RECLAIM_DEBUG") == "1", host="127.0.0.1", port=5000)
