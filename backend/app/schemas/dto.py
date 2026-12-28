from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field

from app.core.security import UserRole


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    full_name: str
    user_id: str


class LoginRequest(BaseModel):
    email: str
    password: str


class UserCreate(BaseModel):
    email: str = Field(..., min_length=3, max_length=160)
    full_name: str = Field(..., min_length=2, max_length=140)
    password: str = Field(..., min_length=8, max_length=128)
    role: UserRole
    branch_id: str | None = None
    department_id: str | None = None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    full_name: str
    role: str
    branch_id: str | None
    department_id: str | None
    is_active: bool
    created_at: datetime


class BranchCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    location: str | None = None
    timezone: str = "Africa/Accra"


class BranchOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    location: str | None
    timezone: str
    is_active: bool


class DepartmentCreate(BaseModel):
    branch_id: str
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=120)
    default_shift_id: str | None = None


class DepartmentShiftUpdate(BaseModel):
    default_shift_id: str | None


class DepartmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    branch_id: str
    code: str
    name: str
    default_shift_id: str | None = None
    is_active: bool


class DeviceCreate(BaseModel):
    branch_id: str
    name: str = Field(..., min_length=2, max_length=120)
    serial_number: str = Field(..., min_length=2, max_length=64)
    model_name: str | None = "ZKTeco K40"
    ip_address: str | None = None
    port: int = Field(default=4370, ge=1, le=65535)
    comm_key: str = Field(default="0", description="Numeric ZKTeco communication password")
    sync_mode: str = Field(default="TCP_POLL_LIVE", pattern="^(TCP_POLL_LIVE|ADMS_PUSH|USB_ONLY)$")


class DeviceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    branch_id: str
    name: str
    serial_number: str
    model_name: str | None
    ip_address: str | None
    port: int
    sync_mode: str
    status: str
    last_seen_at: datetime | None
    last_sync_at: datetime | None
    is_active: bool


class EmployeeCreate(BaseModel):
    branch_id: str
    department_id: str
    employee_code: str = Field(..., min_length=2, max_length=40)
    biometric_pin: int = Field(..., ge=1, le=999999999)
    full_name: str = Field(..., min_length=2, max_length=140)
    designation: str | None = None
    phone: str | None = None
    email: str | None = None
    device_privilege: int = Field(default=0, description="0=Regular User, 14=Device Admin")
    joined_on: date | None = None


class EmployeeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    branch_id: str
    department_id: str
    employee_code: str
    biometric_pin: int
    full_name: str
    designation: str | None
    phone: str | None
    email: str | None
    device_privilege: int
    employment_status: str
    joined_on: date | None


class BiometricTemplateUpload(BaseModel):
    finger_index: int = Field(..., ge=0, le=9)
    template_base64: str
    template_version: str = "VX10"
    source_device_id: str | None = None


class BiometricTemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    finger_index: int
    template_hash: str
    template_version: str
    source_device_id: str | None
    updated_at: datetime


class RawAttendanceLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_id: str | None
    device_serial: str
    biometric_pin: int
    employee_id: str | None
    punched_at: datetime
    verify_mode: int
    punch_state: int
    ingestion_source: str
    is_ignored_duplicate: bool
    ingested_at: datetime


class IngestionSummaryOut(BaseModel):
    source: str
    total_received: int
    inserted: int
    duplicates_skipped: int
    debounced_flagged: int


# ==============================================================================
# Phase 2 Schemas: Shifts, Rosters, Holidays, Leaves, Regularizations & Daily Sheets
# ==============================================================================


class ShiftCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=80)
    start_time: str = Field(..., description="HH:MM format, e.g. 08:00 or 22:00")
    end_time: str = Field(..., description="HH:MM format, e.g. 17:00 or 06:00")
    crosses_midnight: bool = False
    work_days_mask: str = "MON,TUE,WED,THU,FRI"
    capture_lookback_mins: int = Field(default=180, ge=30, le=720)
    capture_lookahead_mins: int = Field(default=360, ge=30, le=720)
    min_punch_gap_mins: int = Field(default=30, ge=5, le=240)
    grace_in_mins: int = Field(default=15, ge=0, le=180)
    late_deduction_mode: str = Field(default="FROM_SHIFT_START", pattern="^(FROM_SHIFT_START|AFTER_GRACE)$")
    early_out_grace_mins: int = Field(default=10, ge=0, le=180)
    break_duration_mins: int = Field(default=60, ge=0, le=240)
    min_overtime_mins: int = Field(default=30, ge=0, le=300)
    overtime_approval_mode: str = Field(default="REQUIRES_APPROVAL", pattern="^(AUTO_APPROVE|REQUIRES_APPROVAL)$")
    weekend_ot_multiplier_x100: int = Field(default=150, ge=100, le=400)
    holiday_ot_multiplier_x100: int = Field(default=200, ge=100, le=400)
    half_day_min_work_mins: int = Field(default=240, ge=60, le=600)
    full_day_min_work_mins: int = Field(default=450, ge=120, le=960)
    is_default: bool = False


class ShiftOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    start_time: object
    end_time: object
    crosses_midnight: bool
    work_days_mask: str
    capture_lookback_mins: int
    capture_lookahead_mins: int
    min_punch_gap_mins: int
    grace_in_mins: int
    late_deduction_mode: str
    early_out_grace_mins: int
    break_duration_mins: int
    min_overtime_mins: int
    overtime_approval_mode: str
    weekend_ot_multiplier_x100: int
    holiday_ot_multiplier_x100: int
    half_day_min_work_mins: int
    full_day_min_work_mins: int
    is_default: bool
    is_active: bool


class EmployeeShiftAssignmentCreate(BaseModel):
    employee_id: str
    shift_id: str
    effective_from: date
    effective_to: date | None = None


class EmployeeShiftAssignmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    shift_id: str
    effective_from: date
    effective_to: date | None


class HolidayCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    holiday_date: date
    branch_id: str | None = None
    is_recurring_annual: bool = False
    overtime_multiplier_x100: int = Field(default=200, ge=100, le=400)


class HolidayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    name: str
    holiday_date: date
    branch_id: str | None
    is_recurring_annual: bool
    overtime_multiplier_x100: int


class LeaveTypeCreate(BaseModel):
    code: str = Field(..., min_length=2, max_length=32)
    name: str = Field(..., min_length=2, max_length=80)
    annual_quota_days: int = Field(default=15, ge=0, le=365)
    is_paid: bool = True
    requires_approval: bool = True


class LeaveTypeOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    code: str
    name: str
    annual_quota_days: int
    is_paid: bool
    requires_approval: bool
    is_active: bool


class LeaveRequestCreate(BaseModel):
    employee_id: str
    leave_type_id: str
    start_date: date
    end_date: date
    is_half_day: bool = False
    reason: str | None = Field(default=None, max_length=255)


class ApprovalDecisionInput(BaseModel):
    decision: str = Field(..., pattern="^(APPROVED|REJECTED)$")
    comment: str | None = Field(default=None, max_length=255)


class LeaveRequestOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    leave_type_id: str
    start_date: date
    end_date: date
    is_half_day: bool
    reason: str | None
    status: str
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    review_comment: str | None
    created_at: datetime


class RegularizationCreate(BaseModel):
    employee_id: str
    attendance_date: date
    regularization_type: str = Field(..., pattern="^(MISSED_PUNCH|SHORT_PERMISSION|OFFICIAL_DUTY)$")
    override_in_at: datetime | None = None
    override_out_at: datetime | None = None
    excuse_mins: int = Field(default=0, ge=0, le=480)
    reason: str = Field(..., min_length=3, max_length=255)
    auto_approve: bool = False


class RegularizationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    attendance_date: date
    regularization_type: str
    override_in_at: datetime | None
    override_out_at: datetime | None
    excuse_mins: int
    reason: str
    status: str
    reviewed_by_user_id: str | None
    reviewed_at: datetime | None
    review_comment: str | None
    created_at: datetime


class OvertimeApprovalInput(BaseModel):
    approved_overtime_mins: int = Field(..., ge=0, le=1440)
    remarks: str | None = Field(default=None, max_length=255)


class RecomputeAttendanceInput(BaseModel):
    date_from: date
    date_to: date
    branch_id: str | None = None
    department_id: str | None = None
    employee_id: str | None = None


class RecomputeSummaryOut(BaseModel):
    employees_processed: int
    days_evaluated: int
    records_upserted: int


class DailyAttendanceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    employee_id: str
    attendance_date: date
    shift_id: str | None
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
    updated_at: datetime


class TodayBoardSummaryOut(BaseModel):
    target_date: date
    total_active_employees: int
    present_on_time: int
    late: int
    half_day: int
    missed_out: int
    on_leave: int
    absent_or_not_yet_in: int
    holiday_or_weekend: int


# ==============================================================================
# Phase 4 Schemas: Payroll Summary, Muster Roll, Notification Outbox & Audit Logs
# ==============================================================================


class PayrollSummaryRowOut(BaseModel):
    employee_id: str
    employee_code: str
    biometric_pin: int
    full_name: str
    branch_name: str
    department_name: str
    scheduled_days: int
    days_worked: float
    paid_leave_days: float
    unpaid_or_absent_days: float
    holiday_days: int
    weekend_days: int
    missed_out_days: int
    total_worked_hours: float
    total_late_mins: int
    approved_regular_ot_hours: float
    approved_holiday_ot_hours: float
    payable_days: float


class MusterRollRowOut(BaseModel):
    employee_id: str
    employee_code: str
    full_name: str
    department_name: str
    days: dict[str, str]
    present_count: int
    late_count: int
    half_day_count: int
    absent_count: int
    leave_count: int


class MusterRollReportOut(BaseModel):
    year: int
    month: int
    days_in_month: int
    legend: dict[str, str]
    rows: list[MusterRollRowOut]


class NotificationEnqueueInput(BaseModel):
    channel: str = Field(..., pattern="^(EMAIL|SMS|WHATSAPP)$")
    recipient: str = Field(..., min_length=3, max_length=180)
    subject: str | None = Field(default=None, max_length=200)
    body: str = Field(..., min_length=1, max_length=2000)
    event_type: str = Field(default="MANUAL_ALERT", max_length=64)
    ttl_minutes: int = Field(default=360, ge=5, le=10080)


class NotificationOutboxOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    channel: str
    recipient: str
    subject: str | None
    body: str
    event_type: str
    status: str
    attempts: int
    max_attempts: int
    next_attempt_at: datetime
    expires_at: datetime | None
    last_error: str | None
    sent_at: datetime | None
    created_at: datetime


class NotificationDispatchSummaryOut(BaseModel):
    checked: int
    sent: int
    requeued: int
    failed: int
    expired: int


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: str | None
    action: str
    entity_type: str
    entity_id: str | None
    ip_address: str | None
    details_json: str | None
    created_at: datetime

