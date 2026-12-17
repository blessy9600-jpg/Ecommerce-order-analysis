"""Database access layer.

* MySQL (PyMySQL) is the production backend.
* SQLite is an optional test backend (DB_BACKEND=sqlite) so the app can be
  smoke-tested without a MySQL server. All SQL in the project is written with
  %s placeholders and portable syntax so it runs on both.

Every query is parameterised - user input is never concatenated into SQL.
"""
import sqlite3
from contextlib import contextmanager

from flask import current_app, g

try:
    import pymysql
    import pymysql.cursors
except ImportError:  # pragma: no cover
    pymysql = None


def _is_sqlite() -> bool:
    return current_app.config["DB_BACKEND"] == "sqlite"


def raw_connect(cfg, with_database=True):
    """Open a standalone connection (used by init_db.py and tests)."""
    if cfg["DB_BACKEND"] == "sqlite":
        conn = sqlite3.connect(cfg["SQLITE_PATH"])
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn
    if pymysql is None:
        raise RuntimeError("PyMySQL is not installed. Run: pip install -r requirements.txt")
    kwargs = dict(
        host=cfg["MYSQL_HOST"],
        port=cfg["MYSQL_PORT"],
        user=cfg["MYSQL_USER"],
        password=cfg["MYSQL_PASSWORD"],
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=False,
        connect_timeout=8,
    )
    if with_database:
        kwargs["database"] = cfg["MYSQL_DATABASE"]
    return pymysql.connect(**kwargs)


def get_db():
    if "db" not in g:
        g.db = raw_connect(current_app.config)
        g.tx_depth = 0
    return g.db


def _sql(sql: str) -> str:
    return sql.replace("%s", "?") if _is_sqlite() else sql


def _rows(cur):
    rows = cur.fetchall()
    return [dict(r) for r in rows]


def query(sql, params=(), one=False):
    """Run a SELECT. Returns a list of dicts (or one dict / None when one=True)."""
    cur = get_db().cursor()
    try:
        cur.execute(_sql(sql), tuple(params))
        rows = _rows(cur)
    finally:
        cur.close()
    if one:
        return rows[0] if rows else None
    return rows


def scalar(sql, params=(), default=0):
    row = query(sql, params, one=True)
    if not row:
        return default
    value = next(iter(row.values()))
    return default if value is None else value


def execute(sql, params=()):
    """Run INSERT/UPDATE/DELETE. Commits unless inside transaction()."""
    db = get_db()
    cur = db.cursor()
    try:
        cur.execute(_sql(sql), tuple(params))
        last_id, count = cur.lastrowid, cur.rowcount
    finally:
        cur.close()
    if g.tx_depth == 0:
        db.commit()
    return last_id, count


def execute_many(sql, rows):
    if not rows:
        return
    db = get_db()
    cur = db.cursor()
    try:
        cur.executemany(_sql(sql), [tuple(r) for r in rows])
    finally:
        cur.close()
    if g.tx_depth == 0:
        db.commit()


@contextmanager
def transaction():
    """All statements inside succeed together or are rolled back together."""
    db = get_db()
    g.tx_depth += 1
    try:
        yield
    except Exception:
        g.tx_depth -= 1
        if g.tx_depth == 0:
            db.rollback()
        raise
    else:
        g.tx_depth -= 1
        if g.tx_depth == 0:
            db.commit()


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        try:
            if exc is not None:
                db.rollback()
        finally:
            db.close()


def init_app(app):
    app.teardown_appcontext(close_db)
