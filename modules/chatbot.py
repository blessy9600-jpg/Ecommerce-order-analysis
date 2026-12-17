"""Module 13 - Admin chatbot.

1. Questions it understands are answered DIRECTLY from the database (always accurate,
   works without any API key).
2. Anything else is sent to Gemini together with a compact snapshot of the real data,
   with instructions to answer only from that data.
3. Without a Gemini key the bot says what it can answer instead of guessing.
"""
import json
import re
from datetime import timedelta

from flask import Blueprint, jsonify, request

import db
from modules.customers import tier_of
from utils import gemini
from utils.data import monthly_revenue
from utils.helpers import clean_text, fmt_d, inr, json_body, today

bp = Blueprint("chatbot", __name__, url_prefix="/api")

OPEN = "('Order Placed','Processing','Shipped','Out for Delivery')"
SUGGESTIONS = [
    "What are the total sales this month?", "Which product sells the most?", "How many orders are pending?",
    "Which products have low stock?", "Who are the top customers?", "What is the total revenue?",
    "Which month had the highest sales?", "Are any orders delayed?", "What is the average order value?",
    "Which category performs best?",
]


@bp.get("/chatbot/suggestions")
def suggestions():
    return jsonify(SUGGESTIONS)


# ------------------------------------------------------------------ data helpers
def _revenue(start=None, end=None):
    sql, params = "SELECT COALESCE(SUM(total_amount), 0) AS rev, COUNT(*) AS n FROM orders WHERE status <> 'Cancelled'", []
    if start:
        sql += " AND order_date >= %s"
        params.append(fmt_d(start))
    if end:
        sql += " AND order_date < %s"
        params.append(fmt_d(end + timedelta(days=1)))
    row = db.query(sql, params, one=True)
    return float(row["rev"]), int(row["n"])


def _period(text):
    """Find a time period in the question. Returns (start, end, label) or (None, None, 'all time')."""
    t = today()
    m = re.search(r"(?:last|past)\s+(\d{1,3})\s+days?", text)
    if m:
        n = int(m.group(1))
        return t - timedelta(days=n - 1), t, f"the last {n} days"
    if "yesterday" in text:
        y = t - timedelta(days=1)
        return y, y, "yesterday"
    if "today" in text:
        return t, t, "today"
    if "last week" in text:
        end = t - timedelta(days=t.weekday() + 1)
        return end - timedelta(days=6), end, "last week"
    if "this week" in text:
        return t - timedelta(days=t.weekday()), t, "this week"
    if "last month" in text:
        end = t.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end, end.strftime("last month (%B %Y)")
    if "this month" in text or "current month" in text:
        return t.replace(day=1), t, t.strftime("this month (%B %Y)")
    if "last year" in text:
        y = t.year - 1
        return t.replace(year=y, month=1, day=1), t.replace(year=y, month=12, day=31), f"last year ({y})"
    if "this year" in text or "current year" in text:
        return t.replace(month=1, day=1), t, f"this year ({t.year})"
    return None, None, "all time"


def _bullets(items):
    return "\n".join(f"• {i}" for i in items)


# ------------------------------------------------------------------ intent handlers
def _sales(text):
    start, end, label = _period(text)
    rev, n = _revenue(start, end)
    if n == 0:
        return f"There are no completed sales for {label}."
    reply = f"Total {'revenue' if 'revenue' in text else 'sales'} for {label}: **{inr(rev)}** from **{n}** orders (average order value {inr(rev / n)})."
    if label.startswith("this month"):
        prev_end = today().replace(day=1) - timedelta(days=1)
        prev_rev, _ = _revenue(prev_end.replace(day=1), prev_end)
        if prev_rev:
            ch = (rev - prev_rev) / prev_rev * 100
            reply += f"\nLast full month made {inr(prev_rev)} (this month is partial, {'+' if ch >= 0 else ''}{ch:.0f}% so far)."
    return reply


def _month_rank(text, highest=True):
    series = [m for m in monthly_revenue() if m["orders"] > 0]
    if not series:
        return "There are no sales yet."
    ranked = sorted(series, key=lambda m: m["revenue"], reverse=highest)[:3]
    word = "highest" if highest else "lowest"
    lines = [f"{m['label']}: {inr(m['revenue'])} ({m['orders']} orders)" for m in ranked]
    return f"The month with the {word} sales was **{ranked[0]['label']}** with **{inr(ranked[0]['revenue'])}**.\nTop 3:\n" + _bullets(lines)


def _top_products(text, best=True):
    start, end, label = _period(text)
    sql = ("SELECT p.name, SUM(sh.quantity) AS units, SUM(sh.revenue) AS revenue FROM sales_history sh "
           "JOIN products p ON p.id = sh.product_id WHERE 1=1")
    params = []
    if start:
        sql += " AND sh.sale_date >= %s AND sh.sale_date < %s"
        params += [fmt_d(start), fmt_d(end + timedelta(days=1))]
    rows = db.query(sql + f" GROUP BY p.id, p.name ORDER BY units {'DESC' if best else 'ASC'}, revenue {'DESC' if best else 'ASC'} LIMIT 5", params)
    if not rows:
        return f"No product sales found for {label}."
    head = "sells the most" if best else "sells the least"
    top = rows[0]
    lines = [f"{r['name']}: {int(r['units'])} units ({inr(r['revenue'])})" for r in rows[:5 if best else 3]]
    return f"**{top['name']}** {head} ({label}) - {int(top['units'])} units, {inr(top['revenue'])} revenue.\n" + _bullets(lines)


def _pending(text):
    rows = db.query("SELECT status, COUNT(*) AS n FROM orders WHERE status IN " + OPEN + " GROUP BY status")
    total = sum(int(r["n"]) for r in rows)
    if not total:
        return "There are no pending orders - everything has been delivered or cancelled."
    order = ["Order Placed", "Processing", "Shipped", "Out for Delivery"]
    rows.sort(key=lambda r: order.index(r["status"]))
    delayed = int(db.scalar(f"SELECT COUNT(*) FROM orders WHERE status IN {OPEN} AND expected_delivery < %s", (fmt_d(today()),)))
    reply = f"There are **{total}** pending (not yet delivered) orders:\n" + _bullets(f"{r['status']}: {int(r['n'])}" for r in rows)
    if delayed:
        reply += f"\n⚠ {delayed} of them are past the expected delivery date."
    return reply


def _delayed(text):
    rows = db.query(
        "SELECT o.order_number, c.name, o.status, o.expected_delivery FROM orders o JOIN customers c ON c.id = o.customer_id "
        f"WHERE o.status IN {OPEN} AND o.expected_delivery < %s ORDER BY o.expected_delivery LIMIT 8", (fmt_d(today()),))
    if not rows:
        return "No orders are delayed right now - all open orders are within their expected delivery date."
    from utils.helpers import as_date
    lines = [f"{r['order_number']} ({r['name']}, {r['status']}) - {(today() - as_date(r['expected_delivery'])).days} day(s) overdue" for r in rows]
    return f"**{len(rows)} order(s)** are delayed:\n" + _bullets(lines)


def _stock(text):
    out = "out of stock" in text or "sold out" in text
    if out:
        rows = db.query("SELECT name FROM products WHERE is_active = 1 AND stock <= 0 ORDER BY name")
        return ("These products are **out of stock**:\n" + _bullets(r["name"] for r in rows)) if rows else "No active product is out of stock."
    low = db.query("SELECT name, stock, reorder_level FROM products WHERE is_active = 1 AND stock > 0 AND stock <= reorder_level ORDER BY stock")
    gone = db.query("SELECT name FROM products WHERE is_active = 1 AND stock <= 0 ORDER BY name")
    if not low and not gone:
        return "All active products are above their reorder level - no low-stock items."
    reply = ""
    if low:
        reply += f"**{len(low)} product(s) are low on stock:**\n" + _bullets(f"{r['name']}: {r['stock']} left (reorder at {r['reorder_level']})" for r in low)
    if gone:
        reply += ("\n\n" if reply else "") + f"**{len(gone)} out of stock:**\n" + _bullets(r["name"] for r in gone)
    return reply


def _top_customers(text):
    rows = db.query(
        "SELECT c.name, COUNT(o.id) AS orders, SUM(o.total_amount) AS spent FROM customers c JOIN orders o ON o.customer_id = c.id "
        "WHERE o.status <> 'Cancelled' GROUP BY c.id, c.name ORDER BY spent DESC LIMIT 5")
    if not rows:
        return "No customer has placed an order yet."
    lines = [f"{r['name']}: {inr(r['spent'])} across {int(r['orders'])} orders ({tier_of(r['spent'])})" for r in rows]
    return f"Your top customers by spending:\n" + _bullets(lines)


def _revenue_total(text):
    rev, n = _revenue()
    if not n:
        return "There is no revenue yet - no completed orders exist."
    profit = float(db.scalar("SELECT COALESCE(SUM(profit), 0) FROM sales_history"))
    return (f"Total revenue (excluding cancelled orders): **{inr(rev)}** from **{n}** orders.\n"
            f"Estimated gross profit: {inr(profit)} ({profit / rev * 100:.1f}% margin).")


def _orders_count(text):
    start, end, label = _period(text)
    status = None
    for word, st in (("cancel", "Cancelled"), ("deliver", "Delivered"), ("complet", "Delivered"), ("shipped", "Shipped"),
                     ("processing", "Processing"), ("out for delivery", "Out for Delivery")):
        if word in text:
            status = st
            break
    sql, params = "SELECT COUNT(*) FROM orders WHERE 1=1", []
    if status:
        sql += " AND status = %s"
        params.append(status)
    if start:
        sql += " AND order_date >= %s AND order_date < %s"
        params += [fmt_d(start), fmt_d(end + timedelta(days=1))]
    n = int(db.scalar(sql, params))
    return f"There {'is' if n == 1 else 'are'} **{n}** {status.lower() + ' ' if status else ''}order{'s' if n != 1 else ''} for {label}."


def _aov(text):
    start, end, label = _period(text)
    rev, n = _revenue(start, end)
    return f"Average order value for {label}: **{inr(rev / n)}** ({n} orders)." if n else f"No orders found for {label}."


def _category(text):
    rows = db.query(
        "SELECT c.name, SUM(sh.revenue) AS revenue, SUM(sh.quantity) AS units FROM sales_history sh "
        "JOIN products p ON p.id = sh.product_id JOIN categories c ON c.id = p.category_id GROUP BY c.id, c.name ORDER BY revenue DESC")
    if not rows:
        return "No category sales yet."
    total = sum(float(r["revenue"]) for r in rows)
    return (f"**{rows[0]['name']}** is the best-performing category with {inr(rows[0]['revenue'])} "
            f"({float(rows[0]['revenue']) / total * 100:.0f}% of sales).\n" +
            _bullets(f"{r['name']}: {inr(r['revenue'])} ({int(r['units'])} units)" for r in rows))


def _counts(text):
    c = int(db.scalar("SELECT COUNT(*) FROM customers"))
    p = int(db.scalar("SELECT COUNT(*) FROM products"))
    a = int(db.scalar("SELECT COUNT(*) FROM products WHERE is_active = 1"))
    o = int(db.scalar("SELECT COUNT(*) FROM orders"))
    return f"You have **{c}** customers, **{p}** products ({a} active) and **{o}** orders in total."


def _order_lookup(match):
    key = match.group(0).upper().replace(" ", "")
    if key.startswith("TRK"):
        row = db.query("SELECT o.*, c.name AS cname FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.tracking_id = %s", (key,), one=True)
    else:
        num = re.sub(r"\D", "", key)
        row = db.query("SELECT o.*, c.name AS cname FROM orders o JOIN customers c ON c.id = o.customer_id WHERE o.order_number = %s", (f"ORD-{num}",), one=True)
    if not row:
        return f"I couldn't find an order matching {match.group(0)}."
    items = db.query("SELECT p.name, oi.quantity FROM order_items oi JOIN products p ON p.id = oi.product_id WHERE oi.order_id = %s", (row["id"],))
    return (f"**{row['order_number']}** for {row['cname']} - status: **{row['status']}**, total {inr(row['total_amount'])}.\n"
            f"Tracking ID {row['tracking_id']}, expected delivery {str(row['expected_delivery'])[:10]}.\n"
            "Items: " + ", ".join(f"{i['name']} x{i['quantity']}" for i in items))


def _entity_lookup(text):
    """Customer or product mentioned by name."""
    for c in db.query("SELECT id, name FROM customers"):
        parts = [c["name"].lower()] + ([c["name"].split()[0].lower()] if len(c["name"].split()) > 1 else [])
        if any(re.search(rf"\b{re.escape(p)}\b", text) for p in parts):
            s = db.query("SELECT COUNT(*) AS n, COALESCE(SUM(total_amount), 0) AS spent, MAX(order_date) AS last "
                         "FROM orders WHERE customer_id = %s AND status <> 'Cancelled'", (c["id"],), one=True)
            return (f"**{c['name']}** has placed **{int(s['n'])}** orders worth **{inr(s['spent'])}** "
                    f"(tier: {tier_of(s['spent'])})" + (f", last order on {str(s['last'])[:10]}." if s["last"] else "."))
    for p in db.query("SELECT p.id, p.name, p.price, p.stock, c.name AS category FROM products p JOIN categories c ON c.id = p.category_id"):
        if p["name"].lower() in text:
            s = db.query("SELECT COALESCE(SUM(quantity), 0) AS u, COALESCE(SUM(revenue), 0) AS r FROM sales_history WHERE product_id = %s", (p["id"],), one=True)
            return (f"**{p['name']}** ({p['category']}) costs {inr(p['price'])}, {p['stock']} in stock, "
                    f"{int(s['u'])} units sold so far ({inr(s['r'])}).")
    return None


HELP = ("I can answer questions about your store using live database data, for example:\n" +
        _bullets(SUGGESTIONS[:7]) + "\nYou can also ask about a specific order (e.g. ORD-1010), customer or product.")


def answer_from_db(message):
    text = message.lower().strip()
    m = re.search(r"\b(ord[- ]?\d{3,}|trk\d{6,})\b", text)
    if m:
        return "order", _order_lookup(m)
    if re.match(r"^(hi|hello|hey|good (morning|afternoon|evening))\b", text) and len(text) < 40:
        return "greeting", "Hello! 👋 I'm your store assistant. " + HELP
    if re.search(r"\bhelp\b|what can you (do|answer)|how do i use", text):
        return "help", HELP
    if re.search(r"month", text) and re.search(r"highest|best|most|top|peak|maximum", text) and re.search(r"sale|revenue|order|earn", text):
        return "best_month", _month_rank(text, True)
    if re.search(r"month", text) and re.search(r"lowest|worst|least|minimum", text) and re.search(r"sale|revenue|order|earn", text):
        return "worst_month", _month_rank(text, False)
    if re.search(r"top customer|best customer|biggest customer|loyal|who (buys|spends|purchases)|most active customer|top buyer", text):
        return "top_customers", _top_customers(text)
    if re.search(r"delay|late order|overdue|behind schedule", text):
        return "delayed", _delayed(text)
    if re.search(r"pending|open order|in progress|not (yet )?delivered|awaiting", text):
        return "pending", _pending(text)
    if re.search(r"out of stock|sold out|low stock|running (low|out)|restock|re-?order|stock level|inventory", text):
        return "stock", _stock(text)
    if re.search(r"(least|worst|lowest|slowest).*(product|sell|sold|selling)", text):
        return "worst_products", _top_products(text, best=False)
    if re.search(r"(which|what|best|top|most).*(product|item)s?.*(sell|sold|selling|popular|demand)|best.?sell|top.?sell|most (sold|popular)|top products?", text):
        return "top_products", _top_products(text, True)
    if re.search(r"categor", text):
        return "category", _category(text)
    if re.search(r"average order|avg order|\baov\b", text):
        return "aov", _aov(text)
    if re.search(r"profit|margin", text):
        return "profit", _revenue_total(text)
    if re.search(r"how many (orders|order)|number of orders|order count|cancelled orders|delivered orders|completed orders", text):
        return "orders_count", _orders_count(text)
    if re.search(r"how many (customers|products)|number of (customers|products)", text):
        return "counts", _counts(text)
    if re.search(r"sales|revenue|earn|turnover|income|sold", text):
        start, end, label = _period(text)
        if label == "all time" and re.search(r"total|overall|so far|all", text):
            return "revenue", _revenue_total(text)
        return "sales", _sales(text) if label != "all time" else _revenue_total(text)
    found = _entity_lookup(text)
    if found:
        return "lookup", found
    return None, None


def _snapshot():
    t = today()
    this_start = t.replace(day=1)
    last_end = this_start - timedelta(days=1)
    rev_all, n_all = _revenue()
    rev_m, n_m = _revenue(this_start, t)
    rev_l, n_l = _revenue(last_end.replace(day=1), last_end)
    snap = {
        "today": fmt_d(t), "currency": "INR",
        "totals": {"revenue": rev_all, "orders_non_cancelled": n_all,
                   "customers": int(db.scalar("SELECT COUNT(*) FROM customers")),
                   "products": int(db.scalar("SELECT COUNT(*) FROM products"))},
        "this_month": {"revenue": rev_m, "orders": n_m}, "last_month": {"revenue": rev_l, "orders": n_l},
        "orders_by_status": {r["status"]: int(r["n"]) for r in db.query("SELECT status, COUNT(*) AS n FROM orders GROUP BY status")},
        "top_products": [{"name": r["name"], "units": int(r["u"]), "revenue": float(r["r"])} for r in db.query(
            "SELECT p.name, SUM(sh.quantity) AS u, SUM(sh.revenue) AS r FROM sales_history sh JOIN products p ON p.id = sh.product_id "
            "GROUP BY p.id, p.name ORDER BY u DESC LIMIT 8")],
        "top_customers": [{"name": r["name"], "spent": float(r["s"]), "orders": int(r["n"])} for r in db.query(
            "SELECT c.name, SUM(o.total_amount) AS s, COUNT(o.id) AS n FROM customers c JOIN orders o ON o.customer_id = c.id "
            "WHERE o.status <> 'Cancelled' GROUP BY c.id, c.name ORDER BY s DESC LIMIT 8")],
        "monthly_revenue": [{"month": m["label"], "revenue": m["revenue"], "orders": m["orders"]} for m in monthly_revenue(12)],
        "low_stock": [{"name": r["name"], "stock": r["stock"]} for r in db.query(
            "SELECT name, stock FROM products WHERE is_active = 1 AND stock <= reorder_level ORDER BY stock LIMIT 15")],
        "delayed_orders": int(db.scalar(f"SELECT COUNT(*) FROM orders WHERE status IN {OPEN} AND expected_delivery < %s", (fmt_d(t),))),
    }
    return snap


@bp.post("/chatbot")
def chat():
    message = clean_text(json_body().get("message"), "Message", 500)
    intent, reply = answer_from_db(message)
    if reply:
        return jsonify({"reply": reply, "source": "database", "intent": intent})
    if gemini.is_configured():
        try:
            system = ("You are the assistant inside an e-commerce admin dashboard. Answer ONLY using the JSON data "
                      "provided. If the data does not contain the answer, say you don't have that information. "
                      "Never invent numbers. Be concise (max 6 lines). Amounts are Indian rupees (use the ₹ symbol).")
            prompt = f"DATA:\n{json.dumps(_snapshot(), default=str)}\n\nQUESTION: {message}"
            return jsonify({"reply": gemini.generate(prompt, system=system), "source": "gemini", "intent": "ai"})
        except gemini.GeminiError as exc:
            return jsonify({"reply": f"I couldn't match that question to the database, and the Gemini service is unavailable ({exc}).\n\n{HELP}",
                            "source": "fallback", "intent": None})
    return jsonify({"reply": "I couldn't match that to something I can answer from your data. "
                             "Add a Gemini API key to enable open-ended questions.\n\n" + HELP,
                    "source": "fallback", "intent": None})
