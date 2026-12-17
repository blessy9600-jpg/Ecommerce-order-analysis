"""Pandas data loaders and time-series helpers shared by dashboard, analytics,
reports, chatbot and the AI prediction module."""
import pandas as pd

from db import query
from utils.helpers import bounds

FREQ = {"daily": "D", "weekly": "W", "monthly": "M", "yearly": "Y"}


def range_clause(column, start, end):
    lo, hi = bounds(start, end)
    sql, params = "", []
    if lo:
        sql += f" AND {column} >= %s"
        params.append(lo)
    if hi:
        sql += f" AND {column} < %s"
        params.append(hi)
    return sql, params


def _frame(rows, columns, dates=(), nums=()):
    df = pd.DataFrame(rows, columns=columns) if rows else pd.DataFrame(columns=columns)
    for c in dates:
        df[c] = pd.to_datetime(df[c])
    for c in nums:
        df[c] = pd.to_numeric(df[c]).astype(float)
    return df


def orders_df(start=None, end=None, include_cancelled=False):
    """Orders with customer id. By default cancelled orders are excluded (= real revenue)."""
    clause, params = range_clause("o.order_date", start, end)
    if not include_cancelled:
        clause += " AND o.status <> 'Cancelled'"
    cols = ["id", "order_number", "customer_id", "order_date", "status", "total_amount",
            "expected_delivery", "delivered_date"]
    rows = query(
        "SELECT o.id, o.order_number, o.customer_id, o.order_date, o.status, o.total_amount, "
        "o.expected_delivery, o.delivered_date FROM orders o WHERE 1=1" + clause + " ORDER BY o.order_date",
        params)
    return _frame(rows, cols, dates=["order_date", "expected_delivery", "delivered_date"], nums=["total_amount"])


def lines_df(start=None, end=None):
    """One row per sold order line (from sales_history), with product/category/customer."""
    clause, params = range_clause("sh.sale_date", start, end)
    cols = ["order_id", "product_id", "sale_date", "quantity", "revenue", "profit",
            "product_name", "category", "category_id", "customer_id"]
    rows = query(
        "SELECT sh.order_id, sh.product_id, sh.sale_date, sh.quantity, sh.revenue, sh.profit, "
        "p.name AS product_name, c.name AS category, c.id AS category_id, o.customer_id "
        "FROM sales_history sh JOIN orders o ON o.id = sh.order_id "
        "JOIN products p ON p.id = sh.product_id JOIN categories c ON c.id = p.category_id "
        "WHERE 1=1" + clause + " ORDER BY sh.sale_date", params)
    return _frame(rows, cols, dates=["sale_date"], nums=["quantity", "revenue", "profit"])


def _label(period, freq):
    t = period.start_time
    if freq == "daily":
        return t.strftime("%d %b")
    if freq == "weekly":
        return "Wk " + t.strftime("%d %b")
    if freq == "monthly":
        return t.strftime("%b %Y")
    return t.strftime("%Y")


def timeseries(df, freq, start=None, end=None, date_col="order_date", value_col="total_amount", count_col="id"):
    """Revenue/orders per day|week|month|year with empty periods filled with zero."""
    key = FREQ[freq]
    if df.empty and start is None:
        return []
    lo = pd.Period(start if start else df[date_col].min(), key)
    hi = pd.Period(end if end else df[date_col].max(), key)
    if df.empty:
        grouped = pd.DataFrame({"revenue": [], "orders": []})
    else:
        grouped = df.groupby(df[date_col].dt.to_period(key)).agg(
            revenue=(value_col, "sum"), orders=(count_col, "count"))
    index = pd.period_range(lo, hi, freq=key)
    grouped = grouped.reindex(index, fill_value=0)
    out = []
    for period, row in grouped.iterrows():
        orders = int(row["orders"])
        revenue = round(float(row["revenue"]), 2)
        out.append({
            "label": _label(period, freq),
            "key": period.start_time.strftime("%Y-%m-%d"),
            "revenue": revenue,
            "orders": orders,
            "aov": round(revenue / orders, 2) if orders else 0,
        })
    return out


def monthly_revenue(limit=None):
    """Monthly revenue for the entire history (non-cancelled)."""
    df = orders_df()
    series = timeseries(df, "monthly")
    return series[-limit:] if limit else series
