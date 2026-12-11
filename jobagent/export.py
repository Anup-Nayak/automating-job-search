"""Spreadsheet tracker: tracker.xlsx (3 sheets) and tracker.csv. Rebuilt from the ledger each time."""
from __future__ import annotations

import csv

from . import db
from .config import ROOT, to_local

COLUMNS = [
    ("ID", "id"), ("Status", "status"), ("Stage", "stage"), ("Next action", "next_action"),
    ("Next action date", "next_action_date"), ("Fit", "fit_score"), ("Company", "company"),
    ("Role", "title"), ("Channel", "channel"), ("Source", "source"), ("Location", "location"),
    ("India OK", "india_ok"), ("Pay", "pay_text"), ("Deadline", "deadline"),
    ("Found", "found_at"), ("Applied at", "applied_at"), ("CV variant", "cv_variant"),
    ("Cover letter", "cover_letter"), ("Folder", "app_dir"), ("Listing URL", "url"),
    ("Apply URL", "apply_url"), ("Contact", "contact"), ("Notes", "notes"), ("Last note", "last_note"),
]
ORDER = ["ready", "interview", "assessment", "applied", "offer", "needs_fix", "tailored",
         "enriched", "shortlisted", "error", "rejected", "withdrawn", "expired"]
PIPELINE_SHEET_STATUSES = ORDER


def _rows(con, statuses):
    q = f"SELECT * FROM listings WHERE status IN ({','.join('?'*len(statuses))})"
    rows = con.execute(q, statuses).fetchall()
    rank = {s: i for i, s in enumerate(ORDER)}
    return sorted(rows, key=lambda r: (rank.get(r["status"], 99), -(r["fit_score"] or 0), r["found_at"] or ""))


def _val(r, key):
    v = r[key]
    if key in ("found_at", "applied_at"):
        return to_local(v)
    return "" if v is None else v


def run() -> str:
    with db.connect() as con:
        pipe = _rows(con, PIPELINE_SHEET_STATUSES)
        out_rows = con.execute(
            "SELECT * FROM listings WHERE status IN ('screened_out','prefiltered_out') "
            "AND updated_at >= datetime('now','-14 days') ORDER BY updated_at DESC LIMIT 3000").fetchall()
        by_status = db.counts(con)
        by_source = con.execute(
            "SELECT source, COUNT(*) total, SUM(status NOT IN ('new','prefiltered_out','screened_out','skipped')) passed, "
            "SUM(status IN ('ready','applied','assessment','interview','offer')) ready_or_later "
            "FROM listings GROUP BY source ORDER BY total DESC").fetchall()

    csv_path = ROOT / "tracker.csv"
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([c for c, _ in COLUMNS])
        for r in pipe:
            w.writerow([_val(r, k) for _, k in COLUMNS])

    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError:
        return f"wrote {csv_path.name} ({len(pipe)} rows); install openpyxl for tracker.xlsx"

    wb = Workbook()
    fills = {"ready": "C6EFCE", "interview": "FFEB9C", "assessment": "FFEB9C", "offer": "9BC2E6",
             "applied": "DDEBF7", "error": "F8CBAD", "needs_fix": "FCE4D6", "rejected": "D9D9D9"}

    def sheet(ws, rows, cols):
        ws.append([c for c, _ in cols])
        for c in ws[1]:
            c.font = Font(bold=True)
        for r in rows:
            ws.append([_val(r, k) for _, k in cols])
            fill = fills.get(r["status"])
            if fill:
                ws.cell(row=ws.max_row, column=2).fill = PatternFill("solid", fgColor=fill)
            for ci, (_, k) in enumerate(cols, 1):
                if k in ("url", "apply_url") and r[k]:
                    ws.cell(row=ws.max_row, column=ci).hyperlink = r[k]
        ws.freeze_panes = "C2"
        ws.auto_filter.ref = ws.dimensions
        for i, (name, key) in enumerate(cols, 1):
            width = {"title": 40, "company": 22, "last_note": 40, "notes": 30, "url": 30,
                     "apply_url": 30, "app_dir": 30, "location": 22, "next_action": 28}.get(key, 12)
            ws.column_dimensions[get_column_letter(i)].width = width

    ws = wb.active
    ws.title = "Pipeline"
    sheet(ws, pipe, COLUMNS)

    ws2 = wb.create_sheet("Summary")
    ws2.append(["Status", "Count"])
    for s, n in sorted(by_status.items(), key=lambda x: -x[1]):
        ws2.append([s, n])
    ws2.append([])
    ws2.append(["Source", "Total found", "Passed filters", "Ready or later"])
    for r in by_source:
        ws2.append([r["source"], r["total"], r["passed"] or 0, r["ready_or_later"] or 0])
    for c in ws2[1]:
        c.font = Font(bold=True)
    ws2.column_dimensions["A"].width = 28

    ws3 = wb.create_sheet("Filtered out (14 days)")
    sheet(ws3, out_rows, [("ID", "id"), ("Status", "status"), ("Company", "company"), ("Role", "title"),
                          ("Source", "source"), ("Location", "location"), ("Fit", "fit_score"),
                          ("Reason", "last_note"), ("Listing URL", "url")])

    xlsx_path = ROOT / "tracker.xlsx"
    try:
        wb.save(xlsx_path)
    except PermissionError:
        xlsx_path = ROOT / "tracker.new.xlsx"      # tracker.xlsx is open in Excel
        wb.save(xlsx_path)
    return f"wrote {xlsx_path.name} and {csv_path.name} ({len(pipe)} active rows)"
