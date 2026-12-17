"""Cross-cutting features: activity log, notification centre, global search, system info."""
import platform
import sys
from importlib import metadata

from flask import Blueprint, current_app, jsonify, request, session

import db
from utils.helpers import ApiError, as_date, fmt_dt, json_body, like, now, today

bp = Blueprint("system", __name__, url_prefix="/api")


# ------------------------------------------------------------- activity log
def log_activity(action, entity, entity_id, description):
    db.execute(
        "INSERT INTO activity_log (admin_id, action, entity, entity_id, description, created_at) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        (session.get("admin_id"), action, entity, entity_id, description[:255], fmt_dt(now())))


@bp.get("/activity")
def activity():
    limit = max(1, min(int(request.args.get("limit", 15) or 15), 100))
    rows = db.query("SELECT id, action, entity, entity_id, description, created_at "
                    "FROM activity_log ORDER BY created_at DESC, id DESC LIMIT %s", (limit,))
    return jsonify(rows)


# ------------------------------------------------------------- notifications
def sync_notifications():
    """Make the notification table reflect the *current* state of stock and deliveries.

    Alerts that are no longer true (stock refilled, order delivered) are removed;
    new problems create an unread notification automatically.
    """
    wanted = {}
    for p in db.query("SELECT id, name, stock, reorder_level FROM products WHERE is_active = 1 "
                      "AND stock <= reorder_level"):
        if p["stock"] <= 0:
            wanted[f"out:{p['id']}"] = ("stock", f"{p['name']} is out of stock", "/inventory?filter=out")
        else:
            wanted[f"low:{p['id']}"] = (
                "stock", f"Low stock: {p['name']} - {p['stock']} left (reorder level {p['reorder_level']})",
                "/inventory?filter=low")
    t = today()
    for o in db.query("SELECT id, order_number, expected_delivery FROM orders "
                      "WHERE status IN ('Order Placed','Processing','Shipped','Out for Delivery')"):
        exp = as_date(o["expected_delivery"])
        if exp and exp < t:
            days = (t - exp).days
            wanted[f"delay:{o['id']}"] = (
                "delay", f"Order {o['order_number']} is {days} day{'s' if days != 1 else ''} overdue "
                         f"(expected {exp.strftime('%d %b')})", f"/tracking?order={o['id']}")

    existing = {r["ref_key"]: r for r in db.query("SELECT id, ref_key, message FROM notifications")}
    with db.transaction():
        for key, (ntype, message, link) in wanted.items():
            if key not in existing:
                db.execute("INSERT INTO notifications (ref_key, type, message, link, is_read, created_at) "
                           "VALUES (%s, %s, %s, %s, 0, %s)", (key, ntype, message, link, fmt_dt(now())))
            elif existing[key]["message"] != message:
                db.execute("UPDATE notifications SET message = %s WHERE id = %s", (message, existing[key]["id"]))
        for key, row in existing.items():
            if key.startswith(("low:", "out:", "delay:")) and key not in wanted:
                db.execute("DELETE FROM notifications WHERE id = %s", (row["id"],))
        # keep the table small: only the newest 30 "new order" notices
        old = db.query("SELECT id FROM notifications WHERE type = 'order' ORDER BY created_at DESC, id DESC")
        for row in old[30:]:
            db.execute("DELETE FROM notifications WHERE id = %s", (row["id"],))


def notify_new_order(order_id, order_number):
    db.execute("INSERT INTO notifications (ref_key, type, message, link, is_read, created_at) "
               "VALUES (%s, 'order', %s, %s, 0, %s)",
               (f"new:{order_id}", f"New order {order_number} received", f"/orders?open={order_id}", fmt_dt(now())))


@bp.get("/notifications")
def notifications():
    sync_notifications()
    rows = db.query("SELECT id, type, message, link, is_read, created_at FROM notifications "
                    "ORDER BY is_read ASC, created_at DESC, id DESC LIMIT 40")
    unread = db.scalar("SELECT COUNT(*) FROM notifications WHERE is_read = 0")
    return jsonify({"items": rows, "unread": int(unread)})


@bp.post("/notifications/read")
def notifications_read():
    data = request.get_json(silent=True) or {}
    ids = data.get("ids")
    if ids:
        clean = [int(i) for i in ids if str(i).isdigit()][:100]
        for nid in clean:
            db.execute("UPDATE notifications SET is_read = 1 WHERE id = %s", (nid,))
    else:
        db.execute("UPDATE notifications SET is_read = 1 WHERE is_read = 0")
    return jsonify({"ok": True})


@bp.delete("/notifications")
def notifications_clear():
    """Dismiss all read notifications."""
    db.execute("DELETE FROM notifications WHERE is_read = 1")
    return jsonify({"ok": True})


# ------------------------------------------------------------- global search
@bp.get("/search")
def search():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"orders": [], "products": [], "customers": []})
    term = like(q[:60])
    orders = db.query(
        "SELECT o.id, o.order_number, o.status, o.total_amount, c.name AS customer_name FROM orders o "
        "JOIN customers c ON c.id = o.customer_id WHERE o.order_number LIKE %s ESCAPE '!' "
        "OR o.tracking_id LIKE %s ESCAPE '!' OR c.name LIKE %s ESCAPE '!' "
        "ORDER BY o.order_date DESC LIMIT 5", (term, term, term))
    products = db.query(
        "SELECT p.id, p.name, p.price, p.stock, c.name AS category FROM products p "
        "JOIN categories c ON c.id = p.category_id WHERE p.name LIKE %s ESCAPE '!' "
        "OR c.name LIKE %s ESCAPE '!' ORDER BY p.name LIMIT 5", (term, term))
    customers = db.query(
        "SELECT id, name, email, city FROM customers WHERE name LIKE %s ESCAPE '!' "
        "OR email LIKE %s ESCAPE '!' ORDER BY name LIMIT 5", (term, term))
    return jsonify({"orders": orders, "products": products, "customers": customers})


# ------------------------------------------------------------- system info
def _version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return "not installed"


@bp.get("/system-info")
def system_info():
    cfg = current_app.config
    if cfg["DB_BACKEND"] == "sqlite":
        server = "SQLite " + str(db.scalar("SELECT sqlite_version()", default="?"))
        database = cfg["SQLITE_PATH"].split("/")[-1]
    else:
        server = "MySQL " + str(db.scalar("SELECT VERSION()", default="?"))
        database = f"{cfg['MYSQL_DATABASE']} @ {cfg['MYSQL_HOST']}:{cfg['MYSQL_PORT']}"
    tables = {}
    for t in ("customers", "products", "categories", "orders", "order_items", "payments",
              "inventory", "delivery_tracking", "sales_history"):
        tables[t] = int(db.scalar(f"SELECT COUNT(*) FROM {t}"))
    return jsonify({
        "app": f"{cfg['APP_NAME']} v{cfg['APP_VERSION']}",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "flask": _version("flask"),
        "pandas": _version("pandas"),
        "database_server": server,
        "database": database,
        "gemini_configured": bool(cfg["GEMINI_API_KEY"]),
        "gemini_model": cfg["GEMINI_MODEL"] if cfg["GEMINI_API_KEY"] else None,
        "server_time": fmt_dt(now()),
        "tables": tables,
    })
