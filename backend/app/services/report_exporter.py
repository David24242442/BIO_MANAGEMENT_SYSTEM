"""Payroll Summary, Monthly Muster Roll & Daily Register Exporters (CSV, XLSX, PDF).

Uses openpyxl / reportlab when installed (production XAMPP/Docker environments) and
falls back to standards-compliant pure-Python OOXML (.xlsx) and PDF 1.4 generators
so exports always work reliably across offline deployments and automated tests.
"""

from __future__ import annotations

import calendar
import csv
import io
import zipfile
from dataclasses import dataclass
from datetime import date
from typing import Any, Sequence
from xml.sax.saxutils import escape as xml_escape

MUSTER_LEGEND: dict[str, str] = {
    "P": "Present",
    "L": "Late",
    "HD": "Half Day",
    "MO": "Missed Check-Out",
    "A": "Absent",
    "LV": "Paid Leave",
    "UL": "Unpaid Leave",
    "H": "Public Holiday",
    "HW": "Holiday Worked (2.0x)",
    "WO": "Weekend / Rest Day",
    "WW": "Weekend Worked (1.5x)",
    "-": "No Record",
}

STATUS_TO_MUSTER_CODE: dict[str, str] = {
    "PRESENT": "P",
    "LATE": "L",
    "HALF_DAY": "HD",
    "MISSED_OUT": "MO",
    "ABSENT": "A",
    "ON_LEAVE": "LV",
    "UNPAID_LEAVE": "UL",
    "HOLIDAY": "H",
    "HOLIDAY_WORKED": "HW",
    "WEEKEND": "WO",
    "WEEKEND_WORKED": "WW",
}


@dataclass(frozen=True)
class EmployeeMeta:
    employee_id: str
    employee_code: str
    biometric_pin: int
    full_name: str
    branch_name: str
    department_name: str


@dataclass(frozen=True)
class DailyRecordSlice:
    employee_id: str
    attendance_date: date
    status: str
    worked_mins: int
    late_mins: int
    overtime_approved_mins: int
    overtime_multiplier_x100: int


def aggregate_payroll_summary(
    employees: Sequence[EmployeeMeta],
    records: Sequence[DailyRecordSlice],
) -> list[dict[str, Any]]:
    """Computes per-employee payroll totals (payable days, regular 1.5x OT, holiday 2.0x OT)."""
    by_emp: dict[str, list[DailyRecordSlice]] = {}
    for rec in records:
        by_emp.setdefault(rec.employee_id, []).append(rec)

    summary_rows: list[dict[str, Any]] = []
    for emp in employees:
        emp_recs = by_emp.get(emp.employee_id, [])
        scheduled_days = 0
        days_worked = 0.0
        paid_leave_days = 0.0
        unpaid_or_absent = 0.0
        holiday_days = 0
        weekend_days = 0
        missed_out_days = 0
        total_worked_mins = 0
        total_late_mins = 0
        regular_ot_mins = 0
        holiday_ot_mins = 0

        for r in emp_recs:
            st = r.status.upper()
            total_worked_mins += max(0, r.worked_mins)
            total_late_mins += max(0, r.late_mins)

            if r.overtime_approved_mins > 0:
                if st == "HOLIDAY_WORKED" or r.overtime_multiplier_x100 >= 200:
                    holiday_ot_mins += r.overtime_approved_mins
                else:
                    regular_ot_mins += r.overtime_approved_mins

            if st in {"PRESENT", "LATE"}:
                scheduled_days += 1
                days_worked += 1.0
            elif st == "HALF_DAY":
                scheduled_days += 1
                days_worked += 0.5
                unpaid_or_absent += 0.5
            elif st == "MISSED_OUT":
                scheduled_days += 1
                missed_out_days += 1
            elif st == "ABSENT":
                scheduled_days += 1
                unpaid_or_absent += 1.0
            elif st == "ON_LEAVE":
                scheduled_days += 1
                paid_leave_days += 1.0
            elif st == "UNPAID_LEAVE":
                scheduled_days += 1
                unpaid_or_absent += 1.0
            elif st == "HOLIDAY":
                holiday_days += 1
            elif st == "HOLIDAY_WORKED":
                holiday_days += 1
                days_worked += 1.0
            elif st == "WEEKEND":
                weekend_days += 1
            elif st == "WEEKEND_WORKED":
                weekend_days += 1
                days_worked += 1.0

        payable_days = round(days_worked + paid_leave_days + holiday_days, 2)
        summary_rows.append(
            {
                "employee_id": emp.employee_id,
                "employee_code": emp.employee_code,
                "biometric_pin": emp.biometric_pin,
                "full_name": emp.full_name,
                "branch_name": emp.branch_name,
                "department_name": emp.department_name,
                "scheduled_days": scheduled_days,
                "days_worked": round(days_worked, 2),
                "paid_leave_days": round(paid_leave_days, 2),
                "unpaid_or_absent_days": round(unpaid_or_absent, 2),
                "holiday_days": holiday_days,
                "weekend_days": weekend_days,
                "missed_out_days": missed_out_days,
                "total_worked_hours": round(total_worked_mins / 60.0, 2),
                "total_late_mins": total_late_mins,
                "approved_regular_ot_hours": round(regular_ot_mins / 60.0, 2),
                "approved_holiday_ot_hours": round(holiday_ot_mins / 60.0, 2),
                "payable_days": payable_days,
            }
        )

    return summary_rows


def build_muster_roll(
    year: int,
    month: int,
    employees: Sequence[EmployeeMeta],
    records: Sequence[DailyRecordSlice],
) -> dict[str, Any]:
    """Builds the classic Monthly Attendance Matrix (Employee x Day 1..31)."""
    days_in_month = calendar.monthrange(year, month)[1]
    lookup: dict[tuple[str, int], str] = {}
    for r in records:
        if r.attendance_date.year == year and r.attendance_date.month == month:
            lookup[(r.employee_id, r.attendance_date.day)] = STATUS_TO_MUSTER_CODE.get(r.status.upper(), "-")

    rows: list[dict[str, Any]] = []
    for emp in employees:
        day_cells: dict[str, str] = {}
        present_cnt = 0
        late_cnt = 0
        half_cnt = 0
        absent_cnt = 0
        leave_cnt = 0

        for day_num in range(1, days_in_month + 1):
            code = lookup.get((emp.employee_id, day_num), "-")
            day_cells[str(day_num)] = code
            if code in {"P", "HW", "WW"}:
                present_cnt += 1
            elif code == "L":
                late_cnt += 1
            elif code == "HD":
                half_cnt += 1
            elif code in {"A", "UL"}:
                absent_cnt += 1
            elif code == "LV":
                leave_cnt += 1

        rows.append(
            {
                "employee_id": emp.employee_id,
                "employee_code": emp.employee_code,
                "full_name": emp.full_name,
                "department_name": emp.department_name,
                "days": day_cells,
                "present_count": present_cnt,
                "late_count": late_cnt,
                "half_day_count": half_cnt,
                "absent_count": absent_cnt,
                "leave_count": leave_cnt,
            }
        )

    return {
        "year": year,
        "month": month,
        "days_in_month": days_in_month,
        "legend": MUSTER_LEGEND,
        "rows": rows,
    }


def export_rows_to_csv(headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Exports tabular data as UTF-8-BOM CSV so Microsoft Excel opens it cleanly."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    return ("\ufeff" + buf.getvalue()).encode("utf-8")


def _col_letter(idx_1based: int) -> str:
    letters: list[str] = []
    n = idx_1based
    while n > 0:
        n, rem = divmod(n - 1, 26)
        letters.append(chr(65 + rem))
    return "".join(reversed(letters))


def _export_rows_to_xlsx_minimal(sheet_title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Pure-Python OOXML .xlsx generator (zero external dependencies fallback)."""
    all_rows = [list(headers), *[list(r) for r in rows]]
    sheet_xml_rows: list[str] = []
    for r_idx, row in enumerate(all_rows, start=1):
        cells_xml: list[str] = []
        for c_idx, val in enumerate(row, start=1):
            ref = f"{_col_letter(c_idx)}{r_idx}"
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                cells_xml.append(f'<c r="{ref}"><v>{val}</v></c>')
            else:
                text = xml_escape("" if val is None else str(val))
                cells_xml.append(f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>')
        sheet_xml_rows.append(f'<row r="{r_idx}">{"".join(cells_xml)}</row>')

    safe_title = xml_escape(sheet_title[:31] or "Report")
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(sheet_xml_rows)}</sheetData>'
        "</worksheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f'<sheets><sheet name="{safe_title}" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        "</Types>"
    )

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", root_rels)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return bio.getvalue()


def export_rows_to_xlsx(sheet_title: str, headers: Sequence[str], rows: Sequence[Sequence[Any]]) -> bytes:
    """Exports styled Excel workbook via openpyxl (with automatic pure-Python OOXML fallback)."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill
    except ImportError:
        return _export_rows_to_xlsx_minimal(sheet_title, headers, rows)

    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31] or "Report"
    ws.append(list(headers))

    header_fill = PatternFill(start_color="0F5E6B", end_color="0F5E6B", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF")
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font

    for row in rows:
        ws.append(["" if v is None else v for v in row])

    ws.freeze_panes = "A2"
    for col_cells in ws.columns:
        max_len = max(len(str(c.value or "")) for c in col_cells)
        ws.column_dimensions[col_cells[0].column_letter].width = min(max(max_len + 3, 10), 40)

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def _pdf_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _export_rows_to_pdf_minimal(
    title: str,
    subtitle: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> bytes:
    """Pure-Python PDF 1.4 landscape report generator (zero external dependencies fallback)."""
    lines: list[str] = [title, subtitle, "-" * 110]
    header_line = " | ".join(str(h)[:14].ljust(14) for h in headers[:8])
    lines.append(header_line)
    lines.append("-" * 110)
    for r in rows[:45]:
        lines.append(" | ".join(str("" if v is None else v)[:14].ljust(14) for v in r[:8]))

    stream_cmds = ["BT", "/F1 9 Tf", "36 560 Td", "13 TL"]
    for idx, line in enumerate(lines):
        esc = _pdf_escape(line.encode("latin-1", errors="replace").decode("latin-1"))
        if idx == 0:
            stream_cmds.append(f"({esc}) Tj")
        else:
            stream_cmds.append(f"T* ({esc}) Tj")
    stream_cmds.append("ET")
    stream_bytes = "\n".join(stream_cmds).encode("latin-1")

    objects = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 842 595] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Courier >> endobj\n",
        f"5 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1")
        + stream_bytes
        + b"\nendstream endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = [0]
    for obj in objects:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(offsets)}\n".encode("latin-1"))
    pdf.extend(b"0000000000 65535 f \n")
    for off in offsets[1:]:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))

    pdf.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def export_rows_to_pdf(
    title: str,
    subtitle: str,
    headers: Sequence[str],
    rows: Sequence[Sequence[Any]],
) -> bytes:
    """Exports a printable landscape PDF attendance/payroll report via ReportLab (or PDF 1.4 fallback)."""
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4, landscape
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ImportError:
        return _export_rows_to_pdf_minimal(title, subtitle, headers, rows)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=landscape(A4), leftMargin=24, rightMargin=24, topMargin=24, bottomMargin=24)
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"<b>{xml_escape(title)}</b>", styles["Title"]),
        Paragraph(xml_escape(subtitle), styles["Normal"]),
        Spacer(1, 12),
    ]

    table_data = [list(headers), *[["" if v is None else str(v) for v in r] for r in rows]]
    tbl = Table(table_data, repeatRows=1)
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F5E6B")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 7.5),
                ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F8FAFC")]),
            ]
        )
    )
    story.append(tbl)
    doc.build(story)
    return buf.getvalue()
