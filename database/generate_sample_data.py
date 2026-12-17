"""Generate realistic, internally consistent sample data for ecommerce_analysis.

* 18 customers, 25 products in 6 categories, ~150-200 orders over ~13 months
* Every order has items, a payment, delivery-tracking events and sales_history rows
* Stock levels are produced by *simulating* the inventory history, so the
  inventory table, products.stock and the orders always agree.

Dates are relative to an "anchor" date (normally today), so the demo data always
looks current:   python generate_sample_data.py [--anchor YYYY-MM-DD]

init_db.py calls build_sql() directly; this script just writes sample_data.sql
for people who prefer to import the file manually in MySQL Workbench.
"""
import argparse
import math
import random
from datetime import date, datetime, time, timedelta
from pathlib import Path

from werkzeug.security import generate_password_hash

STATUSES = ["Order Placed", "Processing", "Shipped", "Out for Delivery", "Delivered"]
DEMO_USERNAME = "admin"
DEMO_PASSWORD = "Admin@123"

CATEGORIES = [
    (1, "Electronics", "Audio, wearables and accessories"),
    (2, "Fashion", "Clothing, footwear and accessories"),
    (3, "Home & Kitchen", "Appliances and home essentials"),
    (4, "Beauty & Personal Care", "Skin care, hair care and fragrances"),
    (5, "Sports & Fitness", "Fitness gear and sports equipment"),
    (6, "Books & Stationery", "Books and office supplies"),
]

# id, name, category, price, cost, popularity, trend(-1 falling, 0 flat, +1 rising), reorder level
PRODUCTS = [
    (1, "Wireless Earbuds", 1, 2499, 1500, 9, 1, 15),
    (2, "Smart Watch", 1, 4999, 3200, 6, 1, 10),
    (3, "Bluetooth Speaker", 1, 1999, 1200, 7, 0, 12),
    (4, "Power Bank 20000mAh", 1, 1799, 1100, 7, 0, 15),
    (5, "USB-C Fast Charger", 1, 999, 550, 8, 0, 20),
    (6, "Men's Casual Shirt", 2, 1299, 700, 7, 0, 20),
    (7, "Women's Cotton Kurti", 2, 999, 520, 8, 1, 20),
    (8, "Running Shoes", 2, 3499, 2000, 6, 0, 12),
    (9, "Denim Jacket", 2, 2799, 1600, 4, -1, 10),
    (10, "Leather Wallet", 2, 799, 380, 6, -1, 15),
    (11, "Air Fryer", 3, 5999, 3900, 4, 1, 8),
    (12, "Non-stick Cookware Set", 3, 2999, 1700, 5, 0, 10),
    (13, "Electric Kettle", 3, 1299, 750, 6, 0, 15),
    (14, "Cotton Bedsheet Set", 3, 1499, 800, 5, 0, 15),
    (15, "Vitamin C Serum", 4, 699, 300, 8, 1, 25),
    (16, "Herbal Shampoo", 4, 449, 200, 7, 0, 25),
    (17, "Eau de Parfum 100ml", 4, 1599, 800, 4, -1, 12),
    (18, "Gentle Face Wash", 4, 299, 120, 8, 0, 30),
    (19, "Yoga Mat", 5, 899, 450, 5, -1, 15),
    (20, "Dumbbell Set 10kg", 5, 2499, 1500, 4, 0, 10),
    (21, "Badminton Racket Pair", 5, 1299, 700, 4, 0, 12),
    (22, "Steel Water Bottle", 5, 499, 220, 7, 0, 25),
    (23, "Python Programming Book", 6, 599, 300, 5, 1, 15),
    (24, "Premium Notebook Pack", 6, 299, 120, 7, 0, 30),
    (25, "Gel Pen Set (20)", 6, 199, 80, 6, 0, 30),
]
INACTIVE_PRODUCT_ID = 25
FORCE_LOW = {5: 6, 13: 4, 22: 9}          # product id -> stock after a "stock count"
FORCE_OUT = {10: 0, 17: 0}

# id, name, email, phone seed, city, weight, joins (day offset from start), forced order offsets (days ago)
CUSTOMERS = [
    (1, "Aarav Sharma", "aarav.sharma@example.com", "Delhi", 10, -20, None),
    (2, "Priya Patel", "priya.patel@example.com", "Ahmedabad", 5, 10, None),
    (3, "Rohan Mehta", "rohan.mehta@example.com", "Mumbai", 8, -15, None),
    (4, "Ananya Iyer", "ananya.iyer@example.com", "Chennai", 6, 0, None),
    (5, "Vikram Singh", "vikram.singh@example.com", "Jaipur", 4, 40, None),
    (6, "Sneha Reddy", "sneha.reddy@example.com", "Hyderabad", 4, 25, None),
    (7, "Arjun Nair", "arjun.nair@example.com", "Kochi", 2, 90, None),
    (8, "Kavya Menon", "kavya.menon@example.com", "Bengaluru", 9, -10, None),
    (9, "Rahul Verma", "rahul.verma@example.com", "Lucknow", 2, 120, None),
    (10, "Meera Joshi", "meera.joshi@example.com", "Pune", 4, 60, None),
    (11, "Siddharth Rao", "siddharth.rao@example.com", "Bengaluru", 4, 75, None),
    (12, "Neha Gupta", "neha.gupta@example.com", "Delhi", 7, -5, None),
    (13, "Karthik Subramanian", "karthik.s@example.com", "Coimbatore", 2, 150, None),
    (14, "Pooja Desai", "pooja.desai@example.com", "Surat", 2, 180, None),
    (15, "Aditya Kulkarni", "aditya.kulkarni@example.com", "Pune", 0, 0, [3]),
    (16, "Ishita Banerjee", "ishita.banerjee@example.com", "Kolkata", 0, 0, [12, 2]),
    (17, "Manish Tiwari", "manish.tiwari@example.com", "Bhopal", 0, 0, [330, 250]),
    (18, "Divya Choudhary", "divya.choudhary@example.com", "Chandigarh", 0, 0, [300, 140]),
]
STREETS = ["MG Road", "Park Street", "Lake View Colony", "Gandhi Nagar", "Residency Road",
           "Civil Lines", "Nehru Place", "Brigade Layout", "Sector 14", "Station Road"]
COURIERS = ["BlueDart", "Delhivery", "Ecom Express", "DTDC", "India Post"]
METHODS = [("UPI", 35), ("Credit Card", 20), ("Debit Card", 15), ("Net Banking", 10), ("Cash on Delivery", 20)]


def q(v):
    """SQL literal."""
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "1" if v else "0"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, datetime):
        return "'" + v.strftime("%Y-%m-%d %H:%M:%S") + "'"
    if isinstance(v, date):
        return "'" + v.strftime("%Y-%m-%d") + "'"
    s = str(v)
    assert "\\" not in s
    return "'" + s.replace("'", "''") + "'"


def insert(table, cols, rows, batch=40):
    out = []
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        values = ",\n  ".join("(" + ", ".join(q(v) for v in r) + ")" for r in chunk)
        out.append(f"INSERT INTO {table} ({', '.join(cols)}) VALUES\n  {values};")
    return "\n".join(out)


def poisson(lam, rng):
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        k += 1
        p *= rng.random()
        if p <= limit:
            return k - 1


def weighted(rng, pairs):
    total = sum(w for _, w in pairs)
    r = rng.random() * total
    acc = 0
    for item, w in pairs:
        acc += w
        if r <= acc:
            return item
    return pairs[-1][0]


def pick_status(age, rng):
    table = (
        [("Delivered", 91), ("Cancelled", 9)] if age >= 25 else
        [("Delivered", 72), ("Cancelled", 7), ("Out for Delivery", 7), ("Shipped", 8), ("Processing", 6)] if age >= 12 else
        [("Delivered", 30), ("Out for Delivery", 20), ("Shipped", 28), ("Processing", 14), ("Cancelled", 5), ("Order Placed", 3)] if age >= 6 else
        [("Delivered", 5), ("Out for Delivery", 12), ("Shipped", 30), ("Processing", 33), ("Order Placed", 15), ("Cancelled", 5)] if age >= 2 else
        [("Order Placed", 55), ("Processing", 35), ("Shipped", 5), ("Cancelled", 5)]
    )
    return weighted(rng, table)


def build_sql(anchor=None, seed=42):
    rng = random.Random(seed)
    anchor = anchor or date.today()
    now_cap = datetime.combine(anchor, time(23, 0))
    start = anchor - timedelta(days=400)
    span = (anchor - start).days

    # ------------------------------------------------------------ customers
    customers = []
    for cid, name, email, city, weight, join_off, forced in CUSTOMERS:
        phone = "9" + "".join(str(rng.randint(0, 9)) for _ in range(9))
        addr = f"{rng.randint(4, 260)}, {rng.choice(STREETS)}, {city}"
        if forced:
            joined = datetime.combine(anchor - timedelta(days=max(forced) + rng.randint(1, 5)), time(10, 0))
        else:
            joined = datetime.combine(start + timedelta(days=join_off), time(rng.randint(9, 20), rng.randint(0, 59)))
        customers.append(dict(id=cid, name=name, email=email, phone=phone, city=city, address=addr,
                              weight=weight, joined=joined, forced=forced))

    # ------------------------------------------------------------ order slots
    slots = []  # (datetime, customer_id)
    for i in range(span):
        day = start + timedelta(days=i)
        seasonal = 1.55 if day.month in (10, 11, 12) else 1.0
        weekend = 1.2 if day.weekday() >= 5 else 1.0
        lam = (0.20 + 0.0007 * i) * seasonal * weekend
        for _ in range(poisson(lam, rng)):
            dt = datetime.combine(day, time(rng.randint(8, 22), rng.randint(0, 59), rng.randint(0, 59)))
            eligible = [(c["id"], c["weight"]) for c in customers if c["weight"] > 0 and c["joined"] <= dt]
            if eligible:
                slots.append((dt, weighted(rng, eligible)))
    for c in customers:
        for days_ago in c["forced"] or []:
            dt = datetime.combine(anchor - timedelta(days=days_ago), time(rng.randint(9, 21), rng.randint(0, 59)))
            slots.append((dt, c["id"]))
    slots = sorted((s for s in slots if s[0] <= now_cap), key=lambda s: s[0])

    # ------------------------------------------------------------ orders
    prod = {p[0]: dict(id=p[0], name=p[1], cat=p[2], price=p[3], cost=p[4], pop=p[5], trend=p[6], reorder=p[7])
            for p in PRODUCTS}
    orders, items, payments, tracking, sales, events = [], [], [], [], [], []
    used_tracking = set()
    for idx, (dt, cust_id) in enumerate(slots, start=1):
        progress = (dt.date() - start).days / span
        weights = [(pid, p["pop"] * max(0.15, 1 + p["trend"] * (progress - 0.5) * 1.4)) for pid, p in prod.items()]
        k = weighted(rng, [(1, 50), (2, 35), (3, 15)])
        chosen = []
        while len(chosen) < k:
            pid = weighted(rng, weights)
            if pid not in chosen:
                chosen.append(pid)
        lines = []
        for pid in chosen:
            price = prod[pid]["price"]
            qty = rng.choice([1, 1, 2, 3, 4]) if price < 600 else rng.choice([1, 1, 1, 2, 3]) if price < 2000 else rng.choice([1, 1, 1, 2])
            lines.append((pid, qty, price))
        total = sum(q_ * p_ for _, q_, p_ in lines)

        age = (anchor - dt.date()).days
        status = pick_status(age, rng)
        expected = dt.date() + timedelta(days=rng.randint(4, 7))
        delivered = None
        if status == "Delivered":
            delivered = expected + timedelta(days=rng.choice([-2, -1, 0, 0, 0, 1, 1, 2, 3]))
            delivered = min(max(delivered, dt.date() + timedelta(days=2)), anchor)
        tid = None
        while tid is None or tid in used_tracking:
            tid = f"TRK{rng.randint(10**8, 10**9 - 1)}"
        used_tracking.add(tid)
        cust = customers[cust_id - 1]
        orders.append((idx, f"ORD-{1000 + idx}", cust_id, dt, status, round(total, 2), tid, expected, delivered,
                       cust["address"], None))

        for pid, qty, price in lines:
            items.append((idx, pid, qty, price))
            if status != "Cancelled":
                sales.append((idx, pid, dt, qty, round(qty * price, 2),
                              round(qty * (price - prod[pid]["cost"]), 2)))

        # payment
        method = weighted(rng, METHODS)
        if status == "Cancelled":
            pstatus = "Cancelled" if method == "Cash on Delivery" else "Refunded"
        elif status == "Delivered":
            pstatus = "Paid"
        else:
            pstatus = "Pending" if method == "Cash on Delivery" else "Paid"
        paid_at = None
        if pstatus in ("Paid", "Refunded"):
            paid_at = (datetime.combine(delivered, time(15, 0)) if (method == "Cash on Delivery" and delivered)
                       else dt + timedelta(minutes=rng.randint(1, 9)))
        payments.append((idx, method, round(total, 2), pstatus, paid_at))

        # tracking timeline
        courier = rng.choice(COURIERS)
        notes = {
            "Order Placed": "Order placed and payment received" if pstatus == "Paid" else "Order placed",
            "Processing": "Order confirmed and being packed",
            "Shipped": f"Shipped via {courier}",
            "Out for Delivery": "Out for delivery with local agent",
            "Delivered": "Delivered successfully",
        }
        times = [dt]
        if status == "Cancelled":
            tracking.append((idx, "Order Placed", notes["Order Placed"], dt))
            tracking.append((idx, "Cancelled", "Order cancelled", min(dt + timedelta(hours=rng.randint(1, 30)), now_cap)))
        else:
            upto = STATUSES.index(status)
            prev = dt
            for s_i in range(upto + 1):
                if s_i == 0:
                    ts = dt
                elif status == "Delivered" and s_i == 4:
                    ts = datetime.combine(delivered, time(rng.randint(11, 19), rng.randint(0, 59)))
                elif status == "Delivered" and s_i == 3:
                    ts = datetime.combine(delivered, time(8, rng.randint(0, 59)))
                else:
                    ts = prev + timedelta(hours=rng.randint(5, 30))
                ts = min(max(ts, prev), now_cap)
                tracking.append((idx, STATUSES[s_i], notes[STATUSES[s_i]], ts))
                prev = ts

        # inventory events
        events.append((dt, 0, "order", idx, lines))
        if status == "Cancelled":
            cancel_ts = tracking[-1][3]
            events.append((cancel_ts, 1, "cancel", idx, lines))

    # ------------------------------------------------------------ inventory simulation
    stock = {pid: rng.randint(110, 180) for pid in prod}
    inventory = []
    opening = start - timedelta(days=1)
    for pid in prod:
        inventory.append([pid, None, stock[pid], stock[pid], "Opening stock",
                          datetime.combine(opening, time(9, 0))])
    pending = []  # (time, pid, qty)

    def flush(upto):
        for item in sorted([p for p in pending if p[0] <= upto]):
            pending.remove(item)
            t, pid_, qty_ = item
            stock[pid_] += qty_
            inventory.append([pid_, None, qty_, stock[pid_], "Restocked from supplier", t])

    for t, _, kind, oid, lines in sorted(events, key=lambda e: (e[0], e[1])):
        flush(t)
        order_no = f"ORD-{1000 + oid}"
        for pid, qty, _ in lines:
            if kind == "order":
                if stock[pid] < qty:  # emergency restock so history never goes negative
                    refill = rng.randint(80, 120)
                    stock[pid] += refill
                    inventory.append([pid, None, refill, stock[pid], "Restocked from supplier",
                                      t - timedelta(minutes=30)])
                stock[pid] -= qty
                inventory.append([pid, oid, -qty, stock[pid], f"Order {order_no} placed", t])
                if stock[pid] <= prod[pid]["reorder"] and not any(p[1] == pid for p in pending) and rng.random() < 0.7:
                    pending.append((t + timedelta(days=rng.randint(1, 3), hours=3), pid, rng.randint(70, 130)))
            else:
                stock[pid] += qty
                inventory.append([pid, oid, qty, stock[pid], f"Order {order_no} cancelled - stock restored", t])
    flush(now_cap)

    adjust_time = datetime.combine(anchor - timedelta(days=1), time(18, 0))
    for target_map, why in ((FORCE_LOW, "Stock count adjustment (damaged / missing units)"),
                            (FORCE_OUT, "Stock count adjustment - sold out")):
        for pid, target in target_map.items():
            diff = target - stock[pid]
            if diff != 0:
                stock[pid] = target
                inventory.append([pid, None, diff, target, why, adjust_time])
    inventory.sort(key=lambda r: r[5])

    # ------------------------------------------------------------ activity & notifications
    last = orders[-6:]
    activity = [(1, "create", "order", o[0], f"Created order {o[1]}", o[3]) for o in last]
    activity += [(1, "update", "product", 19, "Updated product Yoga Mat", anchor_dt(anchor, 2, 11)),
                 (1, "stock", "product", 5, "Adjusted stock for USB-C Fast Charger", adjust_time),
                 (1, "login", "admin", 1, "Admin signed in", anchor_dt(anchor, 0, 9))]
    activity.sort(key=lambda r: r[5])
    notifications = [(f"new:{o[0]}", "order", f"New order {o[1]} received", f"/orders?open={o[0]}", 0, o[3])
                     for o in orders[-3:]]

    # ------------------------------------------------------------ assemble SQL
    parts = [
        f"-- Sample data for ecommerce_analysis (anchor date {anchor}).",
        f"-- Demo login:  {DEMO_USERNAME} / {DEMO_PASSWORD}",
        "USE ecommerce_analysis;", "",
        insert("admin", ["id", "username", "full_name", "email", "password_hash", "default_range",
                         "recent_orders_count", "theme", "created_at"],
               [(1, DEMO_USERNAME, "Administrator", "admin@orderpulse.local",
                 generate_password_hash(DEMO_PASSWORD), "30", 8, "dark", start)]),
        insert("categories", ["id", "name", "description", "created_at"],
               [(c[0], c[1], c[2], start - timedelta(days=30)) for c in CATEGORIES]),
        insert("customers", ["id", "name", "email", "phone", "address", "city", "created_at"],
               [(c["id"], c["name"], c["email"], c["phone"], c["address"], c["city"], c["joined"]) for c in customers]),
        insert("products", ["id", "name", "category_id", "price", "cost_price", "stock", "reorder_level",
                            "image", "description", "is_active", "created_at"],
               [(p["id"], p["name"], p["cat"], float(p["price"]), float(p["cost"]), stock[p["id"]], p["reorder"],
                 None, f"{p['name']} - quality product from our catalogue.",
                 0 if p["id"] == INACTIVE_PRODUCT_ID else 1, start - timedelta(days=20)) for p in prod.values()]),
        insert("orders", ["id", "order_number", "customer_id", "order_date", "status", "total_amount", "tracking_id",
                          "expected_delivery", "delivered_date", "shipping_address", "notes"], orders),
        insert("order_items", ["order_id", "product_id", "quantity", "unit_price"], [(i[0], i[1], i[2], float(i[3])) for i in items]),
        insert("payments", ["order_id", "method", "amount", "status", "paid_at"], payments),
        insert("delivery_tracking", ["order_id", "status", "note", "updated_at"], tracking),
        insert("sales_history", ["order_id", "product_id", "sale_date", "quantity", "revenue", "profit"], sales),
        insert("inventory", ["product_id", "order_id", "change_qty", "stock_after", "reason", "created_at"], inventory),
        insert("activity_log", ["admin_id", "action", "entity", "entity_id", "description", "created_at"], activity),
        insert("notifications", ["ref_key", "type", "message", "link", "is_read", "created_at"], notifications),
    ]
    return "\n\n".join(parts) + "\n"


def anchor_dt(anchor, days_ago, hour):
    return datetime.combine(anchor - timedelta(days=days_ago), time(hour, 0))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--anchor", help="YYYY-MM-DD (default: today)")
    args = ap.parse_args()
    anchor_date = datetime.strptime(args.anchor, "%Y-%m-%d").date() if args.anchor else date.today()
    out = Path(__file__).with_name("sample_data.sql")
    out.write_text(build_sql(anchor_date), encoding="utf-8")
    print(f"Wrote {out}")
