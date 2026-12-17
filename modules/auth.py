"""Admin login/logout, profile, password change and dashboard settings."""
import re
import time
from urllib.parse import urlparse

from flask import (Blueprint, current_app, g, jsonify, redirect, render_template,
                   request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

import db
from modules.system import log_activity
from utils.helpers import ApiError, choice, clean_text, fmt_dt, json_body, now, to_int, valid_email

bp = Blueprint("auth", __name__)

_failures = {}              # ip -> list of timestamps of failed logins
MAX_FAILURES, WINDOW = 5, 300
_DUMMY_HASH = generate_password_hash("not-a-real-password")


def _locked(ip):
    recent = [t for t in _failures.get(ip, []) if time.time() - t < WINDOW]
    _failures[ip] = recent
    return len(recent) >= MAX_FAILURES


def _safe_next(target):
    """Only allow redirects to local paths (prevents open-redirect attacks)."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@bp.route("/login", methods=["GET", "POST"])
def login():
    if session.get("admin_id") and request.method == "GET":
        return redirect(url_for("page_dashboard"))
    error = None
    if request.method == "POST":
        ip = request.remote_addr or "?"
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        if _locked(ip):
            error = "Too many failed attempts. Please wait 5 minutes and try again."
        elif not username or not password:
            error = "Please enter both username and password."
        else:
            try:
                row = db.query("SELECT id, username, password_hash FROM admin WHERE username = %s",
                               (username,), one=True)
                valid = check_password_hash(row["password_hash"] if row else _DUMMY_HASH, password)
                if row and valid:
                    session.clear()
                    session.permanent = True
                    session["admin_id"] = row["id"]
                    _failures.pop(ip, None)
                    db.execute("UPDATE admin SET last_login = %s WHERE id = %s", (fmt_dt(now()), row["id"]))
                    g.admin = {"id": row["id"]}
                    log_activity("login", "admin", row["id"], "Admin signed in")
                    return redirect(_safe_next(request.args.get("next")) or url_for("page_dashboard"))
                _failures.setdefault(ip, []).append(time.time())
                error = "Invalid username or password."
            except Exception as exc:  # database down / not initialised
                current_app.logger.exception("Login failed: %s", exc)
                error = ("Cannot reach the database. Check your .env settings, make sure MySQL is "
                         "running, and run  python init_db.py  once.")
    return render_template("login.html", error=error, next=request.args.get("next", ""))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("auth.login"))


@bp.get("/api/profile")
def get_profile():
    a = g.admin
    return jsonify({k: a[k] for k in ("username", "full_name", "email", "last_login", "created_at",
                                      "default_range", "recent_orders_count", "theme")})


@bp.put("/api/profile")
def update_profile():
    data = json_body()
    full_name = clean_text(data.get("full_name"), "Full name", 100)
    email = valid_email(data.get("email"))
    db.execute("UPDATE admin SET full_name = %s, email = %s WHERE id = %s", (full_name, email, g.admin["id"]))
    log_activity("update", "admin", g.admin["id"], "Updated profile details")
    return jsonify({"ok": True, "message": "Profile updated."})


@bp.post("/api/change-password")
def change_password():
    data = json_body()
    current = data.get("current_password") or ""
    new = data.get("new_password") or ""
    confirm = data.get("confirm_password") or ""
    row = db.query("SELECT password_hash FROM admin WHERE id = %s", (g.admin["id"],), one=True)
    if not check_password_hash(row["password_hash"], current):
        raise ApiError("Current password is incorrect.", field="current_password")
    if len(new) < 8 or not re.search(r"[A-Za-z]", new) or not re.search(r"\d", new):
        raise ApiError("New password must be at least 8 characters and include a letter and a number.",
                       field="new_password")
    if new == current:
        raise ApiError("New password must be different from the current password.", field="new_password")
    if new != confirm:
        raise ApiError("New password and confirmation do not match.", field="confirm_password")
    db.execute("UPDATE admin SET password_hash = %s WHERE id = %s", (generate_password_hash(new), g.admin["id"]))
    log_activity("update", "admin", g.admin["id"], "Changed account password")
    return jsonify({"ok": True, "message": "Password changed successfully."})


@bp.put("/api/settings")
def update_settings():
    data = json_body()
    rng = choice(str(data.get("default_range", g.admin["default_range"])), ["7", "30", "90", "365", "all"],
                 "Default date range")
    count = to_int(data.get("recent_orders_count", g.admin["recent_orders_count"]), "Recent orders", 3, 25)
    theme = choice(data.get("theme", g.admin["theme"]), ["dark", "light"], "Theme")
    db.execute("UPDATE admin SET default_range = %s, recent_orders_count = %s, theme = %s WHERE id = %s",
               (rng, count, theme, g.admin["id"]))
    return jsonify({"ok": True, "message": "Settings saved."})
