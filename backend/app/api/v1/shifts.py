from datetime import time
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import Department, Employee, EmployeeShiftAssignment, Shift, User
from app.schemas.dto import (
    DepartmentOut,
    DepartmentShiftUpdate,
    EmployeeShiftAssignmentCreate,
    EmployeeShiftAssignmentOut,
    ShiftCreate,
    ShiftOut,
)
from app.services.attendance_service import recompute_attendance_range
from app.services.audit import record_audit

router = APIRouter(prefix="/shifts", tags=["Shifts & Employee Rosters"])


def _parse_hhmm(raw: str, field_label: str) -> time:
    parts = raw.strip().split(":")
    if len(parts) not in (2, 3):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid {field_label} '{raw}' (use HH:MM)")
    try:
        hour = int(parts[0])
        minute = int(parts[1])
        sec = int(parts[2]) if len(parts) == 3 else 0
        return time(hour=hour, minute=minute, second=sec)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid {field_label} '{raw}'") from exc


@router.post(
    "",
    response_model=ShiftOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def create_shift(
    payload: ShiftCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Shift:
    code = payload.code.strip().upper()
    if db.execute(select(Shift.id).where(Shift.code == code)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Shift code '{code}' already exists")
    if db.execute(select(Shift.id).where(Shift.name == payload.name.strip())).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Shift name '{payload.name}' already exists")

    start_t = _parse_hhmm(payload.start_time, "start_time")
    end_t = _parse_hhmm(payload.end_time, "end_time")
    crosses = payload.crosses_midnight or (end_t <= start_t)

    if payload.is_default:
        db.execute(update(Shift).values(is_default=False))

    shift = Shift(
        code=code,
        name=payload.name.strip(),
        start_time=start_t,
        end_time=end_t,
        crosses_midnight=crosses,
        work_days_mask=payload.work_days_mask.upper().strip(),
        capture_lookback_mins=payload.capture_lookback_mins,
        capture_lookahead_mins=payload.capture_lookahead_mins,
        min_punch_gap_mins=payload.min_punch_gap_mins,
        grace_in_mins=payload.grace_in_mins,
        late_deduction_mode=payload.late_deduction_mode,
        early_out_grace_mins=payload.early_out_grace_mins,
        break_duration_mins=payload.break_duration_mins,
        min_overtime_mins=payload.min_overtime_mins,
        overtime_approval_mode=payload.overtime_approval_mode,
        weekend_ot_multiplier_x100=payload.weekend_ot_multiplier_x100,
        holiday_ot_multiplier_x100=payload.holiday_ot_multiplier_x100,
        half_day_min_work_mins=payload.half_day_min_work_mins,
        full_day_min_work_mins=payload.full_day_min_work_mins,
        is_default=payload.is_default,
    )
    db.add(shift)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="SHIFT_CREATE",
        entity_type="Shift",
        entity_id=shift.id,
        details={"code": shift.code, "start": str(start_t), "end": str(end_t), "crosses_midnight": crosses},
    )
    db.commit()
    db.refresh(shift)
    return shift


@router.get("", response_model=list[ShiftOut])
def list_shifts(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[Shift]:
    return list(db.execute(select(Shift).order_by(Shift.is_default.desc(), Shift.name.asc())).scalars().all())


@router.patch(
    "/departments/{department_id}/default-shift",
    response_model=DepartmentOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def assign_department_default_shift(
    department_id: str,
    payload: DepartmentShiftUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Department:
    dept = db.get(Department, department_id)
    if not dept:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Department not found")
    if payload.default_shift_id and not db.get(Shift, payload.default_shift_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Shift not found")

    dept.default_shift_id = payload.default_shift_id
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="DEPT_DEFAULT_SHIFT_SET",
        entity_type="Department",
        entity_id=dept.id,
        details={"default_shift_id": payload.default_shift_id},
    )
    db.commit()
    db.refresh(dept)
    return dept


@router.post(
    "/assignments",
    response_model=EmployeeShiftAssignmentOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DEPT_SUPERVISOR))
    ],
)
def assign_employee_shift(
    payload: EmployeeShiftAssignmentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> EmployeeShiftAssignment:
    if payload.effective_to and payload.effective_to < payload.effective_from:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="effective_to cannot precede effective_from")

    emp = db.get(Employee, payload.employee_id)
    shift = db.get(Shift, payload.shift_id)
    if not emp or not shift:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee or Shift not found")

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")
    if current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id != emp.department_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another department")

    assignment = EmployeeShiftAssignment(
        employee_id=emp.id,
        shift_id=shift.id,
        effective_from=payload.effective_from,
        effective_to=payload.effective_to,
    )
    db.add(assignment)
    db.flush()

    if payload.effective_to:
        recompute_attendance_range(
            db,
            date_from=payload.effective_from,
            date_to=payload.effective_to,
            employee_ids=[emp.id],
        )

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="EMPLOYEE_SHIFT_ASSIGN",
        entity_type="EmployeeShiftAssignment",
        entity_id=assignment.id,
        details={"employee_id": emp.id, "shift_code": shift.code, "from": str(payload.effective_from)},
    )
    db.commit()
    db.refresh(assignment)
    return assignment


@router.get("/assignments", response_model=list[EmployeeShiftAssignmentOut])
def list_shift_assignments(
    employee_id: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[EmployeeShiftAssignment]:
    stmt = select(EmployeeShiftAssignment).order_by(EmployeeShiftAssignment.effective_from.desc())
    if employee_id:
        stmt = stmt.where(EmployeeShiftAssignment.employee_id == employee_id)
    return list(db.execute(stmt).scalars().all())
