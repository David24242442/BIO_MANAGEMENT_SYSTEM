from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import AttendanceRegularization, DailyAttendance, Employee, User
from app.schemas.dto import (
    ApprovalDecisionInput,
    DailyAttendanceOut,
    OvertimeApprovalInput,
    RecomputeAttendanceInput,
    RecomputeSummaryOut,
    RegularizationCreate,
    RegularizationOut,
    TodayBoardSummaryOut,
)
from app.services.attendance_service import recompute_attendance_range
from app.services.audit import record_audit

router = APIRouter(prefix="/attendance", tags=["Daily Attendance, Exceptions & Regularizations"])


@router.post(
    "/recompute",
    response_model=RecomputeSummaryOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def recompute_daily_sheets(
    payload: RecomputeAttendanceInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecomputeSummaryOut:
    if (payload.date_to - payload.date_from).days > 370:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Date range cannot exceed 370 days")

    scoped_branch = payload.branch_id
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        scoped_branch = current_user.branch_id

    emp_ids = [payload.employee_id] if payload.employee_id else None
    emp_count, days_count, upserted = recompute_attendance_range(
        db,
        date_from=payload.date_from,
        date_to=payload.date_to,
        branch_id=scoped_branch,
        department_id=payload.department_id,
        employee_ids=emp_ids,
    )
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="ATTENDANCE_RECOMPUTE",
        entity_type="DailyAttendance",
        details={
            "date_from": str(payload.date_from),
            "date_to": str(payload.date_to),
            "employees": emp_count,
            "upserted": upserted,
        },
    )
    db.commit()
    return RecomputeSummaryOut(
        employees_processed=emp_count,
        days_evaluated=days_count,
        records_upserted=upserted,
    )


@router.get("/today-board", response_model=TodayBoardSummaryOut)
def get_today_live_board(
    target_date: date | None = None,
    branch_id: str | None = None,
    department_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TodayBoardSummaryOut:
    tz = ZoneInfo(get_settings().app_timezone)
    board_date = target_date or datetime.now(tz).date()

    scoped_branch = branch_id
    scoped_dept = department_id
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        scoped_branch = current_user.branch_id
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        scoped_dept = current_user.department_id

    # Ensure today's computed rows are fresh for all active scoped employees
    recompute_attendance_range(
        db,
        date_from=board_date,
        date_to=board_date,
        branch_id=scoped_branch,
        department_id=scoped_dept,
    )
    db.commit()

    stmt = (
        select(DailyAttendance)
        .join(Employee, Employee.id == DailyAttendance.employee_id)
        .where(
            DailyAttendance.attendance_date == board_date,
            Employee.employment_status == "ACTIVE",
        )
    )
    if scoped_branch:
        stmt = stmt.where(Employee.branch_id == scoped_branch)
    if scoped_dept:
        stmt = stmt.where(Employee.department_id == scoped_dept)

    rows = list(db.execute(stmt).scalars().all())

    present = sum(1 for r in rows if r.status in {"PRESENT", "HOLIDAY_WORKED", "WEEKEND_WORKED"})
    late = sum(1 for r in rows if r.status == "LATE")
    half_day = sum(1 for r in rows if r.status == "HALF_DAY")
    missed_out = sum(1 for r in rows if r.status == "MISSED_OUT")
    on_leave = sum(1 for r in rows if r.status in {"ON_LEAVE", "UNPAID_LEAVE"})
    absent = sum(1 for r in rows if r.status == "ABSENT")
    hol_wknd = sum(1 for r in rows if r.status in {"HOLIDAY", "WEEKEND"})

    return TodayBoardSummaryOut(
        target_date=board_date,
        total_active_employees=len(rows),
        present_on_time=present,
        late=late,
        half_day=half_day,
        missed_out=missed_out,
        on_leave=on_leave,
        absent_or_not_yet_in=absent,
        holiday_or_weekend=hol_wknd,
    )


@router.get("/daily", response_model=list[DailyAttendanceOut])
def list_daily_attendance(
    date_from: date,
    date_to: date,
    branch_id: str | None = None,
    department_id: str | None = None,
    employee_id: str | None = None,
    status_filter: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DailyAttendance]:
    stmt = (
        select(DailyAttendance)
        .join(Employee, Employee.id == DailyAttendance.employee_id)
        .where(
            DailyAttendance.attendance_date >= date_from,
            DailyAttendance.attendance_date <= date_to,
        )
    )
    if branch_id:
        stmt = stmt.where(Employee.branch_id == branch_id)
    if department_id:
        stmt = stmt.where(Employee.department_id == department_id)
    if employee_id:
        stmt = stmt.where(DailyAttendance.employee_id == employee_id)
    if status_filter:
        stmt = stmt.where(DailyAttendance.status == status_filter.upper())

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Employee.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Employee.department_id == current_user.department_id)

    stmt = stmt.order_by(DailyAttendance.attendance_date.desc(), Employee.full_name.asc())
    return list(db.execute(stmt).scalars().all())


@router.get("/exceptions", response_model=list[DailyAttendanceOut])
def list_attendance_exceptions(
    date_from: date,
    date_to: date,
    branch_id: str | None = None,
    department_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[DailyAttendance]:
    """Morning Exception Queue: surfaces MISSED_OUT, LATE, HALF_DAY, and ABSENT records."""
    stmt = (
        select(DailyAttendance)
        .join(Employee, Employee.id == DailyAttendance.employee_id)
        .where(
            DailyAttendance.attendance_date >= date_from,
            DailyAttendance.attendance_date <= date_to,
            DailyAttendance.status.in_(["MISSED_OUT", "LATE", "HALF_DAY", "ABSENT"]),
        )
    )
    if branch_id:
        stmt = stmt.where(Employee.branch_id == branch_id)
    if department_id:
        stmt = stmt.where(Employee.department_id == department_id)

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Employee.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Employee.department_id == current_user.department_id)

    stmt = stmt.order_by(DailyAttendance.attendance_date.desc())
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/daily/{daily_id}/approve-overtime",
    response_model=DailyAttendanceOut,
    dependencies=[
        Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DEPT_SUPERVISOR))
    ],
)
def approve_daily_overtime(
    daily_id: str,
    payload: OvertimeApprovalInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DailyAttendance:
    row = db.get(DailyAttendance, daily_id)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Daily attendance record not found")

    emp = db.get(Employee, row.employee_id)
    if emp:
        if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")
        if current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id != emp.department_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another department")

    prior = row.overtime_approved_mins
    row.overtime_approved_mins = payload.approved_overtime_mins
    if payload.remarks:
        row.remarks = f"{row.remarks}; OT Note: {payload.remarks}" if row.remarks else f"OT Note: {payload.remarks}"
    row.updated_at = datetime.now(timezone.utc)

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="OVERTIME_APPROVE",
        entity_type="DailyAttendance",
        entity_id=row.id,
        details={
            "employee_id": row.employee_id,
            "date": str(row.attendance_date),
            "prior_approved_mins": prior,
            "approved_overtime_mins": payload.approved_overtime_mins,
        },
    )
    db.commit()
    db.refresh(row)
    return row


@router.post(
    "/regularizations",
    response_model=RegularizationOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DEPT_SUPERVISOR))
    ],
)
def create_regularization(
    payload: RegularizationCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendanceRegularization:
    emp = db.get(Employee, payload.employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")
    if current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id != emp.department_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another department")

    if payload.regularization_type == "MISSED_PUNCH" and not (payload.override_in_at or payload.override_out_at):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="MISSED_PUNCH requires override_in_at and/or override_out_at",
        )
    if (
        payload.override_in_at
        and payload.override_out_at
        and payload.override_out_at <= payload.override_in_at
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="override_out_at must be later than override_in_at",
        )
    if payload.regularization_type == "SHORT_PERMISSION" and payload.excuse_mins <= 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SHORT_PERMISSION requires excuse_mins > 0",
        )

    can_auto_approve = payload.auto_approve and current_user.role in {
        UserRole.SUPER_ADMIN.value,
        UserRole.HR_ADMIN.value,
        UserRole.BRANCH_MANAGER.value,
    }
    now = datetime.now(timezone.utc)
    reg = AttendanceRegularization(
        employee_id=emp.id,
        attendance_date=payload.attendance_date,
        regularization_type=payload.regularization_type,
        override_in_at=payload.override_in_at,
        override_out_at=payload.override_out_at,
        excuse_mins=payload.excuse_mins,
        reason=payload.reason.strip(),
        status="APPROVED" if can_auto_approve else "PENDING",
        requested_by_user_id=current_user.id,
        reviewed_by_user_id=current_user.id if can_auto_approve else None,
        reviewed_at=now if can_auto_approve else None,
    )
    db.add(reg)
    db.flush()

    if reg.status == "APPROVED":
        recompute_attendance_range(
            db,
            date_from=reg.attendance_date,
            date_to=reg.attendance_date,
            employee_ids=[emp.id],
        )

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="REGULARIZATION_CREATE",
        entity_type="AttendanceRegularization",
        entity_id=reg.id,
        details={
            "employee_id": emp.id,
            "date": str(reg.attendance_date),
            "type": reg.regularization_type,
            "status": reg.status,
        },
    )
    db.commit()
    db.refresh(reg)
    return reg


@router.post(
    "/regularizations/{reg_id}/decide",
    response_model=RegularizationOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def decide_regularization(
    reg_id: str,
    payload: ApprovalDecisionInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> AttendanceRegularization:
    reg = db.get(AttendanceRegularization, reg_id)
    if not reg:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Regularization request not found")

    emp = db.get(Employee, reg.employee_id)
    if emp and current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")

    reg.status = payload.decision
    reg.reviewed_by_user_id = current_user.id
    reg.reviewed_at = datetime.now(timezone.utc)
    reg.review_comment = payload.comment

    recompute_attendance_range(
        db,
        date_from=reg.attendance_date,
        date_to=reg.attendance_date,
        employee_ids=[reg.employee_id],
    )
    record_audit(
        db,
        actor_user_id=current_user.id,
        action=f"REGULARIZATION_{payload.decision}",
        entity_type="AttendanceRegularization",
        entity_id=reg.id,
        details={"employee_id": reg.employee_id, "date": str(reg.attendance_date), "comment": payload.comment},
    )
    db.commit()
    db.refresh(reg)
    return reg


@router.get("/regularizations", response_model=list[RegularizationOut])
def list_regularizations(
    status_filter: str | None = None,
    employee_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[AttendanceRegularization]:
    stmt = select(AttendanceRegularization).join(Employee, Employee.id == AttendanceRegularization.employee_id)
    if status_filter:
        stmt = stmt.where(AttendanceRegularization.status == status_filter.upper())
    if employee_id:
        stmt = stmt.where(AttendanceRegularization.employee_id == employee_id)

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Employee.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Employee.department_id == current_user.department_id)

    stmt = stmt.order_by(AttendanceRegularization.created_at.desc())
    return list(db.execute(stmt).scalars().all())
