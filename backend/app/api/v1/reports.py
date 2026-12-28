import calendar
from datetime import date

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import Branch, DailyAttendance, Department, Employee, User
from app.schemas.dto import MusterRollReportOut, PayrollSummaryRowOut
from app.services.attendance_service import recompute_attendance_range
from app.services.report_exporter import (
    DailyRecordSlice,
    EmployeeMeta,
    aggregate_payroll_summary,
    build_muster_roll,
    export_rows_to_csv,
    export_rows_to_pdf,
    export_rows_to_xlsx,
)

router = APIRouter(prefix="/reports", tags=["Payroll & Attendance Reports (JSON / CSV / XLSX / PDF)"])


def _load_scoped_dataset(
    db: Session,
    current_user: User,
    date_from: date,
    date_to: date,
    branch_id: str | None,
    department_id: str | None,
    ensure_fresh: bool = True,
) -> tuple[list[EmployeeMeta], list[DailyRecordSlice], list[DailyAttendance]]:
    scoped_branch = branch_id
    scoped_dept = department_id
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        scoped_branch = current_user.branch_id
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        scoped_dept = current_user.department_id

    if ensure_fresh:
        recompute_attendance_range(
            db,
            date_from=date_from,
            date_to=date_to,
            branch_id=scoped_branch,
            department_id=scoped_dept,
        )
        db.commit()

    branches = {b.id: b.name for b in db.execute(select(Branch)).scalars().all()}
    depts = {d.id: d.name for d in db.execute(select(Department)).scalars().all()}

    emp_stmt = select(Employee).where(Employee.employment_status == "ACTIVE")
    if scoped_branch:
        emp_stmt = emp_stmt.where(Employee.branch_id == scoped_branch)
    if scoped_dept:
        emp_stmt = emp_stmt.where(Employee.department_id == scoped_dept)
    emp_stmt = emp_stmt.order_by(Employee.employee_code.asc())
    emp_rows = list(db.execute(emp_stmt).scalars().all())

    emp_metas = [
        EmployeeMeta(
            employee_id=e.id,
            employee_code=e.employee_code,
            biometric_pin=e.biometric_pin,
            full_name=e.full_name,
            branch_name=branches.get(e.branch_id, ""),
            department_name=depts.get(e.department_id, ""),
        )
        for e in emp_rows
    ]
    emp_ids = [e.id for e in emp_rows]
    if not emp_ids:
        return (emp_metas, [], [])

    daily_rows = list(
        db.execute(
            select(DailyAttendance)
            .where(
                DailyAttendance.employee_id.in_(emp_ids),
                DailyAttendance.attendance_date >= date_from,
                DailyAttendance.attendance_date <= date_to,
            )
            .order_by(DailyAttendance.attendance_date.asc())
        )
        .scalars()
        .all()
    )
    slices = [
        DailyRecordSlice(
            employee_id=r.employee_id,
            attendance_date=r.attendance_date,
            status=r.status,
            worked_mins=r.worked_mins,
            late_mins=r.late_mins,
            overtime_approved_mins=r.overtime_approved_mins,
            overtime_multiplier_x100=r.overtime_multiplier_x100,
        )
        for r in daily_rows
    ]
    return (emp_metas, slices, daily_rows)


def _file_response(content: bytes, fmt: str, filename_base: str) -> Response:
    media_map = {
        "csv": "text/csv; charset=utf-8",
        "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "pdf": "application/pdf",
    }
    return Response(
        content=content,
        media_type=media_map[fmt],
        headers={"Content-Disposition": f'attachment; filename="{filename_base}.{fmt}"'},
    )


@router.get("/payroll-summary")
def payroll_summary_report(
    date_from: date,
    date_to: date,
    branch_id: str | None = None,
    department_id: str | None = None,
    format: str = Query(default="json", pattern="^(json|csv|xlsx|pdf)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    emp_metas, slices, _ = _load_scoped_dataset(db, current_user, date_from, date_to, branch_id, department_id)
    summary = aggregate_payroll_summary(emp_metas, slices)

    if format == "json":
        return [PayrollSummaryRowOut(**row) for row in summary]

    headers = [
        "Emp Code",
        "ZK PIN",
        "Employee Name",
        "Branch",
        "Department",
        "Scheduled",
        "Worked Days",
        "Paid Leave",
        "Absent/Unpaid",
        "Holidays",
        "Missed Out",
        "Worked Hrs",
        "Late Mins",
        "OT 1.5x Hrs",
        "OT 2.0x Hrs",
        "Payable Days",
    ]
    table_rows = [
        [
            r["employee_code"],
            r["biometric_pin"],
            r["full_name"],
            r["branch_name"],
            r["department_name"],
            r["scheduled_days"],
            r["days_worked"],
            r["paid_leave_days"],
            r["unpaid_or_absent_days"],
            r["holiday_days"],
            r["missed_out_days"],
            r["total_worked_hours"],
            r["total_late_mins"],
            r["approved_regular_ot_hours"],
            r["approved_holiday_ot_hours"],
            r["payable_days"],
        ]
        for r in summary
    ]
    fname = f"payroll_summary_{date_from}_to_{date_to}"
    if format == "csv":
        return _file_response(export_rows_to_csv(headers, table_rows), "csv", fname)
    if format == "xlsx":
        return _file_response(export_rows_to_xlsx("Payroll Summary", headers, table_rows), "xlsx", fname)
    return _file_response(
        export_rows_to_pdf(
            "Payroll Attendance Summary",
            f"Period: {date_from} to {date_to}",
            headers,
            table_rows,
        ),
        "pdf",
        fname,
    )


@router.get("/muster-roll")
def monthly_muster_roll_report(
    year: int = Query(..., ge=2020, le=2100),
    month: int = Query(..., ge=1, le=12),
    branch_id: str | None = None,
    department_id: str | None = None,
    format: str = Query(default="json", pattern="^(json|csv|xlsx|pdf)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    days_in_month = calendar.monthrange(year, month)[1]
    d_from = date(year, month, 1)
    d_to = date(year, month, days_in_month)

    emp_metas, slices, _ = _load_scoped_dataset(db, current_user, d_from, d_to, branch_id, department_id)
    muster = build_muster_roll(year, month, emp_metas, slices)

    if format == "json":
        return MusterRollReportOut(**muster)

    day_headers = [str(d) for d in range(1, days_in_month + 1)]
    headers = ["Emp Code", "Employee Name", "Department", *day_headers, "P", "L", "HD", "A", "LV"]
    table_rows = [
        [
            r["employee_code"],
            r["full_name"],
            r["department_name"],
            *[r["days"][str(d)] for d in range(1, days_in_month + 1)],
            r["present_count"],
            r["late_count"],
            r["half_day_count"],
            r["absent_count"],
            r["leave_count"],
        ]
        for r in muster["rows"]
    ]
    fname = f"muster_roll_{year}_{month:02d}"
    if format == "csv":
        return _file_response(export_rows_to_csv(headers, table_rows), "csv", fname)
    if format == "xlsx":
        return _file_response(export_rows_to_xlsx(f"Muster {year}-{month:02d}", headers, table_rows), "xlsx", fname)
    return _file_response(
        export_rows_to_pdf(
            f"Monthly Attendance Muster Roll ({year}-{month:02d})",
            "Legend: P=Present, L=Late, HD=Half-Day, MO=Missed Out, A=Absent, LV=Paid Leave, H=Holiday, WO=Weekend",
            headers,
            table_rows,
        ),
        "pdf",
        fname,
    )


@router.get("/daily-register")
def daily_register_export(
    date_from: date,
    date_to: date,
    branch_id: str | None = None,
    department_id: str | None = None,
    format: str = Query(default="xlsx", pattern="^(csv|xlsx|pdf)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    emp_metas, _, daily_rows = _load_scoped_dataset(db, current_user, date_from, date_to, branch_id, department_id)
    emp_lookup = {e.employee_id: e for e in emp_metas}

    headers = [
        "Date",
        "Emp Code",
        "Employee Name",
        "Department",
        "First In (UTC)",
        "Last Out (UTC)",
        "Worked Mins",
        "Late Mins",
        "Approved OT Mins",
        "Status",
        "Remarks",
    ]
    table_rows = []
    for r in daily_rows:
        emp = emp_lookup.get(r.employee_id)
        table_rows.append(
            [
                str(r.attendance_date),
                emp.employee_code if emp else "",
                emp.full_name if emp else r.employee_id,
                emp.department_name if emp else "",
                r.first_in_at.strftime("%H:%M:%S") if r.first_in_at else "",
                r.last_out_at.strftime("%H:%M:%S") if r.last_out_at else "",
                r.worked_mins,
                r.late_mins,
                r.overtime_approved_mins,
                r.status,
                r.remarks or "",
            ]
        )

    fname = f"daily_register_{date_from}_to_{date_to}"
    if format == "csv":
        return _file_response(export_rows_to_csv(headers, table_rows), "csv", fname)
    if format == "xlsx":
        return _file_response(export_rows_to_xlsx("Daily Register", headers, table_rows), "xlsx", fname)
    return _file_response(
        export_rows_to_pdf(
            "Daily Attendance Register",
            f"Period: {date_from} to {date_to}",
            headers,
            table_rows,
        ),
        "pdf",
        fname,
    )
