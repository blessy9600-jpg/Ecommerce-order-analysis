"""Modules 2 & 5 - Order management and order tracking.

All stock changes, payments, tracking events and sales_history rows are kept
consistent inside one database transaction (see _save_order).
"""
import random
from datetime import timedelta

from flask import Blueprint, current_app, jsonify, request

import db
from modules.system import log_activity, notify_new_order, sync_notifications
from utils.helpers import (ApiError, OPEN_STATUSES, ORDER_STATUSES, PAYMENT_METHODS, PAYMENT_STATUSES,
                           PROGRESS_STEPS, as_date, as_dt, choice, clean_text, fmt_d, fmt_dt, json_body,
                           like, now, page_args, paged, parse_date, parse_datetime, to_int, today, bounds)

bp = Blueprint("orders", __name__, url_prefix="/api")

SORTS = {"date": "o.order_date", "total": "o.total_amount", "id": "o.id", "customer": "c.name",
         "status": "o.status", "expected": "o.expected_delivery"}


# ------------------------------------------------------------------ helpers
def _is_delayed(status, expected):
    exp = as_date(expected)
    return bool(status in OPEN_STATUSES and exp and exp < today())


def _decorate(row):
    row["delayed"] = _is_delayed(row["status"], row["expected_delivery"])
    exp = as_date(row["expected_delivery"])
    row["days_overdue"] = (today() - exp).days if row["delayed"] else 0
    return row


def _new_tracking_id():
    while True:
        tid = f"TRK{random.randint(10**8, 10**9 - 1)}"
        if not db.query("SELECT id FROM orders WHERE tracking_id = %s", (tid,), one=True):
            return tid


def _items(order_id):
    rows = db.query(
        "SELECT oi.id, oi.product_id, p.name AS product_name, p.image, oi.quantity, oi.unit_price "
        "FROM order_items oi JOIN products p ON p.id = oi.product_id WHERE oi.order_id = %s ORDER BY oi.id",
        (order_id,))
    for r in rows:
        r["line_total"] = round(float(r["quantity"]) * float(r["unit_price"]), 2)
    return rows


def rebuild_sales_history(order_id):
    """sales_history mirrors every non-cancelled order line (used for revenue & profit analysis)."""
    db.execute("DELETE FROM sales_history WHERE order_id = %s", (order_id,))
    order = db.query("SELECT status, order_date FROM orders WHERE id = %s", (order_id,), one=True)
    if not order or order["status"] == "Cancelled":
        return
    for it in db.query("SELECT oi.product_id, oi.quantity, oi.unit_price, p.cost_price FROM order_items oi "
                       "JOIN products p ON p.id = oi.product_id WHERE oi.order_id = %s", (order_id,)):
        revenue = round(it["quantity"] * float(it["unit_price"]), 2)
        profit = round(it["quantity"] * (float(it["unit_price"]) - float(it["cost_price"])), 2)
        db.execute("INSERT INTO sales_history (order_id, product_id, sale_date, quantity, revenue, profit) "
                   "VALUES (%s, %s, %s, %s, %s, %s)",
                   (order_id, it["product_id"], fmt_dt(as_dt(order["order_date"])), it["quantity"], revenue, profit))


def _payment_status(status, method, requested, previous=None):
    """Keep payment status sensible when the order status changes."""
    if status == "Cancelled":
        return "Refunded" if requested in ("Paid", "Refunded") else "Cancelled"
    if requested in ("Cancelled", "Refunded") and previous == "Cancelled":
        return "Pending" if method == "Cash on Delivery" else "Paid"
    if status == "Delivered" and method == "Cash on Delivery" and requested == "Pending":
        return "Paid"
    return requested


# ------------------------------------------------------------------ list / detail
@bp.get("/orders/form-data")
def form_data():
    customers = db.query("SELECT id, name, email, address FROM customers ORDER BY name")
    products = db.query("SELECT p.id, p.name, p.price, p.stock, c.name AS category FROM products p "
                        "JOIN categories c ON c.id = p.category_id WHERE p.is_active = 1 ORDER BY p.name")
    return jsonify({"customers": customers, "products": products, "statuses": ORDER_STATUSES,
                    "payment_methods": PAYMENT_METHODS, "payment_statuses": PAYMENT_STATUSES,
                    "default_shipping_days": current_app.config["DEFAULT_SHIPPING_DAYS"]})


@bp.get("/orders")
def list_orders():
    page, per_page = page_args(10)
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        term = like(q[:80])
        where.append("(o.order_number LIKE %s ESCAPE '!' OR o.tracking_id LIKE %s ESCAPE '!' "
                     "OR c.name LIKE %s ESCAPE '!' OR c.email LIKE %s ESCAPE '!')")
        params += [term] * 4
    status = request.args.get("status")
    if status:
        if status == "open":
            where.append("o.status IN ('Order Placed','Processing','Shipped','Out for Delivery')")
        else:
            where.append("o.status = %s")
            params.append(choice(status, ORDER_STATUSES, "Status"))
    lo, hi = bounds(parse_date(request.args.get("start"), "Start date"), parse_date(request.args.get("end"), "End date"))
    if lo:
        where.append("o.order_date >= %s")
        params.append(lo)
    if hi:
        where.append("o.order_date < %s")
        params.append(hi)
    if request.args.get("customer_id"):
        where.append("o.customer_id = %s")
        params.append(to_int(request.args["customer_id"], "Customer"))
    sort = SORTS.get(request.args.get("sort", "date"), "o.order_date")
    direction = "ASC" if request.args.get("dir") == "asc" else "DESC"

    base = " FROM orders o JOIN customers c ON c.id = o.customer_id LEFT JOIN payments pay ON pay.order_id = o.id WHERE "
    clause = " AND ".join(where)
    total = int(db.scalar("SELECT COUNT(*)" + base + clause, params))
    rows = db.query(
        "SELECT o.id, o.order_number, o.order_date, o.status, o.total_amount, o.expected_delivery, "
        "o.delivered_date, o.tracking_id, c.id AS customer_id, c.name AS customer_name, c.email AS customer_email, "
        "pay.method AS payment_method, pay.status AS payment_status, "
        "(SELECT COALESCE(SUM(quantity), 0) FROM order_items WHERE order_id = o.id) AS item_count"
        + base + clause + f" ORDER BY {sort} {direction}, o.id DESC LIMIT %s OFFSET %s",
        params + [per_page, (page - 1) * per_page])
    return jsonify(paged([_decorate(r) for r in rows], total, page, per_page))


def _detail(order_id):
    o = db.query(
        "SELECT o.*, c.name AS customer_name, c.email AS customer_email, c.phone AS customer_phone, "
        "c.address AS customer_address, c.city AS customer_city FROM orders o "
        "JOIN customers c ON c.id = o.customer_id WHERE o.id = %s", (order_id,), one=True)
    if not o:
        raise ApiError("Order not found.", 404)
    o = _decorate(o)
    o["items"] = _items(order_id)
    o["item_count"] = sum(i["quantity"] for i in o["items"])
    o["payment"] = db.query("SELECT method, amount, status, paid_at FROM payments WHERE order_id = %s",
                            (order_id,), one=True)
    o["tracking"] = db.query("SELECT status, note, updated_at FROM delivery_tracking WHERE order_id = %s "
                             "ORDER BY updated_at, id", (order_id,))
    return o


@bp.get("/orders/<int:order_id>")
def get_order(order_id):
    return jsonify(_detail(order_id))


# ------------------------------------------------------------------ validation + save
def _validate(data):
    customer_id = to_int(data.get("customer_id"), "Customer", 1)
    customer = db.query("SELECT id, address FROM customers WHERE id = %s", (customer_id,), one=True)
    if not customer:
        raise ApiError("Selected customer does not exist.", field="Customer")
    order_dt = parse_datetime(data.get("order_date"), "Order date", required=True)
    if order_dt > now() + timedelta(minutes=5):
        raise ApiError("Order date cannot be in the future.", field="Order date")
    expected = parse_date(data.get("expected_delivery"), "Expected delivery", required=True)
    if expected < order_dt.date():
        raise ApiError("Expected delivery cannot be before the order date.", field="Expected delivery")
    status = choice(data.get("status") or "Order Placed", ORDER_STATUSES, "Status")
    method = choice(data.get("payment_method") or "UPI", PAYMENT_METHODS, "Payment method")
    pstatus = choice(data.get("payment_status") or ("Pending" if method == "Cash on Delivery" else "Paid"),
                     PAYMENT_STATUSES, "Payment status")
    address = clean_text(data.get("shipping_address") or customer["address"], "Shipping address", 255, required=False)
    notes = clean_text(data.get("notes"), "Notes", 500, required=False)

    raw_items = data.get("items")
    if not isinstance(raw_items, list) or not raw_items:
        raise ApiError("Add at least one product to the order.", field="Items")
    items = {}
    for it in raw_items:
        if not isinstance(it, dict):
            raise ApiError("Invalid order item.")
        pid = to_int(it.get("product_id"), "Product", 1)
        qty = to_int(it.get("quantity"), "Quantity", 1, 1000)
        items[pid] = items.get(pid, 0) + qty            # merge duplicate lines
    delivered = parse_date(data.get("delivered_date"), "Delivered date") if status == "Delivered" else None
    if delivered and delivered < order_dt.date():
        raise ApiError("Delivered date cannot be before the order date.", field="Delivered date")
    return dict(customer_id=customer_id, order_dt=order_dt, expected=expected, status=status, method=method,
                pstatus=pstatus, address=address, notes=notes, items=items, delivered=delivered)


def _save_order(order_id, data):
    existing, old_items, old_prices, old_active = None, {}, {}, False
    if order_id:
        existing = db.query("SELECT * FROM orders WHERE id = %s", (order_id,), one=True)
        if not existing:
            raise ApiError("Order not found.", 404)
        for it in db.query("SELECT product_id, quantity, unit_price FROM order_items WHERE order_id = %s", (order_id,)):
            old_items[it["product_id"]] = it["quantity"]
            old_prices[it["product_id"]] = float(it["unit_price"])
        old_active = existing["status"] != "Cancelled"
        pay = db.query("SELECT method, status FROM payments WHERE order_id = %s", (order_id,), one=True) or {}
        merged = {
            "customer_id": existing["customer_id"], "order_date": fmt_dt(as_dt(existing["order_date"])),
            "expected_delivery": fmt_d(as_date(existing["expected_delivery"])), "status": existing["status"],
            "payment_method": pay.get("method"), "payment_status": pay.get("status"),
            "shipping_address": existing["shipping_address"], "notes": existing["notes"],
            "delivered_date": fmt_d(as_date(existing["delivered_date"])) if existing["delivered_date"] else None,
            "items": [{"product_id": p, "quantity": q} for p, q in old_items.items()],
        }
        merged.update({k: v for k, v in data.items() if k != "status_note"})
        data_full = merged
    else:
        data_full = data
    v = _validate(data_full)
    new_active = v["status"] != "Cancelled"

    products = {}
    for pid in v["items"]:
        p = db.query("SELECT id, name, price, stock, is_active FROM products WHERE id = %s", (pid,), one=True)
        if not p:
            raise ApiError("One of the selected products no longer exists.", field="Items")
        products[pid] = p
        if pid not in old_items and not p["is_active"]:
            raise ApiError(f"'{p['name']}' is inactive and cannot be ordered.", field="Items")
        if new_active:
            needed = v["items"][pid] - (old_items.get(pid, 0) if old_active else 0)
            if needed > p["stock"]:
                raise ApiError(f"Only {p['stock']} unit(s) of '{p['name']}' available in stock.", field="Items")

    pstatus = _payment_status(v["status"], v["method"], v["pstatus"],
                              previous="Cancelled" if existing and not old_active else None)
    status_changed = bool(existing and existing["status"] != v["status"])

    with db.transaction():
        if existing:
            delivered = None
            if v["status"] == "Delivered":
                delivered = v["delivered"] or as_date(existing["delivered_date"]) or today()
            db.execute(
                "UPDATE orders SET customer_id=%s, order_date=%s, status=%s, expected_delivery=%s, delivered_date=%s, "
                "shipping_address=%s, notes=%s WHERE id=%s",
                (v["customer_id"], fmt_dt(v["order_dt"]), v["status"], fmt_d(v["expected"]),
                 fmt_d(delivered) if delivered else None, v["address"], v["notes"], order_id))
            db.execute("DELETE FROM order_items WHERE order_id = %s", (order_id,))
            order_no = existing["order_number"]
        else:
            delivered = (v["delivered"] or today()) if v["status"] == "Delivered" else None
            order_id, _ = db.execute(
                "INSERT INTO orders (order_number, customer_id, order_date, status, total_amount, tracking_id, "
                "expected_delivery, delivered_date, shipping_address, notes) VALUES (%s,%s,%s,%s,0,%s,%s,%s,%s,%s)",
                (f"TMP{random.randint(10**8, 10**9)}", v["customer_id"], fmt_dt(v["order_dt"]), v["status"],
                 _new_tracking_id(), fmt_d(v["expected"]), fmt_d(delivered) if delivered else None,
                 v["address"], v["notes"]))
            order_no = f"ORD-{1000 + order_id}"
            db.execute("UPDATE orders SET order_number = %s WHERE id = %s", (order_no, order_id))

        total = 0.0
        for pid, qty in v["items"].items():
            price = old_prices.get(pid, float(products[pid]["price"]))   # keep the original price for old lines
            total += qty * price
            db.execute("INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES (%s,%s,%s,%s)",
                       (order_id, pid, qty, price))
        total = round(total, 2)
        db.execute("UPDATE orders SET total_amount = %s WHERE id = %s", (total, order_id))

        # ---- inventory: apply only the net change per product
        if not existing:
            reason = f"Order {order_no} placed"
        elif old_active and not new_active:
            reason = f"Order {order_no} cancelled - stock restored"
        elif not old_active and new_active:
            reason = f"Order {order_no} reactivated"
        else:
            reason = f"Order {order_no} edited"
        for pid in set(v["items"]) | set(old_items):
            before = old_items.get(pid, 0) if old_active else 0
            after = v["items"].get(pid, 0) if new_active else 0
            delta = after - before
            if delta:
                db.execute("UPDATE products SET stock = stock - %s WHERE id = %s", (delta, pid))
                stock_after = int(db.scalar("SELECT stock FROM products WHERE id = %s", (pid,)))
                db.execute("INSERT INTO inventory (product_id, order_id, change_qty, stock_after, reason, created_at) "
                           "VALUES (%s,%s,%s,%s,%s,%s)", (pid, order_id, -delta, stock_after, reason, fmt_dt(now())))

        # ---- payment
        paid_at = fmt_dt(now()) if pstatus in ("Paid", "Refunded") else None
        pay_row = db.query("SELECT id, paid_at FROM payments WHERE order_id = %s", (order_id,), one=True)
        if pay_row:
            db.execute("UPDATE payments SET method=%s, amount=%s, status=%s, paid_at=%s WHERE id=%s",
                       (v["method"], total, pstatus, fmt_dt(as_dt(pay_row["paid_at"])) if pay_row["paid_at"] and paid_at else paid_at,
                        pay_row["id"]))
        else:
            db.execute("INSERT INTO payments (order_id, method, amount, status, paid_at) VALUES (%s,%s,%s,%s,%s)",
                       (order_id, v["method"], total, pstatus, paid_at))

        # ---- tracking timeline
        stamp = fmt_dt(max(now(), v["order_dt"]))
        if not existing:
            steps = ["Order Placed", "Cancelled"] if v["status"] == "Cancelled" else \
                PROGRESS_STEPS[:PROGRESS_STEPS.index(v["status"]) + 1]
            for s in steps:
                note = "Order created by admin" if s == "Order Placed" else f"Status set to {s}"
                db.execute("INSERT INTO delivery_tracking (order_id, status, note, updated_at) VALUES (%s,%s,%s,%s)",
                           (order_id, s, note, fmt_dt(v["order_dt"]) if s == "Order Placed" else stamp))
        elif status_changed:
            note = clean_text(data.get("status_note"), "Note", 255, required=False) or \
                f"Status changed from {existing['status']} to {v['status']}"
            db.execute("INSERT INTO delivery_tracking (order_id, status, note, updated_at) VALUES (%s,%s,%s,%s)",
                       (order_id, v["status"], note, stamp))

        rebuild_sales_history(order_id)
        if not existing:
            notify_new_order(order_id, order_no)
        log_activity("create" if not existing else "update", "order", order_id,
                     f"{'Created' if not existing else 'Updated'} order {order_no}"
                     + (f" ({existing['status']} -> {v['status']})" if status_changed else ""))
    sync_notifications()
    return order_id


@bp.post("/orders")
def create_order():
    order_id = _save_order(None, json_body())
    return jsonify({"ok": True, "id": order_id, "message": "Order created successfully."}), 201


@bp.put("/orders/<int:order_id>")
def update_order(order_id):
    _save_order(order_id, json_body())
    return jsonify({"ok": True, "message": "Order updated successfully."})


@bp.delete("/orders/<int:order_id>")
def delete_order(order_id):
    order = db.query("SELECT id, order_number, status FROM orders WHERE id = %s", (order_id,), one=True)
    if not order:
        raise ApiError("Order not found.", 404)
    with db.transaction():
        if order["status"] != "Cancelled":                       # give the stock back
            for it in db.query("SELECT product_id, quantity FROM order_items WHERE order_id = %s", (order_id,)):
                db.execute("UPDATE products SET stock = stock + %s WHERE id = %s", (it["quantity"], it["product_id"]))
                stock_after = int(db.scalar("SELECT stock FROM products WHERE id = %s", (it["product_id"],)))
                db.execute("INSERT INTO inventory (product_id, order_id, change_qty, stock_after, reason, created_at) "
                           "VALUES (%s,NULL,%s,%s,%s,%s)",
                           (it["product_id"], it["quantity"], stock_after,
                            f"Order {order['order_number']} deleted - stock restored", fmt_dt(now())))
        db.execute("DELETE FROM notifications WHERE ref_key = %s", (f"new:{order_id}",))
        db.execute("DELETE FROM orders WHERE id = %s", (order_id,))      # cascades to items/payments/tracking/sales
        log_activity("delete", "order", order_id, f"Deleted order {order['order_number']}")
    sync_notifications()
    return jsonify({"ok": True, "message": f"Order {order['order_number']} deleted."})


# ------------------------------------------------------------------ tracking (Module 5)
@bp.get("/tracking/orders")
def tracking_list():
    view = request.args.get("view", "all")
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        term = like(q[:80])
        where.append("(o.order_number LIKE %s ESCAPE '!' OR o.tracking_id LIKE %s ESCAPE '!' OR c.name LIKE %s ESCAPE '!')")
        params += [term] * 3
    if view == "open" or view == "delayed":
        where.append("o.status IN ('Order Placed','Processing','Shipped','Out for Delivery')")
    elif view == "delivered":
        where.append("o.status = 'Delivered'")
    elif view == "cancelled":
        where.append("o.status = 'Cancelled'")
    if view == "delayed":
        where.append("o.expected_delivery < %s")
        params.append(fmt_d(today()))
    rows = db.query(
        "SELECT o.id, o.order_number, o.tracking_id, o.status, o.expected_delivery, o.delivered_date, "
        "c.name AS customer_name FROM orders o JOIN customers c ON c.id = o.customer_id WHERE "
        + " AND ".join(where) + " ORDER BY CASE WHEN o.status IN ('Delivered','Cancelled') THEN 1 ELSE 0 END, "
        "o.expected_delivery ASC, o.id DESC LIMIT 60", params)
    open_count = int(db.scalar("SELECT COUNT(*) FROM orders WHERE status IN ('Order Placed','Processing','Shipped','Out for Delivery')"))
    delayed_count = int(db.scalar("SELECT COUNT(*) FROM orders WHERE status IN ('Order Placed','Processing','Shipped','Out for Delivery') "
                                  "AND expected_delivery < %s", (fmt_d(today()),)))
    return jsonify({"items": [_decorate(r) for r in rows], "open": open_count, "delayed": delayed_count})


@bp.get("/tracking/<int:order_id>")
def tracking_detail(order_id):
    o = _detail(order_id)
    last_time = {}
    for ev in o["tracking"]:
        last_time[ev["status"]] = ev["updated_at"]
    cancelled = o["status"] == "Cancelled"
    current_idx = PROGRESS_STEPS.index(o["status"]) if not cancelled else None
    steps = []
    for i, name in enumerate(PROGRESS_STEPS):
        done = (current_idx is not None and i <= current_idx)
        steps.append({"name": name, "done": done, "current": current_idx == i, "time": last_time.get(name) if done else None})
    exp = as_date(o["expected_delivery"])
    eta = {"expected": fmt_d(exp)}
    if o["status"] == "Delivered":
        dd = as_date(o["delivered_date"])
        diff = (dd - exp).days if dd else 0
        eta.update(state="late" if diff > 0 else "on_time", delivered=fmt_d(dd) if dd else None, diff_days=diff)
    elif cancelled:
        eta.update(state="cancelled")
    else:
        left = (exp - today()).days
        warn = current_app.config["DELAY_WARNING_DAYS"]
        eta.update(state="delayed" if left < 0 else "due_soon" if left <= warn else "on_track", days_left=left)
    return jsonify({
        "id": o["id"], "order_number": o["order_number"], "tracking_id": o["tracking_id"], "status": o["status"],
        "customer_name": o["customer_name"], "customer_city": o["customer_city"], "shipping_address": o["shipping_address"],
        "order_date": o["order_date"], "total_amount": o["total_amount"], "items": o["items"],
        "steps": steps, "cancelled": cancelled, "eta": eta, "events": list(reversed(o["tracking"])),
        "next_status": PROGRESS_STEPS[current_idx + 1] if current_idx is not None and current_idx < 4 else None,
    })


@bp.post("/tracking/<int:order_id>/update")
def tracking_update(order_id):
    data = json_body()
    note = clean_text(data.get("note"), "Note", 255, required=False)
    status = data.get("status")
    order = db.query("SELECT status FROM orders WHERE id = %s", (order_id,), one=True)
    if not order:
        raise ApiError("Order not found.", 404)
    if not status and not note:
        raise ApiError("Choose a new status or write a delivery update.")
    if status and status != order["status"]:
        choice(status, ORDER_STATUSES, "Status")
        _save_order(order_id, {"status": status, "status_note": note})
        return jsonify({"ok": True, "message": f"Status updated to {status}."})
    db.execute("INSERT INTO delivery_tracking (order_id, status, note, updated_at) VALUES (%s,%s,%s,%s)",
               (order_id, order["status"], note, fmt_dt(now())))
    log_activity("update", "order", order_id, "Added a delivery update")
    return jsonify({"ok": True, "message": "Delivery update added."})
