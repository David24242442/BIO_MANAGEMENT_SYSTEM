import unittest
from datetime import date, datetime, time

from app.services.rule_calculator import (
    ApprovedLeaveContext,
    ApprovedRegularizationContext,
    HolidayContext,
    ShiftPolicy,
    evaluate_daily_attendance,
)


def _day_shift(
    *,
    late_mode: str = "FROM_SHIFT_START",
    ot_mode: str = "REQUIRES_APPROVAL",
) -> ShiftPolicy:
    return ShiftPolicy(
        id="shift-day-01",
        code="REG-DAY",
        name="Regular Day (08:00-17:00)",
        start_time=time(8, 0),
        end_time=time(17, 0),
        crosses_midnight=False,
        work_days_mask="MON,TUE,WED,THU,FRI",
        grace_in_mins=15,
        late_deduction_mode=late_mode,
        early_out_grace_mins=10,
        break_duration_mins=60,
        min_overtime_mins=30,
        overtime_approval_mode=ot_mode,
        half_day_min_work_mins=240,
        full_day_min_work_mins=450,
    )


def _night_shift() -> ShiftPolicy:
    return ShiftPolicy(
        id="shift-night-01",
        code="SEC-NIGHT",
        name="Security Night (22:00-06:00)",
        start_time=time(22, 0),
        end_time=time(6, 0),
        crosses_midnight=True,
        work_days_mask="MON,TUE,WED,THU,FRI,SAT,SUN",
        grace_in_mins=15,
        break_duration_mins=30,
        min_overtime_mins=30,
        overtime_approval_mode="AUTO_APPROVE",
        half_day_min_work_mins=210,
        full_day_min_work_mins=420,
    )


class Phase2RuleCalculatorTests(unittest.TestCase):
    def test_on_time_within_grace_period(self) -> None:
        # Monday 2026-12-28: arrives 08:12 (within 15m grace), leaves 17:05
        mon = date(2026, 12, 28)
        sheet = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[
                datetime(2026, 12, 28, 8, 12),
                datetime(2026, 12, 28, 17, 5),
            ],
        )
        self.assertEqual(sheet.status, "PRESENT")
        self.assertEqual(sheet.late_mins, 0)
        self.assertEqual(sheet.early_out_mins, 0)
        # Gross 533m - 60m lunch = 473m (>= 450m full day)
        self.assertEqual(sheet.worked_mins, 473)
        self.assertEqual(sheet.overtime_raw_mins, 0)  # 5m post-shift < 30m threshold

    def test_late_deduction_modes_from_shift_start_vs_after_grace(self) -> None:
        mon = date(2026, 12, 28)
        punches = [datetime(2026, 12, 28, 8, 25), datetime(2026, 12, 28, 17, 15)]

        strict_sheet = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(late_mode="FROM_SHIFT_START"),
            raw_punch_timestamps=punches,
        )
        self.assertEqual(strict_sheet.status, "LATE")
        self.assertEqual(strict_sheet.late_mins, 25)

        lenient_sheet = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(late_mode="AFTER_GRACE"),
            raw_punch_timestamps=punches,
        )
        self.assertEqual(lenient_sheet.status, "LATE")
        self.assertEqual(lenient_sheet.late_mins, 10)

    def test_single_punch_missed_out_and_missed_punch_regularization(self) -> None:
        mon = date(2026, 12, 28)
        # Only checked in at 08:03, forgot to punch out
        missed = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[datetime(2026, 12, 28, 8, 3)],
        )
        self.assertEqual(missed.status, "MISSED_OUT")
        self.assertEqual(missed.worked_mins, 0)

        # HR approves MISSED_PUNCH regularization supplying 17:02 checkout
        fixed = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[datetime(2026, 12, 28, 8, 3)],
            regularizations=[
                ApprovedRegularizationContext(
                    id="reg-001",
                    regularization_type="MISSED_PUNCH",
                    override_out_at=datetime(2026, 12, 28, 17, 2),
                    reason="Power outage at exit gate",
                )
            ],
        )
        self.assertEqual(fixed.status, "PRESENT")
        self.assertTrue(fixed.is_regularized)
        self.assertEqual(fixed.worked_mins, 479)

    def test_short_permission_waives_lateness_and_protects_full_day_status(self) -> None:
        mon = date(2026, 12, 28)
        # Arrived 09:45 (105m late), left 17:05 -> gross 440m - 60m break = 380m (< 450m full day!)
        without_perm = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[datetime(2026, 12, 28, 9, 45), datetime(2026, 12, 28, 17, 5)],
        )
        self.assertEqual(without_perm.status, "HALF_DAY")
        self.assertEqual(without_perm.late_mins, 105)

        # With approved 120m morning hospital permission -> 0 late, effective work 380 + 105 = 485m -> PRESENT!
        with_perm = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[datetime(2026, 12, 28, 9, 45), datetime(2026, 12, 28, 17, 5)],
            regularizations=[
                ApprovedRegularizationContext(
                    id="reg-perm-01",
                    regularization_type="SHORT_PERMISSION",
                    excuse_mins=120,
                    reason="Morning clinic appointment",
                )
            ],
        )
        self.assertEqual(with_perm.status, "PRESENT")
        self.assertEqual(with_perm.late_mins, 0)
        self.assertEqual(with_perm.excused_mins, 105)

    def test_official_duty_credits_full_shift_without_terminal_punches(self) -> None:
        mon = date(2026, 12, 28)
        sheet = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_day_shift(),
            raw_punch_timestamps=[],
            regularizations=[
                ApprovedRegularizationContext(
                    id="reg-duty-01",
                    regularization_type="OFFICIAL_DUTY",
                    reason="Tema Port customs clearance assignment",
                )
            ],
        )
        self.assertEqual(sheet.status, "PRESENT")
        self.assertEqual(sheet.worked_mins, 480)
        self.assertTrue(sheet.is_regularized)

    def test_cross_midnight_night_shift_pairing_and_auto_overtime(self) -> None:
        # Night shift Monday 2026-12-28 22:00 -> Tuesday 2026-12-29 06:00
        # Guard checks in 21:55 Dec 28, checks out 06:45 Dec 29 (45m post-shift OT)
        mon = date(2026, 12, 28)
        sheet = evaluate_daily_attendance(
            attendance_date=mon,
            shift=_night_shift(),
            raw_punch_timestamps=[
                datetime(2026, 12, 28, 21, 55),
                datetime(2026, 12, 29, 6, 45),
            ],
        )
        self.assertEqual(sheet.status, "PRESENT")
        self.assertEqual(sheet.late_mins, 0)
        # Gross 530m - 30m break = 500m worked
        self.assertEqual(sheet.worked_mins, 500)
        # 5m pre-shift (<30m ignored) + 45m post-shift (>=30m counted) = 45m OT auto-approved
        self.assertEqual(sheet.overtime_raw_mins, 45)
        self.assertEqual(sheet.overtime_approved_mins, 45)

    def test_holiday_weekend_and_leave_overlays(self) -> None:
        fri_christmas = date(2026, 12, 25)
        sat = date(2026, 12, 26)
        tue = date(2026, 12, 29)

        # 1. Public holiday off vs worked (2.0x multiplier)
        hol_ctx = HolidayContext(id="hol-xmas", name="Christmas Day", overtime_multiplier_x100=200)
        hol_off = evaluate_daily_attendance(
            attendance_date=fri_christmas,
            shift=_day_shift(),
            raw_punch_timestamps=[],
            holiday=hol_ctx,
        )
        self.assertEqual(hol_off.status, "HOLIDAY")

        hol_worked = evaluate_daily_attendance(
            attendance_date=fri_christmas,
            shift=_day_shift(ot_mode="AUTO_APPROVE"),
            raw_punch_timestamps=[datetime(2026, 12, 25, 9, 0), datetime(2026, 12, 25, 14, 0)],
            holiday=hol_ctx,
        )
        self.assertEqual(hol_worked.status, "HOLIDAY_WORKED")
        self.assertEqual(hol_worked.overtime_multiplier_x100, 200)
        self.assertEqual(hol_worked.overtime_raw_mins, 300)  # 5h <= 240+60 break cutoff -> 300m

        # 2. Saturday rest day off vs worked (1.5x multiplier)
        wknd_off = evaluate_daily_attendance(
            attendance_date=sat,
            shift=_day_shift(),
            raw_punch_timestamps=[],
        )
        self.assertEqual(wknd_off.status, "WEEKEND")

        wknd_worked = evaluate_daily_attendance(
            attendance_date=sat,
            shift=_day_shift(),
            raw_punch_timestamps=[datetime(2026, 12, 26, 8, 30), datetime(2026, 12, 26, 13, 0)],
            prior_approved_ot_mins=240,
        )
        self.assertEqual(wknd_worked.status, "WEEKEND_WORKED")
        self.assertEqual(wknd_worked.overtime_multiplier_x100, 150)
        self.assertEqual(wknd_worked.overtime_raw_mins, 270)
        self.assertEqual(wknd_worked.overtime_approved_mins, 240)  # Preserves manager-approved OT

        # 3. Paid vs Unpaid Approved Leave
        paid_lv = evaluate_daily_attendance(
            attendance_date=tue,
            shift=_day_shift(),
            raw_punch_timestamps=[],
            approved_leave=ApprovedLeaveContext("lv-1", "ANNUAL", "Annual Leave", is_paid=True),
        )
        self.assertEqual(paid_lv.status, "ON_LEAVE")

        unpaid_lv = evaluate_daily_attendance(
            attendance_date=tue,
            shift=_day_shift(),
            raw_punch_timestamps=[],
            approved_leave=ApprovedLeaveContext("lv-2", "UNPAID", "Unpaid Leave", is_paid=False),
        )
        self.assertEqual(unpaid_lv.status, "UNPAID_LEAVE")


if __name__ == "__main__":
    unittest.main()
