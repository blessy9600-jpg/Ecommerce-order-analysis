"""Module 4 - Customer management, purchase history and loyalty tiers."""
from flask import Blueprint, current_app, jsonify, request

import db
from modules.system import log_activity
from utils.helpers import (ApiError, clean_text, fmt_dt, json_body, like, now, page_args, paged, to_int,
                           valid_email, valid_phone)

bp = Blueprint("customers", __name__, url_prefix="/api")


def tier_of(spent):
    cfg = current_app.config
    spent = float(spent or 0)
    if spent >= cfg["TIER_PLATINUM"]:
        return "Platinum"
    if spent >= cfg["TIER_GOLD"]:
        return "Gold"
    if spent >= cfg["TIER_SILVER"]:
        return "Silver"
    return "Bronze" if spent > 0 else "New"


_AGG = ("LEFT JOIN (SELECT customer_id, COUNT(*) AS orders_count, SUM(total_amount) AS spent, "
        "MAX(order_date) AS last_order FROM orders WHERE status <> 'Cancelled' GROUP BY customer_id) s "
        "ON s.customer_id = c.id")
_COLS = ("c.id, c.name, c.email, c.phone, c.address, c.city, c.created_at, COALESCE(s.orders_count, 0) AS total_orders, "
         "COALESCE(s.spent, 0) AS total_spent, s.last_order")
SORTS = {"name": "c.name", "orders": "total_orders", "spent": "total_spent", "recent": "s.last_order", "id": "c.id"}


def _decorate(c):
    c["total_spent"] = float(c["total_spent"])
    c["total_orders"] = int(c["total_orders"])
    c["tier"] = tier_of(c["total_spent"])
    c["frequent"] = c["total_orders"] >= current_app.config["FREQUENT_MIN_ORDERS"]
    c["avg_order"] = round(c["total_spent"] / c["total_orders"], 2) if c["total_orders"] else 0
    return c


@bp.get("/customers")
def list_customers():
    page, per_page = page_args(10, 200)
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        where.append("(c.name LIKE %s ESCAPE '!' OR c.email LIKE %s ESCAPE '!')")
        params += [like(q[:80])] * 2
    cfg = current_app.config
    tier = request.args.get("tier")
    spent = "COALESCE(s.spent, 0)"
    bounds_ = {"Platinum": f"{spent} >= {cfg['TIER_PLATINUM']}",
               "Gold": f"{spent} >= {cfg['TIER_GOLD']} AND {spent} < {cfg['TIER_PLATINUM']}",
               "Silver": f"{spent} >= {cfg['TIER_SILVER']} AND {spent} < {cfg['TIER_GOLD']}",
               "Bronze": f"{spent} > 0 AND {spent} < {cfg['TIER_SILVER']}",
               "New": f"{spent} = 0"}
    if tier in bounds_:
        where.append(bounds_[tier])
    if request.args.get("frequent") == "1":
        where.append(f"COALESCE(s.orders_count, 0) >= {int(cfg['FREQUENT_MIN_ORDERS'])}")
    sort = SORTS.get(request.args.get("sort", "name"), "c.name")
    direction = "DESC" if request.args.get("dir") == "desc" else "ASC"
    clause = " AND ".join(where)
    total = int(db.scalar("SELECT COUNT(*) FROM customers c " + _AGG + " WHERE " + clause, params))
    rows = db.query(f"SELECT {_COLS} FROM customers c {_AGG} WHERE {clause} ORDER BY {sort} {direction}, c.id ASC "
                    "LIMIT %s OFFSET %s", params + [per_page, (page - 1) * per_page])
    return jsonify(paged([_decorate(r) for r in rows], total, page, per_page))


@bp.get("/customers/<int:customer_id>")
def get_customer(customer_id):
    c = db.query(f"SELECT {_COLS} FROM customers c {_AGG} WHERE c.id = %s", (customer_id,), one=True)
    if not c:
        raise ApiError("Customer not found.", 404)
    c = _decorate(c)
    orders = db.query(
        "SELECT o.id, o.order_number, o.order_date, o.status, o.total_amount, "
        "(SELECT COALESCE(SUM(quantity), 0) FROM order_items WHERE order_id = o.id) AS item_count "
        "FROM orders o WHERE o.customer_id = %s ORDER BY o.order_date DESC, o.id DESC", (customer_id,))
    c["orders"] = orders
    c["cancelled_orders"] = sum(1 for o in orders if o["status"] == "Cancelled")
    c["favourite_categories"] = db.query(
        "SELECT cat.name, SUM(sh.quantity) AS units, SUM(sh.revenue) AS revenue FROM sales_history sh "
        "JOIN orders o ON o.id = sh.order_id JOIN products p ON p.id = sh.product_id "
        "JOIN categories cat ON cat.id = p.category_id WHERE o.customer_id = %s "
        "GROUP BY cat.id, cat.name ORDER BY units DESC LIMIT 3", (customer_id,))
    c["top_products"] = db.query(
        "SELECT p.name, SUM(sh.quantity) AS units FROM sales_history sh JOIN orders o ON o.id = sh.order_id "
        "JOIN products p ON p.id = sh.product_id WHERE o.customer_id = %s GROUP BY p.id, p.name "
        "ORDER BY units DESC, p.name LIMIT 5", (customer_id,))
    return jsonify(c)


def _validate(customer_id=None):
    data = json_body()
    name = clean_text(data.get("name"), "Name", 100)
    email = valid_email(data.get("email"))
    if db.query("SELECT id FROM customers WHERE LOWER(email) = %s AND id <> %s", (email, customer_id or 0), one=True):
        raise ApiError("Another customer already uses this email address.", field="Email")
    phone = valid_phone(data.get("phone"))
    address = clean_text(data.get("address"), "Address", 255, required=False)
    city = clean_text(data.get("city"), "City", 60, required=False)
    return name, email, phone, address, city


@bp.post("/customers")
def create_customer():
    name, email, phone, address, city = _validate()
    cid, _ = db.execute("INSERT INTO customers (name, email, phone, address, city, created_at) VALUES (%s,%s,%s,%s,%s,%s)",
                        (name, email, phone, address, city, fmt_dt(now())))
    log_activity("create", "customer", cid, f"Added customer {name}")
    return jsonify({"ok": True, "id": cid, "message": "Customer added successfully."}), 201


@bp.put("/customers/<int:customer_id>")
def update_customer(customer_id):
    if not db.query("SELECT id FROM customers WHERE id = %s", (customer_id,), one=True):
        raise ApiError("Customer not found.", 404)
    name, email, phone, address, city = _validate(customer_id)
    db.execute("UPDATE customers SET name=%s, email=%s, phone=%s, address=%s, city=%s WHERE id=%s",
               (name, email, phone, address, city, customer_id))
    log_activity("update", "customer", customer_id, f"Updated customer {name}")
    return jsonify({"ok": True, "message": "Customer updated successfully."})


@bp.delete("/customers/<int:customer_id>")
def delete_customer(customer_id):
    c = db.query("SELECT id, name FROM customers WHERE id = %s", (customer_id,), one=True)
    if not c:
        raise ApiError("Customer not found.", 404)
    n = int(db.scalar("SELECT COUNT(*) FROM orders WHERE customer_id = %s", (customer_id,)))
    if n:
        raise ApiError(f"{c['name']} has {n} order(s) on record and cannot be deleted. "
                       "Delete or reassign those orders first.", 409)
    db.execute("DELETE FROM customers WHERE id = %s", (customer_id,))
    log_activity("delete", "customer", customer_id, f"Deleted customer {c['name']}")
    return jsonify({"ok": True, "message": f"Customer {c['name']} deleted."})
