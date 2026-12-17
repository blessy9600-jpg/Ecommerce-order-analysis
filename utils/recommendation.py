"""Module 10 - Smart product recommendations built purely from purchase data.

Algorithms
* Popular       : units sold (all time)
* Trending      : units in the last 30 days vs the 30 days before
* Bought together : co-occurrence of products inside the same order (support + lift)
* Related       : cosine similarity of co-purchases for one product
* For a customer: collaborative filtering - customers with similar baskets
                  (Jaccard similarity) vote for products the customer hasn't bought,
                  falling back to popular products from their favourite categories.
"""
from collections import Counter, defaultdict
from datetime import timedelta
from itertools import combinations
from math import sqrt

import db
from utils.data import lines_df
from utils.helpers import today


def _catalog():
    rows = db.query("SELECT p.id, p.name, c.name AS category, p.price, p.stock, p.is_active FROM products p "
                    "JOIN categories c ON c.id = p.category_id")
    return {r["id"]: {"id": r["id"], "name": r["name"], "category": r["category"], "price": float(r["price"]),
                      "stock": r["stock"], "available": bool(r["is_active"]) and r["stock"] > 0} for r in rows}


def _baskets(ldf):
    baskets = defaultdict(set)
    for oid, pid in zip(ldf["order_id"], ldf["product_id"]):
        baskets[int(oid)].add(int(pid))
    return baskets


def popular(limit=6):
    ldf = lines_df()
    cat = _catalog()
    if ldf.empty:
        return []
    g = ldf.groupby("product_id").agg(units=("quantity", "sum"), revenue=("revenue", "sum")).sort_values("units", ascending=False)
    out = []
    for pid, r in g.iterrows():
        p = cat.get(int(pid))
        if p and p["available"]:
            out.append({**p, "units": int(r["units"]), "revenue": round(float(r["revenue"]), 2),
                        "reason": f"{int(r['units'])} units sold"})
        if len(out) >= limit:
            break
    return out


def trending(limit=6, days=30):
    ldf = lines_df()
    cat = _catalog()
    if ldf.empty:
        return []
    t = today()
    recent_start = t - timedelta(days=days - 1)
    prev_start = recent_start - timedelta(days=days)
    dates = ldf["sale_date"].dt.date
    recent = ldf[dates >= recent_start].groupby("product_id")["quantity"].sum()
    prev = ldf[(dates >= prev_start) & (dates < recent_start)].groupby("product_id")["quantity"].sum()
    out = []
    for pid, units in recent.items():
        before = float(prev.get(pid, 0))
        if units < 2:
            continue
        growth = ((units - before) / before * 100) if before else 100.0
        p = cat.get(int(pid))
        if p and p["available"]:
            out.append({**p, "units": int(units), "previous_units": int(before), "growth": round(growth, 1),
                        "reason": f"{int(units)} sold in the last {days} days vs {int(before)} before"
                                  f" ({'+' if growth >= 0 else ''}{round(growth)}%)"})
    out.sort(key=lambda r: (r["growth"], r["units"]), reverse=True)
    return out[:limit]


def bought_together(limit=8):
    ldf = lines_df()
    cat = _catalog()
    baskets = _baskets(ldf) if not ldf.empty else {}
    single, pairs = Counter(), Counter()
    for items in baskets.values():
        single.update(items)
        for a, b in combinations(sorted(items), 2):
            pairs[(a, b)] += 1
    n = len(baskets)
    out = []
    for (a, b), c in pairs.most_common():
        if c < 2 or a not in cat or b not in cat:
            continue
        lift = (c / n) / ((single[a] / n) * (single[b] / n)) if n else 0
        out.append({"a": cat[a]["name"], "b": cat[b]["name"], "a_id": a, "b_id": b, "orders": c,
                    "confidence_a": round(c / single[a] * 100, 1), "lift": round(lift, 2)})
        if len(out) >= limit:
            break
    return out


def related(product_id, limit=6):
    ldf = lines_df()
    cat = _catalog()
    if product_id not in cat:
        return []
    baskets = _baskets(ldf) if not ldf.empty else {}
    single, co = Counter(), Counter()
    for items in baskets.values():
        single.update(items)
        if product_id in items:
            co.update(items - {product_id})
    scored = []
    for pid, c in co.items():
        p = cat.get(pid)
        if p and p["available"]:
            score = c / sqrt(single[product_id] * single[pid])
            scored.append({**p, "score": round(score, 3), "reason": f"Bought together in {c} order{'s' if c != 1 else ''}"})
    scored.sort(key=lambda r: r["score"], reverse=True)
    out = scored[:limit]
    if len(out) < limit:   # fill with best sellers from the same category
        have = {r["id"] for r in out} | {product_id}
        same = [p for p in popular(50) if p["category"] == cat[product_id]["category"] and p["id"] not in have]
        for p in same[: limit - len(out)]:
            out.append({**p, "score": 0, "reason": f"Popular in {p['category']}"})
    return out


def for_customer(customer_id, limit=6):
    ldf = lines_df()
    cat = _catalog()
    if ldf.empty:
        return {"based_on": [], "items": popular(limit), "note": "No purchase history yet - showing best sellers."}
    mine = ldf[ldf["customer_id"] == customer_id]
    if mine.empty:
        return {"based_on": [], "items": popular(limit), "note": "This customer has no purchases yet - showing best sellers."}
    have = set(int(p) for p in mine["product_id"])
    by_customer = ldf.groupby("customer_id")["product_id"].apply(lambda s: set(int(x) for x in s))
    votes, voters = Counter(), defaultdict(int)
    for other, items in by_customer.items():
        if other == customer_id:
            continue
        sim = len(have & items) / len(have | items)
        if sim <= 0:
            continue
        for pid in items - have:
            votes[pid] += sim
            voters[pid] += 1
    items = []
    for pid, score in votes.most_common():
        p = cat.get(pid)
        if p and p["available"]:
            items.append({**p, "score": round(score, 3),
                          "reason": f"Bought by {voters[pid]} customer{'s' if voters[pid] != 1 else ''} with similar taste"})
        if len(items) >= limit:
            break
    if len(items) < limit:
        fav = mine.groupby("category")["quantity"].sum().sort_values(ascending=False).index.tolist()
        seen = have | {i["id"] for i in items}
        for p in popular(60):
            if p["id"] not in seen and p["category"] in fav[:2]:
                items.append({**p, "score": 0, "reason": f"Popular in {p['category']}, a category this customer buys often"})
                seen.add(p["id"])
            if len(items) >= limit:
                break
    return {"based_on": [cat[p]["name"] for p in sorted(have) if p in cat][:8], "items": items, "note": None}
