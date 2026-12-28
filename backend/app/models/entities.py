import uuid
from datetime import date, datetime, time, timezone

from sqlalchemy import (
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    Time,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


def _uuid_str() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Branch(Base):
    __tablename__ = "branches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    location: Mapped[str | None] = mapped_column(String(200), nullable=True)
    timezone: Mapped[str] = mapped_column(String(64), default="Africa/Accra", nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    departments: Mapped[list["Department"]] = relationship(back_populates="branch")
    devices: Mapped[list["Device"]] = relationship(back_populates="branch")
    employees: Mapped[list["Employee"]] = relationship(back_populates="branch")


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("branch_id", "code", name="uq_dept_branch_code"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    branch_id: Mapped[str] = mapped_column(String(36), ForeignKey("branches.id"), nullable=False, index=True)
    code: Mapped[str] = mapped_column(String(32), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    default_shift_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("shifts.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    branch: Mapped["Branch"] = relationship(back_populates="departments")
    employees: Mapped[list["Employee"]] = relationship(back_populates="department")


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    branch_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("branches.id"), nullable=True)
    department_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("departments.id"), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False, index=True)


class Device(Base):
    __tablename__ = "devices"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    branch_id: Mapped[str] = mapped_column(String(36), ForeignKey("branches.id"), nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    serial_number: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    model_name: Mapped[str | None] = mapped_column(String(64), default="ZKTeco K40", nullable=True)
    ip_address: Mapped[str | None] = mapped_column(String(64), nullable=True)
    port: Mapped[int] = mapped_column(Integer, default=4370, nullable=False)
    comm_key_encrypted: Mapped[str] = mapped_column(String(255), default="", nullable=False)
    sync_mode: Mapped[str] = mapped_column(String(32), default="TCP_POLL_LIVE", nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="OFFLINE", nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    branch: Mapped["Branch"] = relationship(back_populates="devices")


class Employee(Base):
    __tablename__ = "employees"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    branch_id: Mapped[str] = mapped_column(String(36), ForeignKey("branches.id"), nullable=False, index=True)
    department_id: Mapped[str] = mapped_column(String(36), ForeignKey("departments.id"), nullable=False, index=True)
    employee_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    biometric_pin: Mapped[int] = mapped_column(Integer, unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(140), nullable=False)
    designation: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True)
    email: Mapped[str | None] = mapped_column(String(160), nullable=True)
    device_privilege: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0=User, 14=Admin on ZKTeco
    employment_status: Mapped[str] = mapped_column(String(24), default="ACTIVE", nullable=False)
    joined_on: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    branch: Mapped["Branch"] = relationship(back_populates="employees")
    department: Mapped["Department"] = relationship(back_populates="employees")
    templates: Mapped[list["BiometricTemplate"]] = relationship(
        back_populates="employee", cascade="all, delete-orphan"
    )


class BiometricTemplate(Base):
    __tablename__ = "biometric_templates"
    __table_args__ = (UniqueConstraint("employee_id", "finger_index", name="uq_emp_finger_idx"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    finger_index: Mapped[int] = mapped_column(Integer, nullable=False)  # 0..9 on ZKTeco
    template_encrypted: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    template_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    template_version: Mapped[str] = mapped_column(String(16), default="VX10", nullable=False)
    source_device_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("devices.id"), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

    employee: Mapped["Employee"] = relationship(back_populates="templates")


class Shift(Base):
    __tablename__ = "shifts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    crosses_midnight: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    work_days_mask: Mapped[str] = mapped_column(String(40), default="MON,TUE,WED,THU,FRI", nullable=False)
    capture_lookback_mins: Mapped[int] = mapped_column(Integer, default=180, nullable=False)
    capture_lookahead_mins: Mapped[int] = mapped_column(Integer, default=360, nullable=False)
    min_punch_gap_mins: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    grace_in_mins: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    late_deduction_mode: Mapped[str] = mapped_column(String(24), default="FROM_SHIFT_START", nullable=False)
    early_out_grace_mins: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    break_duration_mins: Mapped[int] = mapped_column(Integer, default=60, nullable=False)
    min_overtime_mins: Mapped[int] = mapped_column(Integer, default=30, nullable=False)
    overtime_approval_mode: Mapped[str] = mapped_column(String(24), default="REQUIRES_APPROVAL", nullable=False)
    weekend_ot_multiplier_x100: Mapped[int] = mapped_column(Integer, default=150, nullable=False)
    holiday_ot_multiplier_x100: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    half_day_min_work_mins: Mapped[int] = mapped_column(Integer, default=240, nullable=False)
    full_day_min_work_mins: Mapped[int] = mapped_column(Integer, default=450, nullable=False)
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class EmployeeShiftAssignment(Base):
    __tablename__ = "employee_shift_assignments"
    __table_args__ = (Index("ix_emp_shift_dates", "employee_id", "effective_from", "effective_to"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    shift_id: Mapped[str] = mapped_column(String(36), ForeignKey("shifts.id"), nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class Holiday(Base):
    __tablename__ = "holidays"
    __table_args__ = (UniqueConstraint("holiday_date", "branch_id", "name", name="uq_holiday_date_branch"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    holiday_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    branch_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("branches.id"), nullable=True, index=True)
    is_recurring_annual: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    overtime_multiplier_x100: Mapped[int] = mapped_column(Integer, default=200, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class LeaveType(Base):
    __tablename__ = "leave_types"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    annual_quota_days: Mapped[int] = mapped_column(Integer, default=15, nullable=False)
    is_paid: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    requires_approval: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class LeaveRequest(Base):
    __tablename__ = "leave_requests"
    __table_args__ = (Index("ix_leave_emp_dates", "employee_id", "start_date", "end_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    leave_type_id: Mapped[str] = mapped_column(String(36), ForeignKey("leave_types.id"), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    is_half_day: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class AttendanceRegularization(Base):
    """Audited HR / Supervisor overlay for missed punches, short permissions, or off-site official duty."""

    __tablename__ = "attendance_regularizations"
    __table_args__ = (Index("ix_reg_emp_date", "employee_id", "attendance_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    # MISSED_PUNCH | SHORT_PERMISSION | OFFICIAL_DUTY
    regularization_type: Mapped[str] = mapped_column(String(32), nullable=False)
    override_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    override_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    excuse_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str] = mapped_column(String(255), nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    requested_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_by_user_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_comment: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class RawAttendanceLog(Base):
    __tablename__ = "raw_attendance_logs"
    __table_args__ = (
        UniqueConstraint("biometric_pin", "punched_at", "device_serial", name="uq_raw_punch_dedupe"),
        Index("ix_raw_logs_emp_punched", "employee_id", "punched_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    device_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("devices.id"), nullable=True, index=True)
    device_serial: Mapped[str] = mapped_column(String(64), default="UNKNOWN", nullable=False)
    biometric_pin: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    employee_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("employees.id"), nullable=True)
    punched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    verify_mode: Mapped[int] = mapped_column(Integer, default=1, nullable=False)  # 1 = Fingerprint
    punch_state: Mapped[int] = mapped_column(Integer, default=0, nullable=False)  # 0=In, 1=Out, 4=OT-In, 5=OT-Out
    work_code: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ingestion_source: Mapped[str] = mapped_column(String(24), nullable=False)  # TCP_LIVE | TCP_POLL | ADMS | USB_DAT
    is_ignored_duplicate: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    ingested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DailyAttendance(Base):
    __tablename__ = "daily_attendance"
    __table_args__ = (UniqueConstraint("employee_id", "attendance_date", name="uq_daily_emp_date"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    employee_id: Mapped[str] = mapped_column(String(36), ForeignKey("employees.id"), nullable=False, index=True)
    attendance_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    shift_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("shifts.id"), nullable=True)
    first_in_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    punch_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="ABSENT", nullable=False, index=True)
    worked_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    late_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    early_out_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    excused_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    overtime_raw_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    overtime_approved_mins: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    overtime_multiplier_x100: Mapped[int] = mapped_column(Integer, default=150, nullable=False)
    leave_request_id: Mapped[str | None] = mapped_column(String(36), ForeignKey("leave_requests.id"), nullable=True)
    regularization_id: Mapped[str | None] = mapped_column(
        String(36), ForeignKey("attendance_regularizations.id"), nullable=True
    )
    is_regularized: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    remarks: Mapped[str | None] = mapped_column(String(255), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class DeviceCommandQueue(Base):
    """Queued ADMS commands (/iclock/getrequest) for remote branch ZKTeco terminals."""

    __tablename__ = "device_command_queue"

    id: Mapped[int] = mapped_column(BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True)
    device_serial: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    command_payload: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="PENDING", nullable=False, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)


class NotificationOutbox(Base):
    """Transactional local outbox for SMS, Email, and WhatsApp alerts with offline retry & expiry."""

    __tablename__ = "notification_outbox"
    __table_args__ = (Index("ix_notif_status_next", "status", "next_attempt_at"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid_str)
    channel: Mapped[str] = mapped_column(String(20), nullable=False, index=True)  # EMAIL | SMS | WHATSAPP
    recipient: Mapped[str] = mapped_column(String(180), nullable=False)
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    event_type: Mapped[str] = mapped_column(String(64), default="GENERAL", nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(20), default="QUEUED", nullable=False, index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    max_attempts: Mapped[int] = mapped_column(Integer, default=5, nullable=False)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_utcnow, nullable=False)

