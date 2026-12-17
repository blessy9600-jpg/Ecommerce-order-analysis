"""Render a report (title, summary, columns, rows) as a PDF (ReportLab) or Excel file (OpenPyXL).

Column spec:  {"key": "revenue", "label": "Revenue", "type": "money|int|float|pct|text|date", "sum": True}
Rows are lists of raw values in the same order as the columns.
"""
from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

NAVY = colors.HexColor("#1e1b4b")
PURPLE = colors.HexColor("#7c3aed")
LIGHT = colors.HexColor("#f5f3ff")
GREY = colors.HexColor("#64748b")


def _indian(n, decimals=0):
    n = float(n)
    neg, n = n < 0, abs(n)
    whole, _, frac = f"{n:.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    return ("-" if neg else "") + whole + (f".{frac}" if frac else "")


def _fmt(value, ctype, pdf=True):
    """Text used in the PDF (Rs. is used because the built-in PDF fonts have no rupee glyph)."""
    if value is None or value == "":
        return "-"
    if ctype == "money":
        return ("Rs. " if pdf else "₹") + _indian(value, 2)
    if ctype == "int":
        return _indian(value)
    if ctype == "float":
        return f"{float(value):,.1f}"
    if ctype == "pct":
        return f"{float(value):.1f}%"
    return str(value)


def _clean(text):
    # built-in PDF fonts only support latin-1
    return str(text).encode("latin-1", "replace").decode("latin-1")


# ===================================================================== PDF
def build_pdf(report) -> BytesIO:
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=12 * mm, rightMargin=12 * mm,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=report["title"], author="OrderPulse")
    styles = getSampleStyleSheet()
    title = ParagraphStyle("t", parent=styles["Title"], textColor=NAVY, fontSize=20, alignment=0, spaceAfter=2)
    sub = ParagraphStyle("s", parent=styles["Normal"], textColor=GREY, fontSize=9, spaceAfter=8)
    cell = ParagraphStyle("c", parent=styles["Normal"], fontSize=7.5, leading=9)
    story = [Paragraph(_clean(report["title"]), title),
             Paragraph(_clean(report["subtitle"]) + f" &nbsp;|&nbsp; Generated {datetime.now():%d %b %Y, %H:%M}", sub)]

    if report["summary"]:
        items = report["summary"]
        per_row = 4
        rows_ = []
        for i in range(0, len(items), per_row):
            chunk = items[i:i + per_row]
            chunk += [("", "")] * (per_row - len(chunk))
            rows_.append([Paragraph(f"<font size=7 color='#64748b'>{_clean(l).upper()}</font><br/>"
                                    f"<font size=12 color='#1e1b4b'><b>{_clean(v)}</b></font>", cell) for l, v in chunk])
        t = Table(rows_, colWidths=[(landscape(A4)[0] - 24 * mm) / per_row] * per_row)
        t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), LIGHT), ("BOX", (0, 0), (-1, -1), 0.5, PURPLE),
                               ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.white), ("TOPPADDING", (0, 0), (-1, -1), 6),
                               ("BOTTOMPADDING", (0, 0), (-1, -1), 6), ("LEFTPADDING", (0, 0), (-1, -1), 8)]))
        story += [t, Spacer(1, 10)]

    cols, rows = report["columns"], report["rows"]
    if not rows:
        story.append(Paragraph("No data found for the selected period.", styles["Normal"]))
    else:
        header = [Paragraph(f"<font color='white'><b>{_clean(c['label'])}</b></font>", cell) for c in cols]
        data = [header]
        for r in rows:
            data.append([Paragraph(_clean(_fmt(v, c["type"])), cell) if c["type"] in ("text", "date")
                         else _clean(_fmt(v, c["type"])) for v, c in zip(r, cols)])
        totals = [c.get("sum") for c in cols]
        if any(totals):
            row = []
            for i, c in enumerate(cols):
                if c.get("sum"):
                    row.append(_clean(_fmt(sum(float(r[i] or 0) for r in rows), c["type"])))
                else:
                    row.append("TOTAL" if i == 0 else "")
            data.append(row)
        width = landscape(A4)[0] - 24 * mm
        weights = []
        for i, c in enumerate(cols):
            longest = max([len(str(c["label"]))] + [len(_fmt(r[i], c["type"])) for r in rows[:200]])
            weights.append(min(max(longest, 6), 34 if c["type"] == "text" else 16))
        scale = width / sum(weights)
        table = Table(data, colWidths=[w * scale for w in weights], repeatRows=1)
        style = [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                 ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, LIGHT]),
                 ("LINEBELOW", (0, 0), (-1, -1), 0.25, colors.HexColor("#e2e8f0")),
                 ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        for i, c in enumerate(cols):
            if c["type"] in ("money", "int", "float", "pct"):
                style.append(("ALIGN", (i, 0), (i, -1), "RIGHT"))
        if any(totals):
            style += [("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"), ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#ede9fe"))]
        table.setStyle(TableStyle(style))
        story.append(table)
        story.append(Spacer(1, 6))
        story.append(Paragraph(f"{len(rows)} row(s)", sub))

    def footer(canvas, d):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(GREY)
        canvas.drawString(12 * mm, 8 * mm, "OrderPulse - E-Commerce Order Analysis System")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {d.page}")
        canvas.setStrokeColor(PURPLE)
        canvas.setLineWidth(1.2)
        canvas.line(12 * mm, landscape(A4)[1] - 9 * mm, landscape(A4)[0] - 12 * mm, landscape(A4)[1] - 9 * mm)
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    buf.seek(0)
    return buf


# ===================================================================== Excel
def build_xlsx(report) -> BytesIO:
    wb = Workbook()
    head_fill = PatternFill("solid", fgColor="1E1B4B")
    thin = Side(style="thin", color="E2E8F0")

    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = report["title"]
    ws["A1"].font = Font(size=18, bold=True, color="1E1B4B")
    ws["A2"] = report["subtitle"]
    ws["A2"].font = Font(color="64748B")
    ws["A3"] = f"Generated {datetime.now():%d %b %Y, %H:%M}"
    ws["A3"].font = Font(color="64748B", italic=True)
    for i, (label, value) in enumerate(report["summary"], start=5):
        ws.cell(i, 1, label).font = Font(bold=True, color="334155")
        ws.cell(i, 2, value).font = Font(bold=True, color="1E1B4B")
        ws.cell(i, 2).alignment = Alignment(horizontal="left")
    ws.column_dimensions["A"].width = 34
    ws.column_dimensions["B"].width = 30

    ds = wb.create_sheet("Data")
    cols, rows = report["columns"], report["rows"]
    for j, c in enumerate(cols, start=1):
        cell = ds.cell(1, j, c["label"])
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = head_fill
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    formats = {"money": '"₹"#,##0.00', "int": "#,##0", "float": "#,##0.0", "pct": '0.0"%"'}
    for i, r in enumerate(rows, start=2):
        for j, (v, c) in enumerate(zip(r, cols), start=1):
            cell = ds.cell(i, j, v)
            cell.border = Border(bottom=thin)
            if c["type"] in formats:
                cell.number_format = formats[c["type"]]
                cell.alignment = Alignment(horizontal="right")
            if i % 2 == 1:
                cell.fill = PatternFill("solid", fgColor="F5F3FF")
    last = len(rows) + 1
    if rows and any(c.get("sum") for c in cols):
        t = last + 1
        ds.cell(t, 1, "TOTAL").font = Font(bold=True)
        for j, c in enumerate(cols, start=1):
            if c.get("sum"):
                letter = get_column_letter(j)
                cell = ds.cell(t, j, f"=SUM({letter}2:{letter}{last})")
                cell.font = Font(bold=True)
                cell.number_format = formats.get(c["type"], "General")
            ds.cell(t, j).fill = PatternFill("solid", fgColor="EDE9FE")
    for j, c in enumerate(cols, start=1):
        longest = max([len(str(c["label"]))] + [len(_fmt(r[j - 1], c["type"], pdf=False)) for r in rows[:300]])
        ds.column_dimensions[get_column_letter(j)].width = min(max(longest + 3, 10), 42)
    ds.row_dimensions[1].height = 24
    ds.freeze_panes = "A2"
    if rows:
        ds.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{last}"
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
