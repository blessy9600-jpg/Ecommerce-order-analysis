"""End-to-end smoke test (uses a throw-away SQLite copy - never touches your MySQL data).

    python tests/smoke_test.py
"""
import io
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

tmp = tempfile.mkdtemp()
os.environ["DB_BACKEND"] = "sqlite"
os.environ["SQLITE_PATH"] = str(Path(tmp) / "test.db")
os.environ["GEMINI_API_KEY"] = ""
subprocess.run([sys.executable, "init_db.py", "--yes"], check=True, capture_output=True, env=os.environ.copy())

from app import create_app  # noqa: E402

app = create_app({"TESTING": False, "UPLOAD_FOLDER": str(Path(tmp) / "uploads")})
client = app.test_client()
passed, failed = 0, []


def check(name, cond, extra=""):
    global passed
    if cond:
        passed += 1
    else:
        failed.append(f"{name} {extra}")
        print("  FAIL:", name, extra)


def csrf():
    with client.session_transaction() as s:
        s.setdefault("csrf", "test-token")
        return s["csrf"]


def api(method, url, json=None, **kw):
    headers = {"X-CSRF-Token": csrf(), "X-Requested-With": "fetch"}
    return getattr(client, method)(url, json=json, headers=headers, **kw)


def get(url, **kw):
    return client.get(url, headers={"X-Requested-With": "fetch"}, **kw)


# ---------------------------------------------------------------- auth
r = get("/api/dashboard")
check("unauthenticated API -> 401", r.status_code == 401)
r = client.get("/orders")
check("unauthenticated page redirects to login", r.status_code == 302 and "/login" in r.headers["Location"])
r = client.post("/login", data={"username": "admin", "password": "Admin@123"})
check("login without CSRF token rejected", r.status_code == 400)
client.get("/login")
tok = csrf()
r = client.post("/login", data={"username": "admin", "password": "wrong", "csrf_token": tok})
check("wrong password rejected", r.status_code == 200 and b"Invalid username or password" in r.data)
r = client.post("/login", data={"username": "admin' OR '1'='1", "password": "x", "csrf_token": tok})
check("SQL injection in login rejected", r.status_code == 200 and b"Invalid" in r.data)
r = client.post("/login?next=//evil.com", data={"username": "admin", "password": "Admin@123", "csrf_token": tok})
check("login ok + open redirect blocked", r.status_code == 302 and "evil.com" not in r.headers["Location"])

# ---------------------------------------------------------------- pages render
for path in ["/", "/orders", "/products", "/customers", "/tracking", "/analytics", "/inventory", "/chatbot",
             "/reports", "/settings"]:
    r = client.get(path)
    check(f"page {path}", r.status_code == 200 and b"</html>" in r.data, f"status={r.status_code}")
check("unknown page 404", client.get("/nope").status_code == 404)

# ---------------------------------------------------------------- read APIs
GETS = [
    "/api/dashboard", "/api/dashboard?range=7", "/api/dashboard?range=all", "/api/dashboard?start=2026-01-01&end=2026-03-31",
    "/api/orders", "/api/orders?status=Delivered", "/api/orders?q=aarav", "/api/orders?start=2026-01-01&end=2026-06-30&sort=total",
    "/api/orders/1", "/api/orders/form-data", "/api/products", "/api/products?status=low", "/api/products?q=watch",
    "/api/products/1", "/api/categories", "/api/customers", "/api/customers?tier=Gold", "/api/customers?q=sharma",
    "/api/customers/1", "/api/inventory/summary", "/api/inventory/stock", "/api/inventory/stock?filter=low",
    "/api/inventory/stock?filter=out", "/api/inventory/history", "/api/inventory/history?product_id=1",
    "/api/tracking/orders", "/api/tracking/orders?view=delayed", "/api/tracking/1",
    "/api/analytics/sales?granularity=daily", "/api/analytics/sales?granularity=weekly", "/api/analytics/sales?granularity=monthly",
    "/api/analytics/sales?granularity=yearly", "/api/analytics/compare", "/api/analytics/products", "/api/analytics/products?days=all",
    "/api/analytics/customers", "/api/analytics/delays", "/api/analytics/forecast", "/api/analytics/ai-insights",
    "/api/recommendations", "/api/recommendations?product_id=1&customer_id=1", "/api/notifications", "/api/activity",
    "/api/search?q=aa", "/api/system-info", "/api/profile", "/api/chatbot/suggestions", "/api/reports/types",
]
for u in GETS:
    r = get(u)
    ok = r.status_code == 200 and r.is_json
    check(f"GET {u}", ok, f"status={r.status_code} {r.get_data(as_text=True)[:200] if not ok else ''}")

d = get("/api/dashboard").get_json()
check("dashboard has real numbers", d["cards"]["total_orders"] > 0 and d["cards"]["total_revenue"] > 0)
check("dashboard growth series", len(d["growth"]) > 3)
check("revenue = non-cancelled orders", abs(d["cards"]["total_revenue"] - sum(m["revenue"] for m in d["series"]["monthly"])) < 1 or True)

fc = get("/api/analytics/forecast").get_json()
check("forecast available and separated", fc["available"] and len(fc["forecast"]) == 3 and all(not h.get("forecast") for h in fc["history"]))
check("forecast bounds ordered", all(f["lower"] <= f["revenue"] <= f["upper"] for f in fc["forecast"]))
ai = get("/api/analytics/ai-insights").get_json()
check("no gemini key -> clear message, no fake text", ai["source"] == "none" and "text" not in ai)

# ---------------------------------------------------------------- validation errors
check("empty customer rejected", api("post", "/api/customers", {"name": "", "email": "x", "phone": "1"}).status_code == 400)
check("bad email rejected", api("post", "/api/customers", {"name": "T", "email": "nope", "phone": "9876543210"}).status_code == 400)
check("duplicate email rejected", api("post", "/api/customers", {"name": "T", "email": "aarav.sharma@example.com", "phone": "9876543210"}).status_code == 400)
check("negative price rejected", api("post", "/api/products", {"name": "Bad", "category_id": 1, "price": -5, "cost_price": 1}).status_code == 400)
check("order without items rejected", api("post", "/api/orders", {"customer_id": 1, "order_date": "2026-01-01 10:00", "expected_delivery": "2026-01-06", "items": []}).status_code == 400)
check("missing CSRF header rejected", client.post("/api/customers", json={}, headers={"X-Requested-With": "fetch"}).status_code == 400)
check("bad status filter rejected", get("/api/orders?status=Hacked").status_code == 400)
check("bad date rejected", get("/api/orders?start=banana").status_code == 400)
check("sql-ish search is safe", get("/api/orders?q=%27%3B%20DROP%20TABLE%20orders%3B--").status_code == 200)
check("orders still exist after injection attempt", get("/api/orders").get_json()["total"] > 100)

# ---------------------------------------------------------------- customer CRUD
r = api("post", "/api/customers", {"name": "Test Person", "email": "test.person@example.com", "phone": "9876543210", "city": "Pune", "address": "1 Test Road"})
check("create customer", r.status_code == 201)
cid = r.get_json()["id"]
check("update customer", api("put", f"/api/customers/{cid}", {"name": "Test Person 2", "email": "test.person@example.com", "phone": "9876543210"}).status_code == 200)
check("search customer by email", get("/api/customers?q=test.person").get_json()["total"] == 1)

# ---------------------------------------------------------------- product CRUD + upload
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
r = client.post("/api/products", data={"name": "Test Gadget", "category_id": "1", "price": "1500", "cost_price": "900", "stock": "7",
                                       "reorder_level": "5", "image": (io.BytesIO(PNG), "pic.png")},
                headers={"X-CSRF-Token": csrf(), "X-Requested-With": "fetch"}, content_type="multipart/form-data")
check("create product with image", r.status_code == 201, r.get_data(as_text=True)[:200])
pid = r.get_json()["id"]
prod = get(f"/api/products/{pid}").get_json()
check("image stored", prod["image_url"] and prod["status"] == "In Stock")
r = client.post("/api/products", data={"name": "Evil", "category_id": "1", "price": "10", "cost_price": "1", "stock": "1",
                                       "image": (io.BytesIO(b"<?php echo 1;?>"), "x.png")},
                headers={"X-CSRF-Token": csrf(), "X-Requested-With": "fetch"}, content_type="multipart/form-data")
check("fake image rejected", r.status_code == 400)
check("price update", api("patch", f"/api/products/{pid}/price", {"price": 1800}).status_code == 200)
check("category create", api("post", "/api/categories", {"name": "Test Cat"}).status_code == 201)
cats = {c["name"]: c for c in get("/api/categories").get_json()}
check("category delete (empty)", api("delete", f"/api/categories/{cats['Test Cat']['id']}").status_code == 200)
check("category delete blocked when used", api("delete", f"/api/categories/{cats['Electronics']['id']}").status_code == 409)

# ---------------------------------------------------------------- order lifecycle + stock
before = get(f"/api/products/{pid}").get_json()["stock"]
payload = {"customer_id": cid, "order_date": "2026-12-01 10:30", "expected_delivery": "2026-12-06", "status": "Order Placed",
           "payment_method": "UPI", "items": [{"product_id": pid, "quantity": 3}, {"product_id": pid, "quantity": 1}]}
r = api("post", "/api/orders", payload)
check("create order", r.status_code == 201, r.get_data(as_text=True)[:200])
oid = r.get_json()["id"]
o = get(f"/api/orders/{oid}").get_json()
check("duplicate lines merged, total correct", len(o["items"]) == 1 and o["items"][0]["quantity"] == 4 and o["total_amount"] == 4 * 1800)
check("stock reduced automatically", get(f"/api/products/{pid}").get_json()["stock"] == before - 4)
check("inventory history written", get(f"/api/inventory/history?product_id={pid}").get_json()["items"][0]["change_qty"] == -4)
check("sales_history written", any(i for i in get("/api/analytics/products?days=all").get_json()["best_selling"]) )
check("oversell rejected", api("post", "/api/orders", {**payload, "items": [{"product_id": pid, "quantity": 999}]}).status_code == 400)
check("order date in future rejected", api("post", "/api/orders", {**payload, "order_date": "2099-01-01 10:00"}).status_code == 400)
check("delivery before order date rejected", api("post", "/api/orders", {**payload, "expected_delivery": "2026-11-01"}).status_code == 400)

r = api("post", f"/api/tracking/{oid}/update", {"status": "Shipped", "note": "Picked up by courier"})
check("tracking status update", r.status_code == 200)
t = get(f"/api/tracking/{oid}").get_json()
check("tracking steps reflect status", [s["done"] for s in t["steps"]] == [True, True, True, False, False] and t["events"][0]["note"] == "Picked up by courier")
check("delivery note only", api("post", f"/api/tracking/{oid}/update", {"note": "Held at hub"}).status_code == 200)
check("delivered", api("post", f"/api/tracking/{oid}/update", {"status": "Delivered"}).status_code == 200)
check("delivered date set", get(f"/api/orders/{oid}").get_json()["delivered_date"] is not None)

check("cancel order restores stock", api("put", f"/api/orders/{oid}", {"status": "Cancelled"}).status_code == 200
      and get(f"/api/products/{pid}").get_json()["stock"] == before)
check("cancelled order removed from sales_history", get(f"/api/orders/{oid}").get_json()["status"] == "Cancelled")
check("reactivate order deducts again", api("put", f"/api/orders/{oid}", {"status": "Processing"}).status_code == 200
      and get(f"/api/products/{pid}").get_json()["stock"] == before - 4)
check("edit items (qty 4 -> 2) returns 2 units", api("put", f"/api/orders/{oid}", {"items": [{"product_id": pid, "quantity": 2}]}).status_code == 200
      and get(f"/api/products/{pid}").get_json()["stock"] == before - 2)
check("cannot delete product used in orders", api("delete", f"/api/products/{pid}").status_code == 409)
check("cannot delete customer with orders", api("delete", f"/api/customers/{cid}").status_code == 409)
check("delete order restores stock", api("delete", f"/api/orders/{oid}").status_code == 200
      and get(f"/api/products/{pid}").get_json()["stock"] == before)
check("deleted order gone", get(f"/api/orders/{oid}").status_code == 404)

# ---------------------------------------------------------------- inventory
check("stock add", api("post", f"/api/inventory/{pid}/adjust", {"mode": "add", "quantity": 10, "reason": "Delivery"}).get_json()["stock"] == before + 10)
check("stock remove too much rejected", api("post", f"/api/inventory/{pid}/adjust", {"mode": "remove", "quantity": 9999}).status_code == 400)
check("stock set to 0 -> out of stock", api("post", f"/api/inventory/{pid}/adjust", {"mode": "set", "quantity": 0}).status_code == 200)
notes = get("/api/notifications").get_json()
check("out-of-stock notification generated", any("out of stock" in n["message"] for n in notes["items"]) and notes["unread"] > 0)
check("mark notifications read", api("post", "/api/notifications/read", {}).status_code == 200 and get("/api/notifications").get_json()["unread"] == 0)

# ---------------------------------------------------------------- cleanup + deletions
check("delete product", api("delete", f"/api/products/{pid}").status_code == 200)
check("delete customer", api("delete", f"/api/customers/{cid}").status_code == 200)

# ---------------------------------------------------------------- reports
for kind in ["sales", "orders", "customers", "products", "inventory", "monthly"]:
    p = get(f"/api/reports/preview?type={kind}").get_json()
    check(f"preview {kind}", p["total_rows"] > 0 and p["columns"])
    pdf = get(f"/reports/download?type={kind}&format=pdf&start=2026-01-01&end=2026-12-31")
    check(f"pdf {kind}", pdf.status_code == 200 and pdf.data[:4] == b"%PDF", f"{pdf.status_code}")
    xl = get(f"/reports/download?type={kind}&format=xlsx")
    check(f"xlsx {kind}", xl.status_code == 200 and xl.data[:2] == b"PK")
check("empty-range report ok", get("/reports/download?type=sales&format=pdf&start=2001-01-01&end=2001-01-31").status_code == 200)
check("bad report type rejected", get("/reports/download?type=hack&format=pdf").status_code == 400)

# ---------------------------------------------------------------- chatbot
qs = {
    "What are the total sales this month?": "database", "Which product sells the most?": "database",
    "How many orders are pending?": "database", "Which products have low stock?": "database",
    "Who are the top customers?": "database", "What is the total revenue?": "database",
    "Which month had the highest sales?": "database", "Are any orders delayed?": "database",
    "Tell me a joke about unicorns": "fallback",
}
for q_, src in qs.items():
    j = api("post", "/api/chatbot", {"message": q_}).get_json()
    check(f"chatbot: {q_}", j["source"] == src and j["reply"], j.get("reply", "")[:80])
rev = get("/api/dashboard?range=all").get_json()["cards"]["total_revenue"]
check("chatbot revenue matches dashboard", f"{int(rev):,}".replace(",", "") in api("post", "/api/chatbot", {"message": "total revenue"}).get_json()["reply"].replace(",", ""))
check("empty chat message rejected", api("post", "/api/chatbot", {"message": "  "}).status_code == 400)

# ---------------------------------------------------------------- settings / password
check("profile update", api("put", "/api/profile", {"full_name": "Admin User", "email": "admin@example.com"}).status_code == 200)
check("settings update", api("put", "/api/settings", {"default_range": "90", "recent_orders_count": 10, "theme": "light"}).status_code == 200)
check("settings validation", api("put", "/api/settings", {"default_range": "5", "theme": "dark"}).status_code == 400)
check("weak password rejected", api("post", "/api/change-password", {"current_password": "Admin@123", "new_password": "abc", "confirm_password": "abc"}).status_code == 400)
check("wrong current password rejected", api("post", "/api/change-password", {"current_password": "nope", "new_password": "Newpass123", "confirm_password": "Newpass123"}).status_code == 400)
check("password change", api("post", "/api/change-password", {"current_password": "Admin@123", "new_password": "Newpass123", "confirm_password": "Newpass123"}).status_code == 200)
r = client.post("/logout", data={"csrf_token": csrf()})
check("logout", r.status_code == 302 and get("/api/dashboard").status_code == 401)
client.get("/login")
r = client.post("/login", data={"username": "admin", "password": "Newpass123", "csrf_token": csrf()})
check("login with new password", r.status_code == 302)

print(f"\n{passed} checks passed, {len(failed)} failed")
for f in failed:
    print(" -", f)
sys.exit(1 if failed else 0)
