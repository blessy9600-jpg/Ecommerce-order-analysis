"""Module 8 - Inventory management: stock levels, adjustments, alerts and history."""
import math
from datetime import timedelta

from flask import Blueprint, jsonify, request

import db
from modules.system import log_activity, sync_notifications
from utils.helpers import (ApiError, choice, clean_text, fmt_d, fmt_dt, json_body, like, now, page_args, paged,
                           parse_date, to_int, today, bounds)

bp = Blueprint("inventory", __name__, url_prefix="/api/inventory")


def _status(p):
    if not p["is_active"]:
        return "Inactive"
    if p["stock"] <= 0:
        return "Out of Stock"
    if p["stock"] <= p["reorder_level"]:
        return "Low Stock"
    return "In Stock"


@bp.get("/summary")
def summary():
    row = db.query(
        "SELECT COUNT(*) AS products, COALESCE(SUM(stock), 0) AS units, "
        "COALESCE(SUM(stock * cost_price), 0) AS cost_value, COALESCE(SUM(stock * price), 0) AS retail_value, "
        "COALESCE(SUM(CASE WHEN is_active = 1 AND stock > 0 AND stock <= reorder_level THEN 1 ELSE 0 END), 0) AS low, "
        "COALESCE(SUM(CASE WHEN is_active = 1 AND stock <= 0 THEN 1 ELSE 0 END), 0) AS out_of_stock FROM products",
        one=True)
    week = fmt_d(today() - timedelta(days=7))
    moves = db.query("SELECT COALESCE(SUM(CASE WHEN change_qty > 0 THEN change_qty ELSE 0 END), 0) AS units_in, "
                     "COALESCE(SUM(CASE WHEN change_qty < 0 THEN -change_qty ELSE 0 END), 0) AS units_out "
                     "FROM inventory WHERE created_at >= %s", (week,), one=True)
    return jsonify({
        "products": int(row["products"]), "units": int(row["units"]),
        "cost_value": float(row["cost_value"]), "retail_value": float(row["retail_value"]),
        "low": int(row["low"]), "out_of_stock": int(row["out_of_stock"]),
        "units_in_7d": int(moves["units_in"]), "units_out_7d": int(moves["units_out"]),
    })


@bp.get("/stock")
def stock_levels():
    page, per_page = page_args(12, 200)
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        where.append("(p.name LIKE %s ESCAPE '!' OR c.name LIKE %s ESCAPE '!')")
        params += [like(q[:80])] * 2
    flt = request.args.get("filter", "all")
    if flt == "low":
        where.append("p.is_active = 1 AND p.stock > 0 AND p.stock <= p.reorder_level")
    elif flt == "out":
        where.append("p.is_active = 1 AND p.stock <= 0")
    elif flt == "ok":
        where.append("p.stock > p.reorder_level")
    clause = " AND ".join(where)
    since = fmt_d(today() - timedelta(days=30))
    base = ("FROM products p JOIN categories c ON c.id = p.category_id LEFT JOIN "
            "(SELECT product_id, SUM(quantity) AS sold FROM sales_history WHERE sale_date >= %s GROUP BY product_id) v "
            "ON v.product_id = p.id WHERE ")
    total = int(db.scalar("SELECT COUNT(*) " + base + clause, [since] + params))
    order = "p.stock ASC, p.name ASC" if flt in ("low", "out") else "p.name ASC"
    rows = db.query(
        "SELECT p.id, p.name, c.name AS category, p.stock, p.reorder_level, p.price, p.cost_price, p.is_active, "
        "COALESCE(v.sold, 0) AS sold_30d " + base + clause + f" ORDER BY {order} LIMIT %s OFFSET %s",
        [since] + params + [per_page, (page - 1) * per_page])
    for r in rows:
        r["status"] = _status(r)
        r["stock_value"] = round(r["stock"] * float(r["cost_price"]), 2)
        daily = float(r["sold_30d"]) / 30.0
        r["days_left"] = round(r["stock"] / daily, 1) if daily > 0 and r["stock"] > 0 else None
        # suggestion: enough for the next 30 days at the recent sales rate, plus the safety level
        need = math.ceil(daily * 30) + r["reorder_level"] - r["stock"]
        r["suggested_reorder"] = max(0, need) if r["status"] in ("Low Stock", "Out of Stock") else 0
        r["price"], r["cost_price"] = float(r["price"]), float(r["cost_price"])
    return jsonify(paged(rows, total, page, per_page))


@bp.post("/<int:product_id>/adjust")
def adjust(product_id):
    p = db.query("SELECT id, name, stock FROM products WHERE id = %s", (product_id,), one=True)
    if not p:
        raise ApiError("Product not found.", 404)
    data = json_body()
    mode = choice(data.get("mode"), ["add", "remove", "set"], "Adjustment type")
    qty = to_int(data.get("quantity"), "Quantity", 0 if mode == "set" else 1, 10_000_000)
    reason = clean_text(data.get("reason"), "Reason", 120, required=False) or "Manual stock update"
    if mode == "add":
        new_stock = p["stock"] + qty
    elif mode == "remove":
        if qty > p["stock"]:
            raise ApiError(f"Cannot remove {qty} - only {p['stock']} in stock.", field="Quantity")
        new_stock = p["stock"] - qty
    else:
        new_stock = qty
    change = new_stock - p["stock"]
    if change == 0:
        raise ApiError("Stock is already at that level - nothing to change.", field="Quantity")
    with db.transaction():
        db.execute("UPDATE products SET stock = %s WHERE id = %s", (new_stock, product_id))
        db.execute("INSERT INTO inventory (product_id, order_id, change_qty, stock_after, reason, created_at) "
                   "VALUES (%s, NULL, %s, %s, %s, %s)", (product_id, change, new_stock, reason, fmt_dt(now())))
        log_activity("stock", "product", product_id, f"Stock of {p['name']}: {p['stock']} -> {new_stock} ({reason})")
    sync_notifications()
    return jsonify({"ok": True, "stock": new_stock, "message": f"Stock of {p['name']} is now {new_stock}."})


@bp.get("/history")
def history():
    page, per_page = page_args(15, 100)
    where, params = ["1=1"], []
    if request.args.get("product_id"):
        where.append("i.product_id = %s")
        params.append(to_int(request.args["product_id"], "Product"))
    lo, hi = bounds(parse_date(request.args.get("start"), "Start date"), parse_date(request.args.get("end"), "End date"))
    if lo:
        where.append("i.created_at >= %s")
        params.append(lo)
    if hi:
        where.append("i.created_at < %s")
        params.append(hi)
    clause = " AND ".join(where)
    total = int(db.scalar("SELECT COUNT(*) FROM inventory i WHERE " + clause, params))
    rows = db.query(
        "SELECT i.id, i.product_id, p.name AS product_name, i.order_id, o.order_number, i.change_qty, i.stock_after, "
        "i.reason, i.created_at FROM inventory i JOIN products p ON p.id = i.product_id "
        "LEFT JOIN orders o ON o.id = i.order_id WHERE " + clause +
        " ORDER BY i.created_at DESC, i.id DESC LIMIT %s OFFSET %s", params + [per_page, (page - 1) * per_page])
    return jsonify(paged(rows, total, page, per_page))
