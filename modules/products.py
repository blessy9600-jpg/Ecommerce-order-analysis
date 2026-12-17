"""Module 3 - Product and category management (including image upload)."""
import os
import uuid

from flask import Blueprint, current_app, jsonify, request

import db
from modules.system import log_activity, sync_notifications
from utils.helpers import (ApiError, clean_text, fmt_dt, json_body, like, now, page_args, paged, to_int,
                           to_money)

bp = Blueprint("products", __name__, url_prefix="/api")

SORTS = {"id": "p.id", "name": "p.name", "price": "p.price", "stock": "p.stock",
         "sales": "units_sold", "category": "c.name"}


def stock_status(p):
    if not p["is_active"]:
        return "Inactive"
    if p["stock"] <= 0:
        return "Out of Stock"
    if p["stock"] <= p["reorder_level"]:
        return "Low Stock"
    return "In Stock"


def _decorate(p):
    p["status"] = stock_status(p)
    p["image_url"] = f"/static/uploads/products/{p['image']}" if p.get("image") else None
    for k in ("price", "cost_price", "revenue"):
        if k in p and p[k] is not None:
            p[k] = float(p[k])
    if "units_sold" in p:
        p["units_sold"] = int(p["units_sold"])
    return p


_SELECT = (
    "SELECT p.id, p.name, p.category_id, c.name AS category, p.price, p.cost_price, p.stock, p.reorder_level, "
    "p.image, p.description, p.is_active, p.created_at, COALESCE(s.units, 0) AS units_sold, "
    "COALESCE(s.revenue, 0) AS revenue FROM products p JOIN categories c ON c.id = p.category_id "
    "LEFT JOIN (SELECT product_id, SUM(quantity) AS units, SUM(revenue) AS revenue FROM sales_history "
    "GROUP BY product_id) s ON s.product_id = p.id")


@bp.get("/products")
def list_products():
    page, per_page = page_args(10, 200)
    where, params = ["1=1"], []
    q = (request.args.get("q") or "").strip()
    if q:
        where.append("(p.name LIKE %s ESCAPE '!' OR c.name LIKE %s ESCAPE '!')")
        params += [like(q[:80])] * 2
    if request.args.get("category_id"):
        where.append("p.category_id = %s")
        params.append(to_int(request.args["category_id"], "Category"))
    status = request.args.get("status")
    clauses = {
        "active": "p.is_active = 1", "inactive": "p.is_active = 0",
        "in_stock": "p.is_active = 1 AND p.stock > p.reorder_level",
        "low": "p.is_active = 1 AND p.stock > 0 AND p.stock <= p.reorder_level",
        "out": "p.is_active = 1 AND p.stock <= 0",
    }
    if status in clauses:
        where.append(clauses[status])
    sort = SORTS.get(request.args.get("sort", "id"), "p.id")
    direction = "DESC" if request.args.get("dir") == "desc" else "ASC"
    clause = " AND ".join(where)
    total = int(db.scalar("SELECT COUNT(*) FROM products p JOIN categories c ON c.id = p.category_id WHERE " + clause, params))
    rows = db.query(_SELECT + " WHERE " + clause + f" ORDER BY {sort} {direction}, p.id ASC LIMIT %s OFFSET %s",
                    params + [per_page, (page - 1) * per_page])
    return jsonify(paged([_decorate(r) for r in rows], total, page, per_page))


@bp.get("/products/<int:product_id>")
def get_product(product_id):
    p = db.query(_SELECT + " WHERE p.id = %s", (product_id,), one=True)
    if not p:
        raise ApiError("Product not found.", 404)
    return jsonify(_decorate(p))


# ------------------------------------------------------------------ image upload
def _sniff_image(head: bytes):
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head.startswith((b"GIF87a", b"GIF89a")):
        return "gif"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def _save_image(file):
    """Validate (type, size, real content) and store under a random name. Returns filename or None."""
    if not file or not file.filename:
        return None
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in current_app.config["ALLOWED_IMAGE_EXT"]:
        raise ApiError("Image must be a PNG, JPG, GIF or WEBP file.", field="Image")
    data = file.read(current_app.config["MAX_IMAGE_BYTES"] + 1)
    if len(data) > current_app.config["MAX_IMAGE_BYTES"]:
        raise ApiError("Image must be smaller than 2 MB.", field="Image")
    kind = _sniff_image(data[:16])
    if not kind:
        raise ApiError("The uploaded file is not a valid image.", field="Image")
    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    name = f"{uuid.uuid4().hex}.{kind}"
    with open(os.path.join(folder, name), "wb") as fh:
        fh.write(data)
    return name


def _remove_image(name):
    if not name or "/" in name or "\\" in name:
        return
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], name)
    if os.path.isfile(path):
        try:
            os.remove(path)
        except OSError:
            pass


def _fields():
    if request.form:
        return request.form
    return request.get_json(silent=True) or {}


def _validate(data, product_id=None):
    name = clean_text(data.get("name"), "Product name", 150)
    dup = db.query("SELECT id FROM products WHERE LOWER(name) = %s AND id <> %s", (name.lower(), product_id or 0), one=True)
    if dup:
        raise ApiError("A product with this name already exists.", field="Product name")
    category_id = to_int(data.get("category_id"), "Category", 1)
    if not db.query("SELECT id FROM categories WHERE id = %s", (category_id,), one=True):
        raise ApiError("Selected category does not exist.", field="Category")
    price = to_money(data.get("price"), "Price", 0.01)
    cost = to_money(data.get("cost_price", 0), "Cost price", 0)
    reorder = to_int(data.get("reorder_level", 10), "Reorder level", 0, 100000)
    description = clean_text(data.get("description"), "Description", 1000, required=False)
    active = 0 if str(data.get("is_active", "1")).lower() in ("0", "false", "off", "no") else 1
    return dict(name=name, category_id=category_id, price=price, cost=cost, reorder=reorder,
                description=description, active=active)


@bp.post("/products")
def create_product():
    data = _fields()
    v = _validate(data)
    stock = to_int(data.get("stock", 0), "Initial stock", 0, 10_000_000)
    image = _save_image(request.files.get("image"))
    try:
        with db.transaction():
            pid, _ = db.execute(
                "INSERT INTO products (name, category_id, price, cost_price, stock, reorder_level, image, description, "
                "is_active, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (v["name"], v["category_id"], v["price"], v["cost"], stock, v["reorder"], image, v["description"],
                 v["active"], fmt_dt(now())))
            if stock:
                db.execute("INSERT INTO inventory (product_id, order_id, change_qty, stock_after, reason, created_at) "
                           "VALUES (%s, NULL, %s, %s, 'Opening stock', %s)", (pid, stock, stock, fmt_dt(now())))
            log_activity("create", "product", pid, f"Added product {v['name']}")
    except Exception:
        _remove_image(image)
        raise
    sync_notifications()
    return jsonify({"ok": True, "id": pid, "message": "Product added successfully."}), 201


@bp.route("/products/<int:product_id>", methods=["PUT", "POST"])
def update_product(product_id):
    old = db.query("SELECT id, image, price FROM products WHERE id = %s", (product_id,), one=True)
    if not old:
        raise ApiError("Product not found.", 404)
    data = _fields()
    v = _validate(data, product_id)
    new_image = _save_image(request.files.get("image"))
    image = old["image"]
    if new_image:
        image = new_image
    elif str(data.get("remove_image", "")).lower() in ("1", "true", "on"):
        image = None
    try:
        db.execute("UPDATE products SET name=%s, category_id=%s, price=%s, cost_price=%s, reorder_level=%s, "
                   "image=%s, description=%s, is_active=%s WHERE id=%s",
                   (v["name"], v["category_id"], v["price"], v["cost"], v["reorder"], image, v["description"],
                    v["active"], product_id))
    except Exception:
        _remove_image(new_image)
        raise
    if old["image"] and old["image"] != image:
        _remove_image(old["image"])
    log_activity("update", "product", product_id, f"Updated product {v['name']}")
    sync_notifications()
    return jsonify({"ok": True, "message": "Product updated successfully."})


@bp.patch("/products/<int:product_id>/price")
def update_price(product_id):
    p = db.query("SELECT id, name, price FROM products WHERE id = %s", (product_id,), one=True)
    if not p:
        raise ApiError("Product not found.", 404)
    price = to_money(json_body().get("price"), "Price", 0.01)
    db.execute("UPDATE products SET price = %s WHERE id = %s", (price, product_id))
    log_activity("update", "product", product_id, f"Price of {p['name']} changed from {float(p['price']):g} to {price:g}")
    return jsonify({"ok": True, "message": f"Price of {p['name']} updated."})


@bp.delete("/products/<int:product_id>")
def delete_product(product_id):
    p = db.query("SELECT id, name, image FROM products WHERE id = %s", (product_id,), one=True)
    if not p:
        raise ApiError("Product not found.", 404)
    used = int(db.scalar("SELECT COUNT(*) FROM order_items WHERE product_id = %s", (product_id,)))
    if used:
        raise ApiError(f"'{p['name']}' appears in {used} order line(s) and cannot be deleted. "
                       "Mark it as inactive instead to keep your sales history intact.", 409)
    db.execute("DELETE FROM products WHERE id = %s", (product_id,))
    _remove_image(p["image"])
    log_activity("delete", "product", product_id, f"Deleted product {p['name']}")
    sync_notifications()
    return jsonify({"ok": True, "message": f"Product '{p['name']}' deleted."})


# ------------------------------------------------------------------ categories
@bp.get("/categories")
def list_categories():
    rows = db.query(
        "SELECT c.id, c.name, c.description, COUNT(p.id) AS product_count FROM categories c "
        "LEFT JOIN products p ON p.category_id = c.id GROUP BY c.id, c.name, c.description ORDER BY c.name")
    return jsonify(rows)


def _category_fields(category_id=None):
    data = json_body()
    name = clean_text(data.get("name"), "Category name", 80)
    if db.query("SELECT id FROM categories WHERE LOWER(name) = %s AND id <> %s", (name.lower(), category_id or 0), one=True):
        raise ApiError("A category with this name already exists.", field="Category name")
    return name, clean_text(data.get("description"), "Description", 255, required=False)


@bp.post("/categories")
def create_category():
    name, desc = _category_fields()
    cid, _ = db.execute("INSERT INTO categories (name, description, created_at) VALUES (%s,%s,%s)",
                        (name, desc, fmt_dt(now())))
    log_activity("create", "category", cid, f"Added category {name}")
    return jsonify({"ok": True, "id": cid, "message": "Category added."}), 201


@bp.put("/categories/<int:category_id>")
def update_category(category_id):
    if not db.query("SELECT id FROM categories WHERE id = %s", (category_id,), one=True):
        raise ApiError("Category not found.", 404)
    name, desc = _category_fields(category_id)
    db.execute("UPDATE categories SET name = %s, description = %s WHERE id = %s", (name, desc, category_id))
    log_activity("update", "category", category_id, f"Renamed category to {name}")
    return jsonify({"ok": True, "message": "Category updated."})


@bp.delete("/categories/<int:category_id>")
def delete_category(category_id):
    cat = db.query("SELECT id, name FROM categories WHERE id = %s", (category_id,), one=True)
    if not cat:
        raise ApiError("Category not found.", 404)
    count = int(db.scalar("SELECT COUNT(*) FROM products WHERE category_id = %s", (category_id,)))
    if count:
        raise ApiError(f"'{cat['name']}' still has {count} product(s). Move or delete them first.", 409)
    db.execute("DELETE FROM categories WHERE id = %s", (category_id,))
    log_activity("delete", "category", category_id, f"Deleted category {cat['name']}")
    return jsonify({"ok": True, "message": f"Category '{cat['name']}' deleted."})
