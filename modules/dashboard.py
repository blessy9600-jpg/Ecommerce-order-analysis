"""Module 1 - Admin dashboard API (every number comes from the database)."""
from datetime import timedelta

from flask import Blueprint, g, jsonify, request

import db
from utils.data import lines_df, orders_df, timeseries, monthly_revenue, range_clause
from utils.helpers import inr, pct_change, prev_period, resolve_range, today

bp = Blueprint("dashboard", __name__, url_prefix="/api")

OPEN = "('Order Placed','Processing','Shipped','Out for Delivery')"


def kpis(start, end):
    clause, params = range_clause("order_date", start, end)
    row = db.query(
        "SELECT COUNT(*) AS total_orders, "
        "COALESCE(SUM(CASE WHEN status <> 'Cancelled' THEN total_amount ELSE 0 END), 0) AS revenue, "
        f"COALESCE(SUM(CASE WHEN status IN {OPEN} THEN 1 ELSE 0 END), 0) AS pending, "
        "COALESCE(SUM(CASE WHEN status = 'Delivered' THEN 1 ELSE 0 END), 0) AS completed, "
        "COALESCE(SUM(CASE WHEN status = 'Cancelled' THEN 1 ELSE 0 END), 0) AS cancelled "
        "FROM orders WHERE 1=1" + clause, params, one=True)
    return {k: (float(v) if k == "revenue" else int(v)) for k, v in row.items()}


@bp.get("/dashboard")
def dashboard():
    start, end = resolve_range(request.args, g.admin["default_range"])
    cur = kpis(start, end)
    prev = None
    if start:
        ps, pe = prev_period(start, end)
        prev = kpis(ps, pe)

    low = int(db.scalar("SELECT COUNT(*) FROM products WHERE is_active = 1 AND stock > 0 AND stock <= reorder_level"))
    out = int(db.scalar("SELECT COUNT(*) FROM products WHERE is_active = 1 AND stock <= 0"))
    cards = {
        "total_orders": cur["total_orders"],
        "total_revenue": cur["revenue"],
        "total_customers": int(db.scalar("SELECT COUNT(*) FROM customers")),
        "total_products": int(db.scalar("SELECT COUNT(*) FROM products")),
        "active_products": int(db.scalar("SELECT COUNT(*) FROM products WHERE is_active = 1")),
        "pending_orders": cur["pending"],
        "completed_orders": cur["completed"],
        "cancelled_orders": cur["cancelled"],
        "low_stock": low,
        "out_of_stock": out,
        "orders_change": pct_change(cur["total_orders"], prev["total_orders"]) if prev else None,
        "revenue_change": pct_change(cur["revenue"], prev["revenue"]) if prev else None,
    }

    # status distribution
    clause, params = range_clause("order_date", start, end)
    dist = db.query("SELECT status, COUNT(*) AS count FROM orders WHERE 1=1" + clause + " GROUP BY status", params)
    order_of = ["Order Placed", "Processing", "Shipped", "Out for Delivery", "Delivered", "Cancelled"]
    dist.sort(key=lambda r: order_of.index(r["status"]) if r["status"] in order_of else 99)

    # top products
    clause, params = range_clause("sh.sale_date", start, end)
    top = db.query(
        "SELECT p.id, p.name, SUM(sh.quantity) AS units, SUM(sh.revenue) AS revenue FROM sales_history sh "
        "JOIN products p ON p.id = sh.product_id WHERE 1=1" + clause +
        " GROUP BY p.id, p.name ORDER BY units DESC, revenue DESC LIMIT 5", params)
    for r in top:
        r["units"], r["revenue"] = int(r["units"]), float(r["revenue"])

    # recent orders
    recent = db.query(
        "SELECT o.id, o.order_number, c.name AS customer_name, o.order_date, o.status, o.total_amount "
        "FROM orders o JOIN customers c ON c.id = o.customer_id "
        "ORDER BY o.order_date DESC, o.id DESC LIMIT %s", (int(g.admin["recent_orders_count"]),))

    # sales charts (daily / weekly / monthly) inside the selected range
    odf = orders_df(start, end)
    daily_start = max(start, end - timedelta(days=29)) if start else end - timedelta(days=29)
    daily = timeseries(orders_df(daily_start, end), "daily", daily_start, end)
    series = {
        "daily": daily,
        "weekly": timeseries(odf, "weekly", start, end),
        "monthly": timeseries(odf, "monthly", start, end),
    }

    # revenue growth (month over month, last 12 months, independent of the range filter)
    growth = monthly_revenue(12)
    for i, m in enumerate(growth):
        m["growth"] = pct_change(m["revenue"], growth[i - 1]["revenue"]) if i else None

    # sales performance overview
    ldf = lines_df(start, end)
    profit = float(ldf["profit"].sum()) if not ldf.empty else 0.0
    delivered = odf[odf["status"] == "Delivered"]
    on_time = None
    if len(delivered):
        ok = (delivered["delivered_date"] <= delivered["expected_delivery"]).sum()
        on_time = round(float(ok) / len(delivered) * 100, 1)
    per_cust = odf.groupby("customer_id")["id"].count() if not odf.empty else None
    repeat_rate = round(float((per_cust >= 2).sum()) / len(per_cust) * 100, 1) if per_cust is not None and len(per_cust) else None
    n_real = len(odf)
    performance = {
        "avg_order_value": round(cur["revenue"] / n_real, 2) if n_real else 0,
        "gross_profit": round(profit, 2),
        "profit_margin": round(profit / cur["revenue"] * 100, 1) if cur["revenue"] else None,
        "fulfilment_rate": round(cur["completed"] / cur["total_orders"] * 100, 1) if cur["total_orders"] else None,
        "cancellation_rate": round(cur["cancelled"] / cur["total_orders"] * 100, 1) if cur["total_orders"] else None,
        "on_time_rate": on_time,
        "repeat_rate": repeat_rate,
        "units_sold": int(ldf["quantity"].sum()) if not ldf.empty else 0,
    }

    activity = db.query("SELECT id, action, entity, description, created_at FROM activity_log "
                        "ORDER BY created_at DESC, id DESC LIMIT 8")
    t = today().strftime("%Y-%m-%d")
    delayed = int(db.scalar(f"SELECT COUNT(*) FROM orders WHERE status IN {OPEN} AND expected_delivery < %s", (t,)))

    return jsonify({
        "range": {"start": start.isoformat() if start else None, "end": end.isoformat()},
        "has_data": int(db.scalar("SELECT COUNT(*) FROM orders")) > 0,
        "cards": cards,
        "status_distribution": dist,
        "top_products": top,
        "recent_orders": recent,
        "series": series,
        "growth": growth,
        "performance": performance,
        "summary": business_summary(cards, performance, top, delayed, prev is not None),
        "activity": activity,
        "delayed_orders": delayed,
    })


def business_summary(cards, perf, top, delayed, has_prev):
    """Plain-English business performance summary built only from the numbers above."""
    lines = []
    if cards["total_orders"] == 0:
        return ["No orders were placed in the selected period."]
    lines.append(f"{cards['total_orders']} orders generated {inr(cards['total_revenue'])} in revenue "
                 f"(average order value {inr(perf['avg_order_value'])}).")
    if has_prev and cards["revenue_change"] is not None:
        direction = "up" if cards["revenue_change"] >= 0 else "down"
        lines.append(f"Revenue is {direction} {abs(cards['revenue_change'])}% compared with the previous period.")
    if perf["profit_margin"] is not None:
        lines.append(f"Gross profit is {inr(perf['gross_profit'])} ({perf['profit_margin']}% margin).")
    if top:
        lines.append(f"Best seller: {top[0]['name']} ({top[0]['units']} units).")
    if perf["cancellation_rate"] is not None and perf["cancellation_rate"] >= 10:
        lines.append(f"Cancellation rate is {perf['cancellation_rate']}% - worth investigating.")
    if delayed:
        lines.append(f"{delayed} open order{'s are' if delayed != 1 else ' is'} past the expected delivery date.")
    if cards["low_stock"] or cards["out_of_stock"]:
        lines.append(f"{cards['low_stock']} product(s) are low on stock and {cards['out_of_stock']} are out of stock.")
    return lines
