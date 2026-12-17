"""Modules 6, 7, 9, 10, 11, 12 - analytics APIs (sales, products, customers, delays,
AI forecast, recommendations). All figures are computed from the database with pandas."""
from datetime import timedelta

import pandas as pd
from flask import Blueprint, current_app, jsonify, request

import db
from modules.customers import tier_of
from utils import ai_prediction, gemini, recommendation
from utils.data import lines_df, orders_df, timeseries
from utils.helpers import (ApiError, as_date, choice, fmt_d, inr, parse_date, pct_change, prev_period,
                           resolve_range, today)

bp = Blueprint("analytics", __name__, url_prefix="/api")

DEFAULT_DAYS = {"daily": 30, "weekly": 84, "monthly": 365, "yearly": None}
OPEN = "('Order Placed','Processing','Shipped','Out for Delivery')"


def _f(v):
    return round(float(v), 2)


def totals(start, end):
    odf, ldf = orders_df(start, end), lines_df(start, end)
    revenue = float(odf["total_amount"].sum()) if not odf.empty else 0.0
    orders = len(odf)
    all_orders = int(db.scalar("SELECT COUNT(*) FROM orders WHERE 1=1" +
                               _range_sql("order_date", start, end)[0], _range_sql("order_date", start, end)[1]))
    return {
        "revenue": _f(revenue), "orders": orders, "cancelled": all_orders - orders,
        "aov": _f(revenue / orders) if orders else 0.0,
        "units": int(ldf["quantity"].sum()) if not ldf.empty else 0,
        "profit": _f(ldf["profit"].sum()) if not ldf.empty else 0.0,
        "customers": int(odf["customer_id"].nunique()) if not odf.empty else 0,
    }


def _range_sql(col, start, end):
    from utils.data import range_clause
    return range_clause(col, start, end)


# =========================================================== Module 6: sales analysis
@bp.get("/analytics/sales")
def sales():
    gran = choice(request.args.get("granularity", "daily"), list(DEFAULT_DAYS), "Granularity")
    s, e = parse_date(request.args.get("start"), "Start date"), parse_date(request.args.get("end"), "End date")
    if bool(s) != bool(e):
        raise ApiError("Please choose both a start and an end date.")
    if s and s > e:
        raise ApiError("Start date must be before end date.")
    if not s:
        e = today()
        s = e - timedelta(days=DEFAULT_DAYS[gran] - 1) if DEFAULT_DAYS[gran] else None
    series = timeseries(orders_df(s, e), gran, s, e)
    for i, point in enumerate(series):
        point["growth"] = pct_change(point["revenue"], series[i - 1]["revenue"]) if i else None

    previous, prev_totals = [], None
    if s:
        ps, pe = prev_period(s, e)
        previous = timeseries(orders_df(ps, pe), gran, ps, pe)
        prev_totals = totals(ps, pe)
    cur = totals(s, e)
    best = max(series, key=lambda p: p["revenue"]) if series else None
    return jsonify({
        "granularity": gran, "range": {"start": fmt_d(s) if s else None, "end": fmt_d(e)},
        "series": series, "previous": previous, "totals": cur, "previous_totals": prev_totals,
        "growth": {"revenue": pct_change(cur["revenue"], prev_totals["revenue"]) if prev_totals else None,
                   "orders": pct_change(cur["orders"], prev_totals["orders"]) if prev_totals else None,
                   "aov": pct_change(cur["aov"], prev_totals["aov"]) if prev_totals else None},
        "best_period": {"label": best["label"], "revenue": best["revenue"]} if best and best["revenue"] else None,
        "avg_per_period": _f(sum(p["revenue"] for p in series) / len(series)) if series else 0,
    })


@bp.get("/analytics/compare")
def compare():
    t = today()
    a_end = parse_date(request.args.get("a_end"), "Period A end") or t
    a_start = parse_date(request.args.get("a_start"), "Period A start") or a_end - timedelta(days=29)
    b_end = parse_date(request.args.get("b_end"), "Period B end")
    b_start = parse_date(request.args.get("b_start"), "Period B start")
    if not (b_start and b_end):
        b_start, b_end = prev_period(a_start, a_end)
    for label, s_, e_ in (("Period A", a_start, a_end), ("Period B", b_start, b_end)):
        if s_ > e_:
            raise ApiError(f"{label}: start date must be before end date.")
        if (e_ - s_).days > 1100:
            raise ApiError(f"{label} is too long (max 3 years).")

    def side(s_, e_):
        odf, ldf = orders_df(s_, e_), lines_df(s_, e_)
        days = (e_ - s_).days + 1
        daily = [0.0] * days
        for d, v in zip(odf["order_date"].dt.date, odf["total_amount"]):
            daily[(d - s_).days] += float(v)
        cumulative, run = [], 0.0
        for v in daily:
            run += v
            cumulative.append(round(run, 2))
        cats = (ldf.groupby("category")["revenue"].sum().round(2).to_dict() if not ldf.empty else {})
        top = (ldf.groupby("product_name").agg(units=("quantity", "sum"), revenue=("revenue", "sum"))
               .sort_values("revenue", ascending=False).head(5).reset_index().to_dict("records") if not ldf.empty else [])
        for r in top:
            r["units"], r["revenue"] = int(r["units"]), _f(r["revenue"])
        return {"start": fmt_d(s_), "end": fmt_d(e_), "days": days, "totals": totals(s_, e_),
                "cumulative": cumulative, "categories": cats, "top_products": top}

    a, b = side(a_start, a_end), side(b_start, b_end)
    changes = {k: pct_change(a["totals"][k], b["totals"][k]) for k in a["totals"]}
    return jsonify({"a": a, "b": b, "changes": changes})


# =========================================================== Module 7: product performance
@bp.get("/analytics/products")
def products():
    days_arg = request.args.get("days", "90")
    t = today()
    start = None if days_arg == "all" else t - timedelta(days=max(1, min(int(days_arg) if days_arg.isdigit() else 90, 3650)) - 1)
    ldf = lines_df(start, t)
    catalog = db.query("SELECT p.id, p.name, c.name AS category, p.stock, p.is_active FROM products p "
                       "JOIN categories c ON c.id = p.category_id")
    base = {c["id"]: {"product_id": c["id"], "name": c["name"], "category": c["category"], "stock": c["stock"],
                      "active": bool(c["is_active"]), "units": 0, "revenue": 0.0, "profit": 0.0} for c in catalog}
    if not ldf.empty:
        g = ldf.groupby("product_id").agg(units=("quantity", "sum"), revenue=("revenue", "sum"), profit=("profit", "sum"))
        for pid, r in g.iterrows():
            base[int(pid)].update(units=int(r["units"]), revenue=_f(r["revenue"]), profit=_f(r["profit"]))
    rows = list(base.values())
    for r in rows:
        r["margin"] = round(r["profit"] / r["revenue"] * 100, 1) if r["revenue"] else None
    best = sorted(rows, key=lambda r: (-r["units"], -r["revenue"]))[:10]
    active = [r for r in rows if r["active"]]
    least = sorted(active, key=lambda r: (r["units"], r["revenue"]))[:10]
    profitable = sorted(rows, key=lambda r: -r["profit"])[:10]

    # declining: first half of the window vs second half
    declining = []
    if not ldf.empty:
        lo = start or ldf["sale_date"].min().date()
        mid = lo + (t - lo) / 2
        dates = ldf["sale_date"].dt.date
        first = ldf[dates < mid].groupby("product_id")["quantity"].sum()
        second = ldf[dates >= mid].groupby("product_id")["quantity"].sum()
        for pid, before in first.items():
            after = float(second.get(pid, 0))
            if before >= 3 and after < before:
                declining.append({"name": base[int(pid)]["name"], "category": base[int(pid)]["category"],
                                  "earlier_units": int(before), "recent_units": int(after),
                                  "change_pct": round((after - before) / before * 100, 1)})
        declining.sort(key=lambda r: r["change_pct"])
        declining = declining[:10]

    cats = []
    if not ldf.empty:
        cg = ldf.groupby("category").agg(units=("quantity", "sum"), revenue=("revenue", "sum"), profit=("profit", "sum")) \
            .sort_values("revenue", ascending=False)
        total_rev = float(cg["revenue"].sum())
        cats = [{"category": c, "units": int(r["units"]), "revenue": _f(r["revenue"]), "profit": _f(r["profit"]),
                 "share": round(float(r["revenue"]) / total_rev * 100, 1) if total_rev else 0} for c, r in cg.iterrows()]

    # demand trend: monthly units for the 5 best sellers over the last 6 months
    trends = {"months": [], "series": []}
    full = lines_df()
    if not full.empty:
        full["month"] = full["sale_date"].dt.to_period("M")
        last = pd.Period(t, "M")
        periods = pd.period_range(last - 5, last, freq="M")
        top_ids = full.groupby("product_id")["quantity"].sum().sort_values(ascending=False).head(5).index
        pivot = full[full["product_id"].isin(top_ids)].pivot_table(index="product_id", columns="month", values="quantity",
                                                                    aggfunc="sum", fill_value=0).reindex(columns=periods, fill_value=0)
        trends["months"] = [p.start_time.strftime("%b %y") for p in periods]
        for pid in top_ids:
            trends["series"].append({"name": base[int(pid)]["name"], "data": [int(v) for v in pivot.loc[pid].tolist()]})

    return jsonify({
        "window": {"start": fmt_d(start) if start else None, "end": fmt_d(t)},
        "summary": {"units": int(ldf["quantity"].sum()) if not ldf.empty else 0,
                    "revenue": _f(ldf["revenue"].sum()) if not ldf.empty else 0,
                    "profit": _f(ldf["profit"].sum()) if not ldf.empty else 0,
                    "products_sold": int((pd.Series([r["units"] for r in rows]) > 0).sum()) if rows else 0,
                    "products_total": len(rows),
                    "top_category": cats[0]["category"] if cats else None},
        "best_selling": best, "least_selling": least, "most_profitable": profitable, "declining": declining,
        "categories": cats, "demand_trends": trends,
        "ranking": sorted(rows, key=lambda r: -r["revenue"])[:10],
    })


# =========================================================== Module 11: customer behaviour
@bp.get("/analytics/customers")
def customers():
    odf, ldf = orders_df(), lines_df()
    cfg = current_app.config
    t = pd.Timestamp(today())
    names = {r["id"]: r for r in db.query("SELECT id, name, email, city, created_at FROM customers")}
    if odf.empty:
        return jsonify({"has_data": False})
    g = odf.groupby("customer_id").agg(orders=("id", "count"), spent=("total_amount", "sum"),
                                       first=("order_date", "min"), last=("order_date", "max"))
    g["avg"] = g["spent"] / g["orders"]
    g["days_since"] = (t - g["last"].dt.normalize()).dt.days
    g = g.sort_values(["orders", "spent"], ascending=False)

    def entry(cid, r):
        c = names.get(int(cid), {"name": f"Customer {cid}", "email": ""})
        return {"id": int(cid), "name": c["name"], "orders": int(r["orders"]), "spent": _f(r["spent"]),
                "avg_order": _f(r["avg"]), "last_order": r["last"].strftime("%Y-%m-%d"),
                "days_since": int(r["days_since"]), "tier": tier_of(r["spent"]),
                "frequent": bool(r["orders"] >= cfg["FREQUENT_MIN_ORDERS"])}

    most_active = [entry(c, r) for c, r in g.head(8).iterrows()]
    repeat = int((g["orders"] >= 2).sum())
    buckets = {"1 order": 0, "2 orders": 0, "3 orders": 0, "4 orders": 0, "5+ orders": 0}
    for n in g["orders"]:
        buckets[f"{n} order{'s' if n != 1 else ''}" if n < 5 else "5+ orders"] += 1

    # purchase frequency: average gap (days) between consecutive orders of repeat customers
    gaps = []
    for _, grp in odf.groupby("customer_id"):
        if len(grp) >= 2:
            gaps.extend(grp["order_date"].sort_values().diff().dropna().dt.total_seconds() / 86400)
    avg_gap = round(float(sum(gaps) / len(gaps)), 1) if gaps else None

    cats = []
    if not ldf.empty:
        cg = ldf.groupby("category").agg(units=("quantity", "sum"), revenue=("revenue", "sum")).sort_values("units", ascending=False)
        cats = [{"category": c, "units": int(r["units"]), "revenue": _f(r["revenue"])} for c, r in cg.iterrows()]

    weekdays = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    wd = odf.groupby(odf["order_date"].dt.dayofweek).agg(orders=("id", "count"), revenue=("total_amount", "sum"))
    by_weekday = [{"label": weekdays[i][:3], "full": weekdays[i], "orders": int(wd["orders"].get(i, 0)),
                   "revenue": _f(wd["revenue"].get(i, 0))} for i in range(7)]
    hours = odf["order_date"].dt.hour
    slot_defs = [("Morning (6-12)", 6, 12), ("Afternoon (12-17)", 12, 17), ("Evening (17-21)", 17, 21), ("Night (21-6)", None, None)]
    by_slot = []
    for label, lo, hi in slot_defs:
        mask = ((hours >= lo) & (hours < hi)) if lo is not None else ((hours >= 21) | (hours < 6))
        by_slot.append({"label": label, "orders": int(mask.sum()), "revenue": _f(odf.loc[mask, "total_amount"].sum())})
    mm = odf.groupby(odf["order_date"].dt.month).agg(orders=("id", "count"), revenue=("total_amount", "sum"))
    month_names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    by_month = [{"label": month_names[i - 1], "orders": int(mm["orders"].get(i, 0)), "revenue": _f(mm["revenue"].get(i, 0))}
                for i in range(1, 13)]

    tier_counts = {"Platinum": 0, "Gold": 0, "Silver": 0, "Bronze": 0, "New": 0}
    for cid in names:
        spent = float(g["spent"].get(cid, 0)) if cid in g.index else 0
        tier_counts[tier_of(spent)] += 1
    at_risk = [entry(c, r) for c, r in g[(g["days_since"] > cfg["CHURN_RISK_DAYS"]) & (g["orders"] >= 2)]
               .sort_values("spent", ascending=False).head(8).iterrows()]
    top_loyal = [entry(c, r) for c, r in g.sort_values("spent", ascending=False).head(6).iterrows()]
    no_orders = [{"id": cid, "name": c["name"]} for cid, c in names.items() if cid not in g.index][:8]

    return jsonify({
        "has_data": True,
        "summary": {"customers_with_orders": int(len(g)), "avg_spend_per_customer": _f(g["spent"].mean()),
                    "avg_order_value": _f(odf["total_amount"].mean()), "avg_orders_per_customer": round(float(g["orders"].mean()), 2),
                    "repeat_customers": repeat, "repeat_rate": round(repeat / len(g) * 100, 1),
                    "one_time_customers": int(len(g) - repeat), "avg_days_between_orders": avg_gap,
                    "frequent_customers": int((g["orders"] >= cfg["FREQUENT_MIN_ORDERS"]).sum()),
                    "frequent_min_orders": cfg["FREQUENT_MIN_ORDERS"]},
        "most_active": most_active, "order_frequency": [{"label": k, "customers": v} for k, v in buckets.items()],
        "categories": cats, "by_weekday": by_weekday, "by_slot": by_slot, "by_month": by_month,
        "loyalty": {"tiers": tier_counts, "thresholds": {"Platinum": cfg["TIER_PLATINUM"], "Gold": cfg["TIER_GOLD"],
                                                          "Silver": cfg["TIER_SILVER"]},
                    "top": top_loyal, "at_risk": at_risk, "churn_days": cfg["CHURN_RISK_DAYS"], "no_orders": no_orders},
    })


# =========================================================== Module 12: delay detection
@bp.get("/analytics/delays")
def delays():
    t = pd.Timestamp(today())
    warn = current_app.config["DELAY_WARNING_DAYS"]
    odf = orders_df(include_cancelled=False)
    cust = {r["id"]: r["name"] for r in db.query("SELECT id, name FROM customers")}
    if odf.empty:
        return jsonify({"has_data": False})
    info = {r["id"]: r for r in db.query("SELECT id, tracking_id FROM orders")}
    open_df = odf[odf["status"].isin(["Order Placed", "Processing", "Shipped", "Out for Delivery"])].copy()
    open_df["days_overdue"] = (t - open_df["expected_delivery"]).dt.days
    open_df["age"] = (t - open_df["order_date"].dt.normalize()).dt.days

    def row(r):
        return {"id": int(r["id"]), "order_number": r["order_number"], "customer": cust.get(int(r["customer_id"]), "?"),
                "status": r["status"], "tracking_id": info[int(r["id"])]["tracking_id"],
                "order_date": r["order_date"].strftime("%Y-%m-%d"), "expected": r["expected_delivery"].strftime("%Y-%m-%d"),
                "days_overdue": int(r["days_overdue"]), "age": int(r["age"]), "amount": _f(r["total_amount"])}

    delayed = open_df[open_df["days_overdue"] > 0].sort_values("days_overdue", ascending=False)
    due_soon = open_df[(open_df["days_overdue"] <= 0) & (open_df["days_overdue"] >= -warn)].sort_values("days_overdue", ascending=False)
    delivered = odf[odf["status"] == "Delivered"].dropna(subset=["delivered_date"]).copy()
    delivered["diff"] = (delivered["delivered_date"] - delivered["expected_delivery"]).dt.days
    delivered["transit"] = (delivered["delivered_date"] - delivered["order_date"].dt.normalize()).dt.days
    late = delivered[delivered["diff"] > 0]

    monthly = []
    if not delivered.empty:
        delivered["month"] = delivered["delivered_date"].dt.to_period("M")
        for p, grp in list(delivered.groupby("month"))[-12:]:
            monthly.append({"label": p.start_time.strftime("%b %y"), "delivered": int(len(grp)),
                            "late": int((grp["diff"] > 0).sum()),
                            "late_pct": round(float((grp["diff"] > 0).mean() * 100), 1)})
    recent = delivered.sort_values("delivered_date", ascending=False).head(15)
    comparison = [{"order_number": r["order_number"], "customer": cust.get(int(r["customer_id"]), "?"),
                   "expected": r["expected_delivery"].strftime("%Y-%m-%d"), "delivered": r["delivered_date"].strftime("%Y-%m-%d"),
                   "diff": int(r["diff"])} for _, r in recent.iterrows()]

    warnings = []
    if len(delayed):
        worst = delayed.iloc[0]
        warnings.append(f"{len(delayed)} order(s) are past their expected delivery date - the longest is "
                        f"{worst['order_number']} ({int(worst['days_overdue'])} days overdue).")
    if len(due_soon):
        warnings.append(f"{len(due_soon)} order(s) are due within {warn} day(s) and are not yet delivered.")
    stuck = open_df[(open_df["status"] == "Order Placed") & (open_df["age"] >= 2)]
    if len(stuck):
        warnings.append(f"{len(stuck)} order(s) have been waiting in 'Order Placed' for 2+ days - confirm and start processing.")

    return jsonify({
        "has_data": True,
        "stats": {"open_orders": int(len(open_df)), "delayed": int(len(delayed)),
                  "delayed_pct": round(len(delayed) / len(open_df) * 100, 1) if len(open_df) else 0,
                  "avg_days_overdue": round(float(delayed["days_overdue"].mean()), 1) if len(delayed) else 0,
                  "max_days_overdue": int(delayed["days_overdue"].max()) if len(delayed) else 0,
                  "due_soon": int(len(due_soon)), "delivered": int(len(delivered)), "delivered_late": int(len(late)),
                  "on_time_rate": round((1 - len(late) / len(delivered)) * 100, 1) if len(delivered) else None,
                  "avg_transit_days": round(float(delivered["transit"].mean()), 1) if len(delivered) else None,
                  "avg_late_days": round(float(late["diff"].mean()), 1) if len(late) else 0},
        "warnings": warnings,
        "delayed": [row(r) for _, r in delayed.iterrows()],
        "due_soon": [row(r) for _, r in due_soon.iterrows()],
        "pending": [row(r) for _, r in open_df.sort_values("age", ascending=False).iterrows()],
        "comparison": comparison, "monthly": monthly,
    })


# =========================================================== Module 9: AI prediction
@bp.get("/analytics/forecast")
def forecast():
    horizon = max(1, min(int(request.args.get("horizon", 3) or 3), 6))
    res = ai_prediction.forecast_sales(horizon)
    res["gemini_configured"] = gemini.is_configured()
    # stock cover for demand table
    if res.get("products", {}).get("items"):
        stock = {r["id"]: r["stock"] for r in db.query("SELECT id, stock FROM products")}
        for it in res["products"]["items"]:
            it["stock"] = stock.get(it["product_id"])
    return jsonify(res)


@bp.get("/analytics/ai-insights")
def ai_insights():
    if not gemini.is_configured():
        return jsonify({"source": "none", "configured": False,
                        "message": "Gemini is not configured. Add GEMINI_API_KEY to your .env file to enable AI commentary. "
                                   "The statistical insights above are always available."})
    res = ai_prediction.forecast_sales(3)
    if not res.get("available"):
        return jsonify({"source": "none", "configured": True, "message": res["reason"]})
    try:
        text = ai_prediction.ai_commentary(res)
        return jsonify({"source": "gemini", "configured": True, "text": text, "model": current_app.config["GEMINI_MODEL"]})
    except gemini.GeminiError as exc:
        return jsonify({"source": "error", "configured": True,
                        "message": f"Gemini is unavailable right now ({exc}). The statistical insights remain valid."})


# =========================================================== Module 10: recommendations
@bp.get("/recommendations")
def recommendations():
    out = {"popular": recommendation.popular(6), "trending": recommendation.trending(6),
           "together": recommendation.bought_together(8)}
    product_id = request.args.get("product_id")
    customer_id = request.args.get("customer_id")
    if product_id:
        out["related"] = recommendation.related(int(product_id), 6)
    if customer_id:
        out["customer"] = recommendation.for_customer(int(customer_id), 6)
    out["products"] = db.query("SELECT id, name FROM products WHERE is_active = 1 ORDER BY name")
    out["customers"] = db.query("SELECT id, name FROM customers ORDER BY name")
    return jsonify(out)
