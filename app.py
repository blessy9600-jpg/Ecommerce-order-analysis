
"""
OrderPulse - E-Commerce Order Analysis System
Flask application entry point.

Run with: python app.py
Open: http://127.0.0.1:5000
"""

import os
import hmac
import logging
import math
import secrets

from datetime import date, datetime
from decimal import Decimal

import numpy as np

from dotenv import load_dotenv

# Load environment variables BEFORE importing config and db
load_dotenv()

from flask import (
    Flask, g, jsonify, redirect,
    render_template, request, session, url_for
)

from flask.json.provider import DefaultJSONProvider, _default as _flask_default

from utils.helpers import ApiError


UNSAFE = {"POST", "PUT", "PATCH", "DELETE"}
PUBLIC_ENDPOINTS = {"static", "auth.login", "health"}


# ---------------------------------------------------------
# JSON HANDLING
# ---------------------------------------------------------

def _sanitize(obj):

    if isinstance(obj, dict):
        return {str(k): _sanitize(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple, set)):
        return [_sanitize(v) for v in obj]

    if isinstance(obj, (float, np.floating)):
        f = float(obj)
        return None if math.isnan(f) or math.isinf(f) else f

    if isinstance(obj, np.integer):
        return int(obj)

    if isinstance(obj, np.bool_):
        return bool(obj)

    return obj


class AppJSONProvider(DefaultJSONProvider):

    @staticmethod
    def default(o):

        if isinstance(o, Decimal):
            return float(o)

        if isinstance(o, datetime):
            return o.strftime("%Y-%m-%d %H:%M:%S")

        if isinstance(o, date):
            return o.strftime("%Y-%m-%d")

        return _flask_default(o)

    def dumps(self, obj, **kwargs):
        return super().dumps(_sanitize(obj), **kwargs)


# ---------------------------------------------------------
# APP FACTORY
# ---------------------------------------------------------

def create_app(overrides=None):

    app = Flask(__name__)

    # Import after loading environment variables
    from config import Config
    import db

    app.config.from_object(Config)

    if overrides:
        app.config.update(overrides)

    app.json = AppJSONProvider(app)
    app.json.sort_keys = False

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s"
    )

    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)

    # Import application modules
    from modules import (
        analytics, auth, chatbot, customers,
        dashboard, inventory, orders,
        products, reports, system
    )

    modules = (
        auth, system, dashboard, orders,
        products, customers, inventory,
        analytics, chatbot, reports
    )

    for module in modules:
        app.register_blueprint(module.bp)

    # -----------------------------------------------------
    # REQUEST GUARDS
    # -----------------------------------------------------

    @app.before_request
    def guard():

        endpoint = request.endpoint

        if endpoint is None:
            return None

        if request.method in UNSAFE:

            sent = (
                request.headers.get("X-CSRF-Token")
                or request.form.get("csrf_token")
                or ""
            )

            expected = session.get("csrf", "")

            if not expected or not hmac.compare_digest(sent, expected):

                if _wants_json():
                    return jsonify({
                        "error": "Your session has expired. Please refresh the page and try again."
                    }), 400

                return render_template(
                    "error.html",
                    code=400,
                    title="Session expired",
                    message="Your security token is missing or expired. Go back, refresh the page and try again."
                ), 400

        if endpoint in PUBLIC_ENDPOINTS:
            return None

        admin_id = session.get("admin_id")

        admin = (
            db.query(
                "SELECT * FROM admin WHERE id = %s",
                (admin_id,),
                one=True
            )
            if admin_id else None
        )

        if not admin:

            session.pop("admin_id", None)

            if _wants_json():
                return jsonify({
                    "error": "Please sign in again.",
                    "login": True
                }), 401

            return redirect(
                url_for(
                    "auth.login",
                    next=request.full_path.rstrip("?")
                )
            )

        g.admin = admin

        return None

    # -----------------------------------------------------
    # RESPONSE HEADERS
    # -----------------------------------------------------

    @app.after_request
    def headers(resp):

        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"

        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            "script-src 'self' https://cdn.jsdelivr.net; "
            "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
            "font-src 'self' https://fonts.gstatic.com; "
            "img-src 'self' data: blob:; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )

        if request.path.startswith("/api") or request.path.startswith("/reports"):
            resp.headers["Cache-Control"] = "no-store"

        return resp

    # -----------------------------------------------------
    # CONTEXT PROCESSOR
    # -----------------------------------------------------

    @app.context_processor
    def inject():

        if "csrf" not in session:
            session["csrf"] = secrets.token_hex(24)

        def asset(path):

            full = os.path.join(app.static_folder, path)

            try:
                version = int(os.path.getmtime(full))
            except OSError:
                version = 0

            return url_for(
                "static",
                filename=path,
                v=version
            )

        return {
            "admin": getattr(g, "admin", None),
            "csrf_token": session["csrf"],
            "asset": asset,
            "app_name": app.config["APP_NAME"],
            "app_version": app.config["APP_VERSION"]
        }

    # -----------------------------------------------------
    # ERROR HANDLING
    # -----------------------------------------------------

    def _wants_json():

        return (
            request.path.startswith("/api")
            or request.headers.get("X-Requested-With") == "fetch"
            or request.is_json
        )

    @app.errorhandler(ApiError)
    def api_error(e):

        return jsonify({
            "error": e.message,
            "field": e.field
        }), e.status

    @app.errorhandler(404)
    def not_found(e):

        if _wants_json():
            return jsonify({"error": "Not found."}), 404

        return render_template(
            "error.html",
            code=404,
            title="Page not found",
            message="The page you are looking for does not exist."
        ), 404

    @app.errorhandler(405)
    def not_allowed(e):

        return jsonify({
            "error": "Method not allowed."
        }), 405

    @app.errorhandler(413)
    def too_large(e):

        return jsonify({
            "error": "The uploaded file is too large (max 4 MB)."
        }), 413

    @app.errorhandler(Exception)
    def server_error(e):

        from werkzeug.exceptions import HTTPException

        if isinstance(e, HTTPException):
            return e

        app.logger.exception("Unhandled error: %s", e)

        error_text = str(e).lower()

        database_errors = (
            "can't connect",
            "connection refused",
            "access denied",
            "unknown database",
            "doesn't exist",
            "no such table"
        )

        if any(k in error_text for k in database_errors):

            msg = (
                "Database problem: check that MySQL is running, "
                "your .env settings are correct and that you ran "
                "'python init_db.py'."
            )

        else:

            msg = "Something went wrong on the server. Please try again."

        if _wants_json():
            return jsonify({"error": msg}), 500

        return render_template(
            "error.html",
            code=500,
            title="Server error",
            message=msg
        ), 500

    # -----------------------------------------------------
    # WEBSITE PAGES
    # -----------------------------------------------------

    pages = [
        ("dashboard", ["/", "/dashboard"], "dashboard.html", "Dashboard"),
        ("orders", ["/orders"], "orders.html", "Orders"),
        ("products", ["/products"], "products.html", "Products"),
        ("customers", ["/customers"], "customers.html", "Customers"),
        ("tracking", ["/tracking"], "tracking.html", "Order Tracking"),
        ("analytics", ["/analytics"], "analytics.html", "Analytics"),
        ("inventory", ["/inventory"], "inventory.html", "Inventory"),
        ("chatbot", ["/chatbot"], "chatbot.html", "AI Assistant"),
        ("reports", ["/reports"], "reports.html", "Reports"),
        ("settings", ["/settings"], "settings.html", "Settings")
    ]

    def make_view(name, template, title):

        def view():
            return render_template(
                template,
                active=name,
                page_title=title
            )

        view.__name__ = f"page_{name}"

        return view

    for name, paths, template, title in pages:

        view = make_view(name, template, title)

        for i, path in enumerate(paths):

            app.add_url_rule(
                path,
                endpoint=f"page_{name}" if i == 0 else f"page_{name}_{i}",
                view_func=view
            )

    # -----------------------------------------------------
    # HEALTH CHECK
    # -----------------------------------------------------

    @app.get("/health")
    def health():

        return jsonify({
            "status": "ok"
        })

    return app


# ---------------------------------------------------------
# RUN APPLICATION
# ---------------------------------------------------------

app = create_app()


if __name__ == "__main__":

    debug = os.getenv("FLASK_DEBUG", "0") == "1"

    print("\nOrderPulse is starting...")
    print("Open http://127.0.0.1:5000 in your browser\n")

    app.run(
        host="127.0.0.1",
        port=int(os.getenv("PORT", "5000")),
        debug=debug
    )

