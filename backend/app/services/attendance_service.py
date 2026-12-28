"""SQLAlchemy Persistence & Batch Recompute Orchestrator for Daily Attendance Sheets."""

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import (
    AttendanceRegularization,
    Branch,
    DailyAttendance,
    Department,
    Employee,
    EmployeeShiftAssignment,
    Holiday,
    LeaveRequest,
    LeaveType,
    RawAttendanceLog,
    Shift,
)
from app.services.rule_calculator import (
    ApprovedLeaveContext,
    ApprovedRegularizationContext,
    HolidayContext,
    ShiftPolicy,
    compute_shift_window,
    evaluate_daily_attendance,
)


def ensure_default_shift_and_leave_types(db: Session) -> Shift:
    """Seeds a standard Regular Day Shift (08:00-17:00) and core Leave Types if none exist."""
    default_shift = (
        db.execute(select(Shift).where(Shift.is_active.is_(True)).order_by(Shift.is_default.desc()))
        .scalars()
        .first()
    )
    if default_shift is None:
        default_shift = Shift(
            code="REG-DAY",
            name="Regular Day Shift (08:00 - 17:00)",
            start_time=time(8, 0),
            end_time=time(17, 0),
            crosses_midnight=False,
            work_days_mask="MON,TUE,WED,THU,FRI",
            grace_in_mins=15,
            early_out_grace_mins=10,
            break_duration_mins=60,
            min_overtime_mins=30,
            half_day_min_work_mins=240,
            full_day_min_work_mins=450,
            is_default=True,
            is_active=True,
        )
        db.add(default_shift)
        db.flush()

    has_leave_types = db.execute(select(LeaveType.id).limit(1)).scalar_one_or_none()
    if has_leave_types is None:
        seed_types = [
            LeaveType(code="ANNUAL", name="Annual Leave", annual_quota_days=15, is_paid=True),
            LeaveType(code="SICK", name="Sick / Medical Leave", annual_quota_days=10, is_paid=True),
            LeaveType(code="MATERNITY", name="Maternity Leave", annual_quota_days=84, is_paid=True),
            LeaveType(code="CASUAL", name="Casual / Compassionate Leave", annual_quota_days=5, is_paid=True),
            LeaveType(code="UNPAID", name="Unpaid Leave", annual_quota_days=30, is_paid=False),
        ]
        db.add_all(seed_types)
        db.flush()

    return default_shift


def _to_shift_policy(s: Shift) -> ShiftPolicy:
    return ShiftPolicy(
        id=s.id,
        code=s.code,
        name=s.name,
        start_time=s.start_time,
        end_time=s.end_time,
        crosses_midnight=s.crosses_midnight,
        work_days_mask=s.work_days_mask,
        capture_lookback_mins=s.capture_lookback_mins,
        capture_lookahead_mins=s.capture_lookahead_mins,
        min_punch_gap_mins=s.min_punch_gap_mins,
        grace_in_mins=s.grace_in_mins,
        late_deduction_mode=s.late_deduction_mode,
        early_out_grace_mins=s.early_out_grace_mins,
        break_duration_mins=s.break_duration_mins,
        min_overtime_mins=s.min_overtime_mins,
        overtime_approval_mode=s.overtime_approval_mode,
        weekend_ot_multiplier_x100=s.weekend_ot_multiplier_x100,
        holiday_ot_multiplier_x100=s.holiday_ot_multiplier_x100,
        half_day_min_work_mins=s.half_day_min_work_mins,
        full_day_min_work_mins=s.full_day_min_work_mins,
    )


def _resolve_shift_for_day(
    target_date: date,
    emp: Employee,
    assignments: list[EmployeeShiftAssignment],
    dept_map: dict[str, Department],
    shift_map: dict[str, ShiftPolicy],
    fallback_shift: ShiftPolicy,
) -> ShiftPolicy:
    # 1. Explicit Employee Roster Assignment covering target_date (most recent effective_from wins)
    matching = [
        a
        for a in assignments
        if a.effective_from <= target_date and (a.effective_to is None or a.effective_to >= target_date)
    ]
    if matching:
        chosen = max(matching, key=lambda a: a.effective_from)
        if chosen.shift_id in shift_map:
            return shift_map[chosen.shift_id]

    # 2. Department Default Shift
    dept = dept_map.get(emp.department_id)
    if dept and dept.default_shift_id and dept.default_shift_id in shift_map:
        return shift_map[dept.default_shift_id]

    # 3. Organization Default Shift
    return fallback_shift


def recompute_attendance_range(
    db: Session,
    *,
    date_from: date,
    date_to: date,
    branch_id: str | None = None,
    department_id: str | None = None,
    employee_ids: list[str] | None = None,
) -> tuple[int, int, int]:
    """Deterministically recomputes DailyAttendance rows for a date range and employee filter.
    Returns (employees_processed, days_evaluated, records_upserted).
    """
    if date_to < date_from:
        date_from, date_to = date_to, date_from

    default_shift_orm = ensure_default_shift_and_leave_types(db)
    all_shifts = db.execute(select(Shift)).scalars().all()
    shift_map: dict[str, ShiftPolicy] = {s.id: _to_shift_policy(s) for s in all_shifts}
    fallback_shift = shift_map[default_shift_orm.id]

    emp_stmt = select(Employee).where(Employee.employment_status == "ACTIVE")
    if branch_id:
        emp_stmt = emp_stmt.where(Employee.branch_id == branch_id)
    if department_id:
        emp_stmt = emp_stmt.where(Employee.department_id == department_id)
    if employee_ids:
        emp_stmt = emp_stmt.where(Employee.id.in_(employee_ids))

    employees = list(db.execute(emp_stmt).scalars().all())
    if not employees:
        return (0, 0, 0)

    emp_id_set = [e.id for e in employees]
    branches = {b.id: b for b in db.execute(select(Branch)).scalars().all()}
    depts = {d.id: d for d in db.execute(select(Department)).scalars().all()}

    # Preload rosters
    roster_rows = (
        db.execute(
            select(EmployeeShiftAssignment).where(
                EmployeeShiftAssignment.employee_id.in_(emp_id_set),
                EmployeeShiftAssignment.effective_from <= date_to,
                or_(
                    EmployeeShiftAssignment.effective_to.is_(None),
                    EmployeeShiftAssignment.effective_to >= date_from,
                ),
            )
        )
        .scalars()
        .all()
    )
    rosters_by_emp: dict[str, list[EmployeeShiftAssignment]] = {}
    for r in roster_rows:
        rosters_by_emp.setdefault(r.employee_id, []).append(r)

    # Preload holidays (exact dates + recurring month/day matches)
    holidays_all = list(db.execute(select(Holiday)).scalars().all())

    # Preload approved leaves + leave types
    leave_types = {lt.id: lt for lt in db.execute(select(LeaveType)).scalars().all()}
    leave_rows = (
        db.execute(
            select(LeaveRequest).where(
                LeaveRequest.employee_id.in_(emp_id_set),
                LeaveRequest.status == "APPROVED",
                LeaveRequest.start_date <= date_to,
                LeaveRequest.end_date >= date_from,
            )
        )
        .scalars()
        .all()
    )
    leaves_by_emp: dict[str, list[LeaveRequest]] = {}
    for lv in leave_rows:
        leaves_by_emp.setdefault(lv.employee_id, []).append(lv)

    # Preload approved regularizations
    reg_rows = (
        db.execute(
            select(AttendanceRegularization).where(
                AttendanceRegularization.employee_id.in_(emp_id_set),
                AttendanceRegularization.status == "APPROVED",
                AttendanceRegularization.attendance_date >= date_from,
                AttendanceRegularization.attendance_date <= date_to,
            )
        )
        .scalars()
        .all()
    )
    regs_by_emp_date: dict[tuple[str, date], list[ApprovedRegularizationContext]] = {}
    for reg in reg_rows:
        regs_by_emp_date.setdefault((reg.employee_id, reg.attendance_date), []).append(
            ApprovedRegularizationContext(
                id=reg.id,
                regularization_type=reg.regularization_type,
                override_in_at=reg.override_in_at,
                override_out_at=reg.override_out_at,
                excuse_mins=reg.excuse_mins,
                reason=reg.reason,
            )
        )

    # Preload non-ignored raw punches across wide UTC window (date_from - 1 day .. date_to + 2 days)
    utc_min = datetime.combine(date_from - timedelta(days=1), time(0, 0), tzinfo=timezone.utc)
    utc_max = datetime.combine(date_to + timedelta(days=2), time(23, 59, 59), tzinfo=timezone.utc)
    punch_rows = (
        db.execute(
            select(RawAttendanceLog)
            .where(
                RawAttendanceLog.employee_id.in_(emp_id_set),
                RawAttendanceLog.is_ignored_duplicate.is_(False),
                RawAttendanceLog.punched_at >= utc_min,
                RawAttendanceLog.punched_at <= utc_max,
            )
            .order_by(RawAttendanceLog.punched_at.asc())
        )
        .scalars()
        .all()
    )
    punches_by_emp: dict[str, list[datetime]] = {}
    for p in punch_rows:
        if p.employee_id:
            ts = p.punched_at if p.punched_at.tzinfo else p.punched_at.replace(tzinfo=timezone.utc)
            punches_by_emp.setdefault(p.employee_id, []).append(ts.astimezone(timezone.utc))

    # Preload existing DailyAttendance rows to preserve manually approved OT
    existing_rows = (
        db.execute(
            select(DailyAttendance).where(
                DailyAttendance.employee_id.in_(emp_id_set),
                DailyAttendance.attendance_date >= date_from,
                DailyAttendance.attendance_date <= date_to,
            )
        )
        .scalars()
        .all()
    )
    existing_map: dict[tuple[str, date], DailyAttendance] = {
        (row.employee_id, row.attendance_date): row for row in existing_rows
    }

    total_days = (date_to - date_from).days + 1
    records_upserted = 0
    default_tz = get_settings().app_timezone
    now_utc = datetime.now(timezone.utc)

    for emp in employees:
        branch = branches.get(emp.branch_id)
        tz_name = branch.timezone if branch and branch.timezone else default_tz
        emp_punches = punches_by_emp.get(emp.id, [])
        emp_rosters = rosters_by_emp.get(emp.id, [])
        emp_leaves = leaves_by_emp.get(emp.id, [])

        # Track punches claimed as a cross-midnight night-shift checkout so next day's shift doesn't reuse them
        claimed_night_checkouts: set[datetime] = set()

        for offset in range(total_days):
            cur_date = date_from + timedelta(days=offset)
            if emp.joined_on and cur_date < emp.joined_on:
                continue

            shift = _resolve_shift_for_day(cur_date, emp, emp_rosters, depts, shift_map, fallback_shift)
            _, _, env_start, env_end = compute_shift_window(cur_date, shift, tz_name)
            candidate_punches = [
                ts for ts in emp_punches if env_start <= ts <= env_end and ts not in claimed_night_checkouts
            ]

            # Match holiday (branch-specific takes precedence over org-wide)
            matched_hol: Holiday | None = None
            for h in holidays_all:
                date_matches = (h.holiday_date == cur_date) or (
                    h.is_recurring_annual
                    and h.holiday_date.month == cur_date.month
                    and h.holiday_date.day == cur_date.day
                )
                if date_matches and (h.branch_id == emp.branch_id or h.branch_id is None):
                    if matched_hol is None or h.branch_id == emp.branch_id:
                        matched_hol = h

            hol_ctx = (
                HolidayContext(
                    id=matched_hol.id,
                    name=matched_hol.name,
                    overtime_multiplier_x100=matched_hol.overtime_multiplier_x100,
                )
                if matched_hol
                else None
            )

            # Match approved leave covering cur_date
            matched_lv = next((lv for lv in emp_leaves if lv.start_date <= cur_date <= lv.end_date), None)
            lv_ctx: ApprovedLeaveContext | None = None
            if matched_lv and matched_lv.leave_type_id in leave_types:
                lt = leave_types[matched_lv.leave_type_id]
                lv_ctx = ApprovedLeaveContext(
                    id=matched_lv.id,
                    leave_type_code=lt.code,
                    leave_type_name=lt.name,
                    is_paid=lt.is_paid,
                    is_half_day=matched_lv.is_half_day,
                )

            existing = existing_map.get((emp.id, cur_date))
            prior_ot = existing.overtime_approved_mins if existing else None

            sheet = evaluate_daily_attendance(
                attendance_date=cur_date,
                shift=shift,
                raw_punch_timestamps=candidate_punches,
                tz_name=tz_name,
                holiday=hol_ctx,
                approved_leave=lv_ctx,
                regularizations=regs_by_emp_date.get((emp.id, cur_date), []),
                prior_approved_ot_mins=prior_ot,
            )

            if (shift.crosses_midnight or shift.end_time <= shift.start_time) and sheet.last_out_at is not None:
                claimed_night_checkouts.add(sheet.last_out_at)

            if existing:
                existing.shift_id = sheet.shift_id
                existing.first_in_at = sheet.first_in_at
                existing.last_out_at = sheet.last_out_at
                existing.punch_count = sheet.punch_count
                existing.status = sheet.status
                existing.worked_mins = sheet.worked_mins
                existing.late_mins = sheet.late_mins
                existing.early_out_mins = sheet.early_out_mins
                existing.excused_mins = sheet.excused_mins
                existing.overtime_raw_mins = sheet.overtime_raw_mins
                existing.overtime_approved_mins = sheet.overtime_approved_mins
                existing.overtime_multiplier_x100 = sheet.overtime_multiplier_x100
                existing.leave_request_id = sheet.leave_request_id
                existing.regularization_id = sheet.regularization_id
                existing.is_regularized = sheet.is_regularized
                existing.remarks = sheet.remarks
                existing.updated_at = now_utc
            else:
                new_row = DailyAttendance(
                    employee_id=emp.id,
                    attendance_date=cur_date,
                    shift_id=sheet.shift_id,
                    first_in_at=sheet.first_in_at,
                    last_out_at=sheet.last_out_at,
                    punch_count=sheet.punch_count,
                    status=sheet.status,
                    worked_mins=sheet.worked_mins,
                    late_mins=sheet.late_mins,
                    early_out_mins=sheet.early_out_mins,
                    excused_mins=sheet.excused_mins,
                    overtime_raw_mins=sheet.overtime_raw_mins,
                    overtime_approved_mins=sheet.overtime_approved_mins,
                    overtime_multiplier_x100=sheet.overtime_multiplier_x100,
                    leave_request_id=sheet.leave_request_id,
                    regularization_id=sheet.regularization_id,
                    is_regularized=sheet.is_regularized,
                    remarks=sheet.remarks,
                    updated_at=now_utc,
                )
                db.add(new_row)
                existing_map[(emp.id, cur_date)] = new_row

            records_upserted += 1

    db.flush()
    return (len(employees), total_days, records_upserted)


def recompute_for_ingested_events(db: Session, live_events: list[dict]) -> None:
    """Incrementally recomputes affected (employee_id, date - 1 .. date) pairs right after punch ingestion."""
    tz = ZoneInfo(get_settings().app_timezone)
    emp_dates: dict[str, set[date]] = {}

    for evt in live_events:
        if evt.get("is_ignored_duplicate"):
            continue
        emp_id = evt.get("employee_id")
        ts_iso = evt.get("punched_at")
        if not emp_id or not ts_iso:
            continue
        local_dt = datetime.fromisoformat(ts_iso).astimezone(tz)
        d = local_dt.date()
        # Include d - 1 so early-morning checkouts from last night's 22:00-06:00 shift update yesterday's record
        emp_dates.setdefault(emp_id, set()).update({d - timedelta(days=1), d})

    for emp_id, dates in emp_dates.items():
        recompute_attendance_range(
            db,
            date_from=min(dates),
            date_to=max(dates),
            employee_ids=[emp_id],
        )
