"""One-command database setup.

    python init_db.py            # asks for confirmation, then creates tables + demo data
    python init_db.py --yes      # no confirmation prompt
    python init_db.py --no-sample  # create empty tables only (no demo data)

Reads MySQL settings from your .env file. WARNING: it drops and re-creates the tables.
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

from config import Config
from db import raw_connect

ROOT = Path(__file__).resolve().parent


def split_sql(text: str):
    """Split a SQL script into statements (ignores ';' inside quotes and '--' comments)."""
    statements, buf, in_quote, i = [], [], False, 0
    while i < len(text):
        ch = text[i]
        if not in_quote and ch == "-" and text.startswith("--", i):
            nl = text.find("\n", i)
            i = len(text) if nl == -1 else nl
            continue
        if ch == "'":
            if in_quote and text.startswith("''", i):  # escaped quote
                buf.append("''")
                i += 2
                continue
            in_quote = not in_quote
        if ch == ";" and not in_quote:
            stmt = "".join(buf).strip()
            if stmt:
                statements.append(stmt)
            buf = []
        else:
            buf.append(ch)
        i += 1
    tail = "".join(buf).strip()
    if tail:
        statements.append(tail)
    return statements


def to_sqlite(stmt: str):
    head = stmt.lstrip().upper()
    if head.startswith(("CREATE DATABASE", "USE ", "SET ")):
        return None
    stmt = stmt.replace("INT AUTO_INCREMENT PRIMARY KEY", "INTEGER PRIMARY KEY AUTOINCREMENT")
    stmt = re.sub(r"\)\s*ENGINE=InnoDB[^;]*$", ")", stmt)
    return stmt


def run(statements, conn, sqlite):
    cur = conn.cursor()
    for stmt in statements:
        if sqlite:
            stmt = to_sqlite(stmt)
            if stmt is None:
                continue
        cur.execute(stmt)
    conn.commit()
    cur.close()


def main():
    ap = argparse.ArgumentParser(description="Create the ecommerce_analysis database.")
    ap.add_argument("--yes", action="store_true", help="skip the confirmation prompt")
    ap.add_argument("--no-sample", action="store_true", help="create tables only, without demo data")
    args = ap.parse_args()
    cfg = {k: getattr(Config, k) for k in dir(Config) if k.isupper()}
    sqlite = cfg["DB_BACKEND"] == "sqlite"

    target = cfg["SQLITE_PATH"] if sqlite else f"{cfg['MYSQL_USER']}@{cfg['MYSQL_HOST']}:{cfg['MYSQL_PORT']}/{cfg['MYSQL_DATABASE']}"
    print(f"Target database: {target}")
    if not args.yes:
        answer = input("This will DELETE and re-create all tables. Type 'yes' to continue: ").strip().lower()
        if answer != "yes":
            print("Cancelled - nothing was changed.")
            return 0

    try:
        conn = raw_connect(cfg, with_database=False) if not sqlite else raw_connect(cfg)
    except Exception as exc:  # friendly message for beginners
        print("\nCould not connect to MySQL:", exc)
        print("Check that MySQL is running and that MYSQL_USER / MYSQL_PASSWORD in your .env file are correct.")
        return 1

    try:
        schema = split_sql((ROOT / "database" / "schema.sql").read_text(encoding="utf-8"))
        print("Creating tables ...")
        run(schema, conn, sqlite)
        if not args.no_sample:
            from database.generate_sample_data import build_sql, DEMO_USERNAME, DEMO_PASSWORD
            print("Loading demo data ...")
            run(split_sql(build_sql(date.today())), conn, sqlite)
            print(f"\nDone!  Log in with  {DEMO_USERNAME} / {DEMO_PASSWORD}")
        else:
            print("\nTables created (empty). Create an admin with:  python init_db.py  (without --no-sample)")
    except Exception as exc:
        conn.rollback()
        print("\nSetup failed:", exc)
        return 1
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
