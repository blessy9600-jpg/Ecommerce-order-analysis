# OrderPulse - Intelligent E-Commerce Order Analysis System

Flask + MySQL + Pandas + Chart.js + Gemini (optional) + ReportLab + OpenPyXL.

**Demo login:** username `admin` · password `Admin@123`

## Setup (step by step)

1. **Extract** the ZIP (right-click > Extract All). You get a folder `ecommerce_order_analysis`.
2. **Open in VS Code:** File > Open Folder > choose `ecommerce_order_analysis`. Open a terminal (Terminal > New Terminal).
3. **Install Python 3.10+**, then create a virtual environment and install dependencies:
   ```
   python -m venv venv
   venv\Scripts\activate          (Windows)      source venv/bin/activate   (Mac/Linux)
   pip install -r requirements.txt
   ```
4. **Install and start MySQL** (MySQL Server 8 or XAMPP/WAMP). Remember your `root` password.
5. **Configure:** copy `.env.example` to `.env` and set `MYSQL_USER`, `MYSQL_PASSWORD` (and host/port if not default).
6. **Create the database + sample data** (creates `ecommerce_analysis`, all tables, 18 customers, 25 products, ~170 orders):
   ```
   python init_db.py
   ```
   (Alternative: in MySQL Workbench run `database/schema.sql` then `database/sample_data.sql`.)
7. **Gemini API key (optional):** get a free key at https://aistudio.google.com/apikey and put it in `.env` as `GEMINI_API_KEY=...`. Without it, predictions use a statistical model and the chatbot answers from the database. If your key rejects the default model, set `GEMINI_MODEL` in `.env`.
8. **Run:** `python app.py`
9. **Open** http://127.0.0.1:5000 and log in with `admin` / `Admin@123`.

Internet is needed in the browser for the charts (Chart.js CDN) and fonts.

## Troubleshooting
- *Can't connect to MySQL*: make sure the service is running and `.env` credentials are right.
- *Access denied with newer MySQL*: `cryptography` is in requirements - re-run `pip install -r requirements.txt`.
- *Charts empty*: check your internet connection.
- *Port in use*: change the port at the bottom of `app.py`.
- No MySQL? Try it with SQLite: set `DB_BACKEND=sqlite` in `.env`, then `python init_db.py`.
- Self-test: `DB_BACKEND=sqlite python tests/smoke_test.py`

## Structure
`app.py` app + security · `config.py` · `db.py` · `init_db.py` · `database/` SQL · `modules/` one file per feature · `utils/` AI, recommendations, reports · `templates/` · `static/` · `tests/`
