"""Module 14 - Report generation (preview + PDF / Excel download) from real database data."""
from datetime import datetime

import pandas as pd
from flask import Blueprint, jsonify, request, send_file

import db
from modules.customers import tier_of
from modules.system import log_activity
from utils.data import lines_df, orders_df, timeseries
from utils.helpers import ApiError, as_date, choice, fmt_d, inr, pct_change, parse_date, today
from utils.report_generator import build_pdf, build_xlsx

bp = Blueprint("reports", __name__)

TYPES = {
    "sales": "Sales Report",
    "orders": "Order Report",
    "customers": "Customer Report",
    "products": "Product Performance Report",
    "inventory": "Inventory Report",
    "monthly": "Monthly Revenue Report",
}
DESCRIPTIONS = {
    "sales": "Day-by-day revenue, orders, units and profit.",
    "orders": "Every order with customer, status, payment and delivery dates.",
    "customers": "Spending, order counts and loyalty tier per customer.",
    "products": "Units, revenue, profit and margin per product.",
    "inventory": "Current stock, stock value, status and sales in the period.",
    "monthly": "Revenue, orders, profit and month-over-month growth.",
}


def col(key, label, ctype="text", total=False):
    return {"key": key, "label": label, "type": ctype, "sum": total}


def _period_text(start, end):
    if not start:
        return f"All dates up to {end:%d %b %Y}"
    return f"{start:%d %b %Y} to {end:%d %b %Y}"


def _range():
    start = parse_date(request.args.get("start"), "Start date")
    end = parse_date(request.args.get("end"), "End date")
    if start and not end:
        end = today()
    if end and not start:
        raise ApiError("Please choose a start date as well.")
    if start and start > end:
        raise ApiError("Start date must be before end date.")
    return start, (end or today())


# ------------------------------------------------------------------ builders
def sales_report(start, end):
    odf, ldf = orders_df(start, end), lines_df(start, end)
    rows = []
    if not odf.empty:
        d = odf.assign(day=odf["order_date"].dt.date).groupby("day").agg(orders=("id", "count"), revenue=("total_amount", "sum"))
        l = ldf.assign(day=ldf["sale_date"].dt.date).groupby("day").agg(units=("quantity", "sum"), profit=("profit", "sum"))
        d = d.join(l, how="left").fillna(0)
        for day, r in d.iterrows():
            rows.append([day.strftime("%Y-%m-%d"), int(r["orders"]), int(r["units"]), float(r["revenue"]),
                         float(r["profit"]), float(r["revenue"] / r["orders"]) if r["orders"] else 0])
    rev = sum(r[3] for r in rows)
    orders = sum(r[1] for r in rows)
    best = max(rows, key=lambda r: r[3]) if rows else None
    return {
        "columns": [col("date", "Date", "date"), col("orders", "Orders", "int", True), col("units", "Units Sold", "int", True),
                    col("revenue", "Revenue", "money", True), col("profit", "Gross Profit", "money", True), col("aov", "Avg Order Value", "money")],
        "rows": rows,
        "summary": [("Total revenue", inr(rev)), ("Orders", str(orders)), ("Average order value", inr(rev / orders) if orders else "-"),
                    ("Gross profit", inr(sum(r[4] for r in rows))), ("Units sold", str(sum(r[2] for r in rows))),
                    ("Best day", f"{best[0]} ({inr(best[3])})" if best else "-")],
    }


def orders_report(start, end):
    clause, params = "", []
    from utils.data import range_clause
    clause, params = range_clause("o.order_date", start, end)
    data = db.query(
        "SELECT o.order_number, o.order_date, c.name AS customer, o.status, "
        "(SELECT COALESCE(SUM(quantity), 0) FROM order_items WHERE order_id = o.id) AS items, "
        "pay.method, pay.status AS pay_status, o.expected_delivery, o.delivered_date, o.total_amount "
        "FROM orders o JOIN customers c ON c.id = o.customer_id LEFT JOIN payments pay ON pay.order_id = o.id "
        "WHERE 1=1" + clause + " ORDER BY o.order_date DESC, o.id DESC", params)
    rows = [[r["order_number"], str(r["order_date"])[:16], r["customer"], r["status"], int(r["items"]), r["method"] or "-",
             r["pay_status"] or "-", str(r["expected_delivery"])[:10], str(r["delivered_date"])[:10] if r["delivered_date"] else "-",
             float(r["total_amount"])] for r in data]
    by_status = {}
    for r in data:
        by_status[r["status"]] = by_status.get(r["status"], 0) + 1
    valid = [float(r["total_amount"]) for r in data if r["status"] != "Cancelled"]
    return {
        "columns": [col("no", "Order #"), col("date", "Order Date", "date"), col("customer", "Customer"), col("status", "Status"),
                    col("items", "Items", "int", True), col("method", "Payment"), col("pay", "Payment Status"),
                    col("exp", "Expected", "date"), col("deliv", "Delivered", "date"), col("total", "Total", "money", True)],
        "rows": rows,
        "summary": [("Total orders", str(len(data))), ("Revenue (excl. cancelled)", inr(sum(valid))),
                    ("Delivered", str(by_status.get("Delivered", 0))), ("Cancelled", str(by_status.get("Cancelled", 0))),
                    ("In progress", str(len(data) - by_status.get("Delivered", 0) - by_status.get("Cancelled", 0))),
                    ("Average order value", inr(sum(valid) / len(valid)) if valid else "-")],
    }


def customers_report(start, end):
    odf = orders_df(start, end)
    life = orders_df()
    lifetime = life.groupby("customer_id")["total_amount"].sum().to_dict() if not life.empty else {}
    agg = odf.groupby("customer_id").agg(orders=("id", "count"), spent=("total_amount", "sum"), last=("order_date", "max")) \
        if not odf.empty else pd.DataFrame(columns=["orders", "spent", "last"])
    rows = []
    for c in db.query("SELECT id, name, email, city FROM customers"):
        a = agg.loc[c["id"]] if c["id"] in agg.index else None
        n = int(a["orders"]) if a is not None else 0
        spent = float(a["spent"]) if a is not None else 0.0
        rows.append([c["name"], c["email"], c["city"] or "-", n, spent, spent / n if n else 0,
                     a["last"].strftime("%Y-%m-%d") if a is not None else "-", tier_of(lifetime.get(c["id"], 0))])
    rows.sort(key=lambda r: (-r[4], r[0]))
    active = [r for r in rows if r[3] > 0]
    return {
        "columns": [col("name", "Customer"), col("email", "Email"), col("city", "City"), col("orders", "Orders", "int", True),
                    col("spent", "Total Spent", "money", True), col("aov", "Avg Order", "money"), col("last", "Last Order", "date"),
                    col("tier", "Loyalty Tier")],
        "rows": rows,
        "summary": [("Customers on record", str(len(rows))), ("Active in period", str(len(active))),
                    ("Repeat customers", str(sum(1 for r in rows if r[3] >= 2))),
                    ("Total spent", inr(sum(r[4] for r in rows))),
                    ("Avg spend per active customer", inr(sum(r[4] for r in active) / len(active)) if active else "-"),
                    ("Top customer", rows[0][0] if rows and rows[0][3] else "-")],
    }


def products_report(start, end):
    ldf = lines_df(start, end)
    g = ldf.groupby("product_id").agg(units=("quantity", "sum"), revenue=("revenue", "sum"), profit=("profit", "sum")) \
        if not ldf.empty else pd.DataFrame(columns=["units", "revenue", "profit"])
    rows = []
    for p in db.query("SELECT p.id, p.name, c.name AS category, p.price, p.stock FROM products p JOIN categories c ON c.id = p.category_id"):
        a = g.loc[p["id"]] if p["id"] in g.index else None
        units = int(a["units"]) if a is not None else 0
        rev = float(a["revenue"]) if a is not None else 0.0
        profit = float(a["profit"]) if a is not None else 0.0
        rows.append([p["name"], p["category"], float(p["price"]), units, rev, profit,
                     round(profit / rev * 100, 1) if rev else None, p["stock"]])
    rows.sort(key=lambda r: (-r[4], r[0]))
    rows = [[i + 1] + r for i, r in enumerate(rows)]
    sold = [r for r in rows if r[4] > 0]
    return {
        "columns": [col("rank", "Rank", "int"), col("name", "Product"), col("cat", "Category"), col("price", "Price", "money"),
                    col("units", "Units Sold", "int", True), col("rev", "Revenue", "money", True), col("profit", "Profit", "money", True),
                    col("margin", "Margin", "pct"), col("stock", "In Stock", "int")],
        "rows": rows,
        "summary": [("Products sold", f"{len(sold)} of {len(rows)}"), ("Units sold", str(sum(r[4] for r in rows))),
                    ("Revenue", inr(sum(r[5] for r in rows))), ("Gross profit", inr(sum(r[6] for r in rows))),
                    ("Best seller", sold[0][1] if sold else "-"),
                    ("No sales in period", str(len(rows) - len(sold)))],
    }


def inventory_report(start, end):
    ldf = lines_df(start, end)
    sold = ldf.groupby("product_id")["quantity"].sum().to_dict() if not ldf.empty else {}
    data = db.query("SELECT p.id, p.name, c.name AS category, p.stock, p.reorder_level, p.cost_price, p.price, p.is_active "
                    "FROM products p JOIN categories c ON c.id = p.category_id ORDER BY p.stock ASC, p.name")
    rows = []
    for p in data:
        status = ("Inactive" if not p["is_active"] else "Out of Stock" if p["stock"] <= 0
                  else "Low Stock" if p["stock"] <= p["reorder_level"] else "In Stock")
        rows.append([p["name"], p["category"], p["stock"], p["reorder_level"], status, float(p["stock"] * float(p["cost_price"])),
                     float(p["stock"] * float(p["price"])), int(sold.get(p["id"], 0))])
    return {
        "columns": [col("name", "Product"), col("cat", "Category"), col("stock", "Stock", "int", True), col("reorder", "Reorder Level", "int"),
                    col("status", "Status"), col("cost", "Stock Value (cost)", "money", True), col("retail", "Stock Value (retail)", "money", True),
                    col("sold", "Sold in Period", "int", True)],
        "rows": rows,
        "summary": [("Products", str(len(rows))), ("Units in stock", str(sum(r[2] for r in rows))),
                    ("Stock value (cost)", inr(sum(r[5] for r in rows))), ("Low stock", str(sum(1 for r in rows if r[4] == "Low Stock"))),
                    ("Out of stock", str(sum(1 for r in rows if r[4] == "Out of Stock"))),
                    ("Stock snapshot", f"As of {datetime.now():%d %b %Y}")],
    }


def monthly_report(start, end):
    odf = orders_df(start, end)
    ldf = lines_df(start, end)
    series = timeseries(odf, "monthly", start, end)
    profit = ldf.groupby(ldf["sale_date"].dt.to_period("M"))["profit"].sum() if not ldf.empty else pd.Series(dtype=float)
    rows = []
    for i, m in enumerate(series):
        p = float(profit.get(pd.Period(m["key"], "M"), 0))
        rows.append([m["label"], m["orders"], m["revenue"], m["aov"], p, pct_change(m["revenue"], series[i - 1]["revenue"]) if i else None])
    total = sum(r[2] for r in rows)
    best = max(rows, key=lambda r: r[2]) if rows else None
    return {
        "columns": [col("month", "Month"), col("orders", "Orders", "int", True), col("revenue", "Revenue", "money", True),
                    col("aov", "Avg Order Value", "money"), col("profit", "Gross Profit", "money", True), col("growth", "MoM Growth", "pct")],
        "rows": rows,
        "summary": [("Total revenue", inr(total)), ("Months covered", str(len(rows))),
                    ("Average per month", inr(total / len(rows)) if rows else "-"),
                    ("Best month", f"{best[0]} ({inr(best[2])})" if best else "-"),
                    ("Total orders", str(sum(r[1] for r in rows))), ("Gross profit", inr(sum(r[4] for r in rows)))],
    }


BUILDERS = {"sales": sales_report, "orders": orders_report, "customers": customers_report,
            "products": products_report, "inventory": inventory_report, "monthly": monthly_report}


def build_report(kind, start, end):
    report = BUILDERS[kind](start, end)
    report["title"] = TYPES[kind]
    report["subtitle"] = _period_text(start, end) if kind != "inventory" else \
        f"Stock snapshot as of {today():%d %b %Y} (sales columns cover {_period_text(start, end)})"
    return report


@bp.get("/api/reports/types")
def types():
    return jsonify([{"key": k, "title": v, "description": DESCRIPTIONS[k]} for k, v in TYPES.items()])


@bp.get("/api/reports/preview")
def preview():
    kind = choice(request.args.get("type"), list(TYPES), "Report type")
    start, end = _range()
    r = build_report(kind, start, end)
    return jsonify({"title": r["title"], "subtitle": r["subtitle"], "summary": r["summary"], "columns": r["columns"],
                    "rows": r["rows"][:200], "total_rows": len(r["rows"])})


@bp.get("/reports/download")
def download():
    kind = choice(request.args.get("type"), list(TYPES), "Report type")
    fmt = choice(request.args.get("format", "pdf"), ["pdf", "xlsx"], "Format")
    start, end = _range()
    report = build_report(kind, start, end)
    buf = build_pdf(report) if fmt == "pdf" else build_xlsx(report)
    log_activity("report", "report", None, f"Downloaded {report['title']} ({fmt.upper()})")
    name = f"{kind}_report_{datetime.now():%Y%m%d_%H%M}.{fmt}"
    mime = "application/pdf" if fmt == "pdf" else "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return send_file(buf, mimetype=mime, as_attachment=True, download_name=name)
