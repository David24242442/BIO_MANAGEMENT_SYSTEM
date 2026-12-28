"""Deterministic 6-Stage Attendance Rule Calculator (Pure Python Domain Engine).

Evaluates raw biometric punches against day/night shifts, grace periods, anti-passback
minimum gaps, break deductions, overtime thresholds/multipliers, public holidays,
approved leaves, and HR regularizations (MISSED_PUNCH, SHORT_PERMISSION, OFFICIAL_DUTY).
"""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

WEEKDAY_CODES = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


@dataclass(frozen=True)
class ShiftPolicy:
    id: str
    code: str
    name: str
    start_time: time
    end_time: time
    crosses_midnight: bool = False
    work_days_mask: str = "MON,TUE,WED,THU,FRI"
    capture_lookback_mins: int = 180
    capture_lookahead_mins: int = 360
    min_punch_gap_mins: int = 30
    grace_in_mins: int = 15
    late_deduction_mode: str = "FROM_SHIFT_START"  # FROM_SHIFT_START | AFTER_GRACE
    early_out_grace_mins: int = 10
    break_duration_mins: int = 60
    min_overtime_mins: int = 30
    overtime_approval_mode: str = "REQUIRES_APPROVAL"  # AUTO_APPROVE | REQUIRES_APPROVAL
    weekend_ot_multiplier_x100: int = 150
    holiday_ot_multiplier_x100: int = 200
    half_day_min_work_mins: int = 240
    full_day_min_work_mins: int = 450


@dataclass(frozen=True)
class HolidayContext:
    id: str
    name: str
    overtime_multiplier_x100: int = 200


@dataclass(frozen=True)
class ApprovedLeaveContext:
    id: str
    leave_type_code: str
    leave_type_name: str
    is_paid: bool
    is_half_day: bool = False


@dataclass(frozen=True)
class ApprovedRegularizationContext:
    id: str
    regularization_type: str  # MISSED_PUNCH | SHORT_PERMISSION | OFFICIAL_DUTY
    override_in_at: datetime | None = None
    override_out_at: datetime | None = None
    excuse_mins: int = 0
    reason: str = ""


@dataclass(frozen=True)
class ComputedDailySheet:
    attendance_date: date
    shift_id: str
    first_in_at: datetime | None
    last_out_at: datetime | None
    punch_count: int
    status: str
    worked_mins: int
    late_mins: int
    early_out_mins: int
    excused_mins: int
    overtime_raw_mins: int
    overtime_approved_mins: int
    overtime_multiplier_x100: int
    leave_request_id: str | None
    regularization_id: str | None
    is_regularized: bool
    remarks: str | None


def compute_shift_window(
    attendance_date: date,
    shift: ShiftPolicy,
    tz_name: str = "Africa/Accra",
) -> tuple[datetime, datetime, datetime, datetime]:
    """Returns (scheduled_start_utc, scheduled_end_utc, envelope_start_utc, envelope_end_utc)."""
    tz = ZoneInfo(tz_name)
    local_start = datetime.combine(attendance_date, shift.start_time, tzinfo=tz)

    spans_next_day = shift.crosses_midnight or (shift.end_time <= shift.start_time)
    end_date = attendance_date + timedelta(days=1) if spans_next_day else attendance_date
    local_end = datetime.combine(end_date, shift.end_time, tzinfo=tz)

    env_start = local_start - timedelta(minutes=shift.capture_lookback_mins)
    env_end = local_end + timedelta(minutes=shift.capture_lookahead_mins)

    return (
        local_start.astimezone(timezone.utc),
        local_end.astimezone(timezone.utc),
        env_start.astimezone(timezone.utc),
        env_end.astimezone(timezone.utc),
    )


def _to_utc(dt: datetime, tz_name: str) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=ZoneInfo(tz_name)).astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_daily_attendance(
    *,
    attendance_date: date,
    shift: ShiftPolicy,
    raw_punch_timestamps: list[datetime],
    tz_name: str = "Africa/Accra",
    holiday: HolidayContext | None = None,
    approved_leave: ApprovedLeaveContext | None = None,
    regularizations: list[ApprovedRegularizationContext] | None = None,
    prior_approved_ot_mins: int | None = None,
) -> ComputedDailySheet:
    """Evaluates a single employee's attendance record for `attendance_date`."""
    regs = regularizations or []
    sched_start, sched_end, env_start, env_end = compute_shift_window(attendance_date, shift, tz_name)

    # Filter non-duplicate punches inside this shift's capture envelope
    valid_punches = sorted(
        dt_utc
        for raw_dt in raw_punch_timestamps
        if env_start <= (dt_utc := _to_utc(raw_dt, tz_name)) <= env_end
    )
    punch_count = len(valid_punches)

    first_in: datetime | None = valid_punches[0] if punch_count >= 1 else None
    last_out: datetime | None = None
    if punch_count >= 2:
        gap_mins = int((valid_punches[-1] - valid_punches[0]).total_seconds() // 60)
        if gap_mins >= shift.min_punch_gap_mins:
            last_out = valid_punches[-1]

    # Locate approved regularizations by category
    missed_punch_reg = next((r for r in regs if r.regularization_type == "MISSED_PUNCH"), None)
    permission_reg = next((r for r in regs if r.regularization_type == "SHORT_PERMISSION"), None)
    official_duty_reg = next((r for r in regs if r.regularization_type == "OFFICIAL_DUTY"), None)

    is_regularized = False
    primary_reg_id: str | None = None
    remarks_parts: list[str] = []

    # 1. Apply MISSED_PUNCH overrides
    if missed_punch_reg is not None:
        is_regularized = True
        primary_reg_id = missed_punch_reg.id
        if missed_punch_reg.override_in_at is not None:
            first_in = _to_utc(missed_punch_reg.override_in_at, tz_name)
        if missed_punch_reg.override_out_at is not None:
            last_out = _to_utc(missed_punch_reg.override_out_at, tz_name)
        if first_in and last_out and last_out < first_in:
            first_in, last_out = last_out, first_in
        remarks_parts.append(f"Missed-punch regularized ({missed_punch_reg.reason})")

    # Day classification flags
    weekday_code = WEEKDAY_CODES[attendance_date.weekday()]
    workdays = {d.strip().upper() for d in shift.work_days_mask.split(",") if d.strip()}
    is_scheduled_workday = weekday_code in workdays
    is_holiday = holiday is not None

    if holiday is not None:
        remarks_parts.append(f"Holiday: {holiday.name}")
    if approved_leave is not None:
        half_tag = " (Half-Day)" if approved_leave.is_half_day else ""
        remarks_parts.append(f"Leave: {approved_leave.leave_type_name}{half_tag}")

    # 2. Apply OFFICIAL_DUTY full-day off-site credit
    if official_duty_reg is not None:
        is_regularized = True
        primary_reg_id = primary_reg_id or official_duty_reg.id
        sched_gross = max(0, int((sched_end - sched_start).total_seconds() // 60))
        credited_work = max(0, sched_gross - shift.break_duration_mins)
        remarks_parts.append(f"Official duty ({official_duty_reg.reason})")
        return ComputedDailySheet(
            attendance_date=attendance_date,
            shift_id=shift.id,
            first_in_at=first_in or sched_start,
            last_out_at=last_out or sched_end,
            punch_count=punch_count,
            status="PRESENT",
            worked_mins=credited_work,
            late_mins=0,
            early_out_mins=0,
            excused_mins=0,
            overtime_raw_mins=0,
            overtime_approved_mins=prior_approved_ot_mins or 0,
            overtime_multiplier_x100=150,
            leave_request_id=approved_leave.id if approved_leave else None,
            regularization_id=primary_reg_id,
            is_regularized=True,
            remarks="; ".join(remarks_parts) if remarks_parts else None,
        )

    # 3. Handle Zero Punches or Single Unpaired Punch (MISSED_OUT)
    if first_in is None:
        if approved_leave is not None and not approved_leave.is_half_day:
            status = "ON_LEAVE" if approved_leave.is_paid else "UNPAID_LEAVE"
        elif is_holiday:
            status = "HOLIDAY"
        elif not is_scheduled_workday:
            status = "WEEKEND"
        elif approved_leave is not None and approved_leave.is_half_day:
            status = "HALF_DAY"
        else:
            status = "ABSENT"

        return ComputedDailySheet(
            attendance_date=attendance_date,
            shift_id=shift.id,
            first_in_at=None,
            last_out_at=None,
            punch_count=0,
            status=status,
            worked_mins=0,
            late_mins=0,
            early_out_mins=0,
            excused_mins=0,
            overtime_raw_mins=0,
            overtime_approved_mins=0,
            overtime_multiplier_x100=holiday.overtime_multiplier_x100 if holiday else 150,
            leave_request_id=approved_leave.id if approved_leave else None,
            regularization_id=primary_reg_id,
            is_regularized=is_regularized,
            remarks="; ".join(remarks_parts) if remarks_parts else None,
        )

    if last_out is None:
        # Employee checked in (or tapped twice within min_punch_gap_mins) and never checked out
        raw_late = 0
        if is_scheduled_workday and not is_holiday:
            in_diff = int((first_in - sched_start).total_seconds() // 60)
            if in_diff > shift.grace_in_mins:
                raw_late = (
                    (in_diff - shift.grace_in_mins)
                    if shift.late_deduction_mode == "AFTER_GRACE"
                    else in_diff
                )
        remarks_parts.append("Missing check-out punch")
        return ComputedDailySheet(
            attendance_date=attendance_date,
            shift_id=shift.id,
            first_in_at=first_in,
            last_out_at=None,
            punch_count=punch_count,
            status="MISSED_OUT",
            worked_mins=0,
            late_mins=raw_late,
            early_out_mins=0,
            excused_mins=0,
            overtime_raw_mins=0,
            overtime_approved_mins=0,
            overtime_multiplier_x100=150,
            leave_request_id=approved_leave.id if approved_leave else None,
            regularization_id=primary_reg_id,
            is_regularized=is_regularized,
            remarks="; ".join(remarks_parts),
        )

    # 4. Valid IN + OUT Pair -> Worked Minutes & Break Deduction
    gross_mins = max(0, int((last_out - first_in).total_seconds() // 60))
    deduct_break = (
        shift.break_duration_mins
        if gross_mins > (shift.half_day_min_work_mins + shift.break_duration_mins)
        else 0
    )
    worked_mins = max(0, gross_mins - deduct_break)

    # 5. Grace Period, Late Arrival, Early Departure & SHORT_PERMISSION Waiver
    late_mins = 0
    early_out_mins = 0
    excused_mins = 0

    if is_scheduled_workday and not is_holiday:
        in_diff = int((first_in - sched_start).total_seconds() // 60)
        if in_diff > shift.grace_in_mins:
            late_mins = (
                (in_diff - shift.grace_in_mins)
                if shift.late_deduction_mode == "AFTER_GRACE"
                else in_diff
            )

        out_diff = int((sched_end - last_out).total_seconds() // 60)
        if out_diff > shift.early_out_grace_mins:
            early_out_mins = out_diff

        if permission_reg is not None and permission_reg.excuse_mins > 0:
            is_regularized = True
            primary_reg_id = primary_reg_id or permission_reg.id
            budget = permission_reg.excuse_mins
            waived_late = min(late_mins, budget)
            late_mins -= waived_late
            budget -= waived_late

            waived_early = min(early_out_mins, budget)
            early_out_mins -= waived_early
            excused_mins = waived_late + waived_early
            remarks_parts.append(f"Permission {permission_reg.excuse_mins}m ({permission_reg.reason})")

    # 6. Overtime & Multiplier Calculation
    if is_holiday:
        ot_multiplier = holiday.overtime_multiplier_x100 if holiday else shift.holiday_ot_multiplier_x100
        ot_raw = worked_mins if worked_mins >= shift.min_overtime_mins else 0
    elif not is_scheduled_workday:
        ot_multiplier = shift.weekend_ot_multiplier_x100
        ot_raw = worked_mins if worked_mins >= shift.min_overtime_mins else 0
    else:
        ot_multiplier = 150
        pre_ot = max(0, int((sched_start - first_in).total_seconds() // 60))
        post_ot = max(0, int((last_out - sched_end).total_seconds() // 60))
        ot_raw = (pre_ot if pre_ot >= shift.min_overtime_mins else 0) + (
            post_ot if post_ot >= shift.min_overtime_mins else 0
        )

    if shift.overtime_approval_mode == "AUTO_APPROVE":
        ot_approved = ot_raw
    else:
        ot_approved = prior_approved_ot_mins if prior_approved_ot_mins is not None else 0

    # 7. Final Daily Status Classification
    effective_work = worked_mins + excused_mins
    if is_holiday:
        status = "HOLIDAY_WORKED"
    elif not is_scheduled_workday:
        status = "WEEKEND_WORKED"
    elif approved_leave is not None and approved_leave.is_half_day and effective_work >= shift.half_day_min_work_mins:
        status = "HALF_DAY"
    elif effective_work < shift.half_day_min_work_mins:
        status = "ABSENT"
    elif effective_work < shift.full_day_min_work_mins:
        status = "HALF_DAY"
    elif late_mins > 0:
        status = "LATE"
    else:
        status = "PRESENT"

    return ComputedDailySheet(
        attendance_date=attendance_date,
        shift_id=shift.id,
        first_in_at=first_in,
        last_out_at=last_out,
        punch_count=punch_count,
        status=status,
        worked_mins=worked_mins,
        late_mins=late_mins,
        early_out_mins=early_out_mins,
        excused_mins=excused_mins,
        overtime_raw_mins=ot_raw,
        overtime_approved_mins=ot_approved,
        overtime_multiplier_x100=ot_multiplier,
        leave_request_id=approved_leave.id if approved_leave else None,
        regularization_id=primary_reg_id,
        is_regularized=is_regularized,
        remarks="; ".join(remarks_parts) if remarks_parts else None,
    )
