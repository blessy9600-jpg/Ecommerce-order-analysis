"""Module 9 - Sales prediction.

HONESTY RULES
* Numbers are produced by transparent statistics (linear-trend regression) on the
  real order history - they are ESTIMATES, always returned in a separate
  "forecast" list and never mixed into "history".
* Gemini (if configured) only writes a plain-language commentary on those
  numbers. It never invents or changes figures.
* If there is not enough history the function says so instead of guessing.
"""
import json
import math
from datetime import datetime

import numpy as np
import pandas as pd

from utils import gemini
from utils.data import lines_df, monthly_revenue
from utils.helpers import inr, today

MIN_MONTHS = 4


def _trend_label(slope, mean):
    if mean <= 0:
        return "Stable"
    rel = slope / mean
    return "Rising" if rel > 0.03 else "Falling" if rel < -0.03 else "Stable"


def _fit(y):
    """Least-squares line through y. Returns slope, intercept, r2, residual std."""
    x = np.arange(len(y), dtype=float)
    slope, intercept = np.polyfit(x, y, 1)
    pred = slope * x + intercept
    ss_res = float(((y - pred) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    dof = max(len(y) - 2, 1)
    return float(slope), float(intercept), float(r2), math.sqrt(ss_res / dof)


def _backtest(y, holdout=3):
    """Fit on all but the last `holdout` months and compare with what really happened."""
    if len(y) < MIN_MONTHS + holdout:
        return None
    train, test = y[:-holdout], y[-holdout:]
    slope, intercept, _, _ = _fit(train)
    preds = np.array([max(0.0, slope * (len(train) + i) + intercept) for i in range(holdout)])
    mask = test > 0
    if not mask.any():
        return None
    mape = float((np.abs(preds[mask] - test[mask]) / test[mask]).mean() * 100)
    return {"mape": round(mape, 1), "months": holdout}


def forecast_sales(horizon=3, window=12):
    series = monthly_revenue()
    now_key = today().strftime("%Y-%m-01")
    complete = [m for m in series if m["key"] < now_key]
    partial = next((m for m in series if m["key"] == now_key), None)

    history = [{"label": m["label"], "key": m["key"], "revenue": m["revenue"], "orders": m["orders"],
                "partial": False} for m in complete[-24:]]
    if partial:
        history.append({"label": partial["label"], "key": partial["key"], "revenue": partial["revenue"],
                        "orders": partial["orders"], "partial": True})

    if len(complete) < MIN_MONTHS:
        return {"available": False, "history": history, "forecast": [], "products": _product_block(),
                "reason": f"At least {MIN_MONTHS} complete months of orders are needed to estimate the trend "
                          f"(found {len(complete)}). Keep adding orders and this page will start predicting.",
                "insights": []}

    used = complete[-window:]
    y = np.array([m["revenue"] for m in used], dtype=float)
    slope, intercept, r2, sd = _fit(y)
    last_period = pd.Period(used[-1]["key"], "M")
    forecast = []
    for i in range(1, horizon + 1):
        value = max(0.0, slope * (len(y) - 1 + i) + intercept)
        margin = 1.28 * sd * math.sqrt(1 + 1 / len(y) + ((len(y) - 1 + i) - (len(y) - 1) / 2) ** 2 /
                                         max(1.0, ((np.arange(len(y)) - (len(y) - 1) / 2) ** 2).sum()))
        p = last_period + i
        forecast.append({"label": p.start_time.strftime("%b %Y"), "key": p.start_time.strftime("%Y-%m-%d"),
                         "revenue": round(value, 2), "lower": round(max(0.0, value - margin), 2),
                         "upper": round(value + margin, 2)})
    mean = float(y.mean())
    stats = {
        "trend": _trend_label(slope, mean), "slope_per_month": round(slope, 2),
        "slope_pct_of_mean": round(slope / mean * 100, 1) if mean else 0.0, "r2": round(r2, 2),
        "months_used": len(y), "backtest": _backtest(y),
        "avg_month": round(mean, 2), "best_month": max(used, key=lambda m: m["revenue"])["label"],
    }
    products = _product_block()
    res = {
        "available": True,
        "method": "Linear-trend regression on monthly revenue (statistical estimate, 80% range shown)",
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "history": history, "forecast": forecast, "stats": stats, "products": products,
    }
    res["insights"] = statistical_insights(res)
    return res


def _product_block(months=6):
    """Per-product demand trend from monthly units of the last complete months."""
    ldf = lines_df()
    empty = {"available": False, "items": [], "rising": [], "falling": []}
    if ldf.empty:
        return empty
    ldf["month"] = ldf["sale_date"].dt.to_period("M")
    current = pd.Period(today(), "M")
    ldf = ldf[ldf["month"] < current]
    if ldf.empty:
        return empty
    last = ldf["month"].max()
    periods = pd.period_range(last - (months - 1), last, freq="M")
    pivot = ldf.pivot_table(index="product_id", columns="month", values="quantity", aggfunc="sum", fill_value=0)
    pivot = pivot.reindex(columns=periods, fill_value=0)
    names = ldf.drop_duplicates("product_id").set_index("product_id")[["product_name", "category"]]
    items = []
    for pid, row in pivot.iterrows():
        y = row.to_numpy(dtype=float)
        if (y > 0).sum() < 3:
            continue
        slope, intercept, _, _ = _fit(y)
        next_units = max(0.0, slope * len(y) + intercept)
        recent = float(y[-3:].mean())
        earlier = float(y[:3].mean())
        mean = float(y.mean())
        rel = slope / mean if mean else 0
        trend = "Increasing" if rel > 0.08 else "Decreasing" if rel < -0.08 else "Stable"
        items.append({
            "product_id": int(pid), "name": names.loc[pid, "product_name"], "category": names.loc[pid, "category"],
            "units_by_month": [int(v) for v in y], "recent_avg": round(recent, 1), "earlier_avg": round(earlier, 1),
            "forecast_next_month": round(next_units, 1),
            "change_pct": round((recent - earlier) / earlier * 100, 1) if earlier else None,
            "trend": trend, "low_volume": bool(mean < 3),
        })
    items.sort(key=lambda r: r["forecast_next_month"], reverse=True)
    rising = sorted((i for i in items if i["trend"] == "Increasing"),
                    key=lambda r: r["change_pct"] if r["change_pct"] is not None else 0, reverse=True)[:5]
    falling = sorted((i for i in items if i["trend"] == "Decreasing"),
                     key=lambda r: r["change_pct"] if r["change_pct"] is not None else 0)[:5]
    return {"available": bool(items), "months": [p.start_time.strftime("%b %y") for p in periods],
            "items": items, "rising": rising, "falling": falling}


def statistical_insights(res):
    out = []
    s, f = res["stats"], res["forecast"]
    if f:
        out.append(f"Estimated revenue for {f[0]['label']}: {inr(f[0]['revenue'])} "
                   f"(likely between {inr(f[0]['lower'])} and {inr(f[0]['upper'])}).")
    direction = {"Rising": "growing", "Falling": "shrinking", "Stable": "roughly flat"}[s["trend"]]
    out.append(f"Monthly revenue is {direction}: the trend line moves by {inr(abs(s['slope_per_month']))} per month "
               f"({abs(s['slope_pct_of_mean'])}% of the average month) over the last {s['months_used']} months.")
    if s["r2"] < 0.3:
        out.append("The trend explains little of the month-to-month variation (R² "
                   f"{s['r2']}), so treat the forecast as a rough guide - seasonality or one-off spikes matter.")
    if s["backtest"]:
        out.append(f"Back-test: on the last {s['backtest']['months']} known months this method was off by "
                   f"{s['backtest']['mape']}% on average.")
    p = res["products"]
    if p.get("rising"):
        out.append("Demand is increasing for: " + ", ".join(r["name"] for r in p["rising"][:3]) + ".")
    if p.get("falling"):
        out.append("Demand is decreasing for: " + ", ".join(r["name"] for r in p["falling"][:3]) +
                   " - consider promotions or reduced restocking.")
    return out


def ai_commentary(res):
    """Ask Gemini for a short commentary on the *already computed* numbers."""
    facts = {
        "history_last_months": [{"month": h["label"], "revenue": h["revenue"]} for h in res["history"][-8:] if not h["partial"]],
        "forecast_estimates": [{"month": f["label"], "revenue": f["revenue"], "low": f["lower"], "high": f["upper"]}
                               for f in res["forecast"]],
        "trend": res["stats"],
        "demand_rising": [r["name"] for r in res["products"].get("rising", [])],
        "demand_falling": [r["name"] for r in res["products"].get("falling", [])],
    }
    system = ("You are a careful e-commerce business analyst. Use ONLY the numbers in the JSON. "
              "Never invent figures. Say clearly that forecasts are statistical estimates, not guarantees. "
              "Currency is Indian rupees.")
    prompt = ("Write 4-5 short bullet points (each under 30 words): what the trend means, the outlook for the next "
              "months, and 2 concrete actions for the store owner.\n\nDATA:\n" + json.dumps(facts, default=str))
    return gemini.generate(prompt, system=system, temperature=0.3)
