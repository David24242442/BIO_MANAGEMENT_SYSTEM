from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import Branch, Employee, Holiday, LeaveRequest, LeaveType, User
from app.schemas.dto import (
    ApprovalDecisionInput,
    HolidayCreate,
    HolidayOut,
    LeaveRequestCreate,
    LeaveRequestOut,
    LeaveTypeCreate,
    LeaveTypeOut,
)
from app.services.attendance_service import recompute_attendance_range
from app.services.audit import record_audit

router = APIRouter(prefix="/leaves", tags=["Public Holidays & Leave Workflows"])


@router.post(
    "/holidays",
    response_model=HolidayOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def create_holiday(
    payload: HolidayCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Holiday:
    if payload.branch_id and not db.get(Branch, payload.branch_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")

    hol = Holiday(
        name=payload.name.strip(),
        holiday_date=payload.holiday_date,
        branch_id=payload.branch_id,
        is_recurring_annual=payload.is_recurring_annual,
        overtime_multiplier_x100=payload.overtime_multiplier_x100,
    )
    db.add(hol)
    db.flush()

    # Automatically refresh daily attendance sheets for that holiday date
    recompute_attendance_range(
        db,
        date_from=hol.holiday_date,
        date_to=hol.holiday_date,
        branch_id=hol.branch_id,
    )
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="HOLIDAY_CREATE",
        entity_type="Holiday",
        entity_id=hol.id,
        details={"name": hol.name, "date": str(hol.holiday_date), "branch_id": hol.branch_id},
    )
    db.commit()
    db.refresh(hol)
    return hol


@router.get("/holidays", response_model=list[HolidayOut])
def list_holidays(
    year: int | None = None,
    branch_id: str | None = None,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Holiday]:
    rows = list(db.execute(select(Holiday).order_by(Holiday.holiday_date.asc())).scalars().all())
    if year is not None:
        rows = [h for h in rows if h.holiday_date.year == year or h.is_recurring_annual]
    if branch_id is not None:
        rows = [h for h in rows if h.branch_id in (None, branch_id)]
    return rows


@router.post(
    "/types",
    response_model=LeaveTypeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def create_leave_type(
    payload: LeaveTypeCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveType:
    code = payload.code.strip().upper()
    if db.execute(select(LeaveType.id).where(LeaveType.code == code)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Leave type '{code}' already exists")

    lt = LeaveType(
        code=code,
        name=payload.name.strip(),
        annual_quota_days=payload.annual_quota_days,
        is_paid=payload.is_paid,
        requires_approval=payload.requires_approval,
    )
    db.add(lt)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="LEAVE_TYPE_CREATE",
        entity_type="LeaveType",
        entity_id=lt.id,
        details={"code": lt.code, "is_paid": lt.is_paid},
    )
    db.commit()
    db.refresh(lt)
    return lt


@router.get("/types", response_model=list[LeaveTypeOut])
def list_leave_types(_: User = Depends(get_current_user), db: Session = Depends(get_db)) -> list[LeaveType]:
    return list(db.execute(select(LeaveType).order_by(LeaveType.name.asc())).scalars().all())


@router.post(
    "/requests",
    response_model=LeaveRequestOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[
        Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DEPT_SUPERVISOR))
    ],
)
def submit_leave_request(
    payload: LeaveRequestCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    if payload.end_date < payload.start_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date cannot precede start_date")
    if payload.is_half_day and payload.start_date != payload.end_date:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Half-day leave must be a single date")

    emp = db.get(Employee, payload.employee_id)
    lt = db.get(LeaveType, payload.leave_type_id)
    if not emp or not lt:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee or LeaveType not found")

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")
    if current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id != emp.department_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another department")

    # Prevent overlapping PENDING/APPROVED leave requests for the same employee
    overlap = db.execute(
        select(LeaveRequest.id).where(
            LeaveRequest.employee_id == emp.id,
            LeaveRequest.status.in_(["PENDING", "APPROVED"]),
            LeaveRequest.start_date <= payload.end_date,
            LeaveRequest.end_date >= payload.start_date,
        )
    ).scalar_one_or_none()
    if overlap:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Overlapping pending or approved leave request already exists for this employee",
        )

    auto_approve = not lt.requires_approval
    now = datetime.now(timezone.utc)
    req = LeaveRequest(
        employee_id=emp.id,
        leave_type_id=lt.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        is_half_day=payload.is_half_day,
        reason=payload.reason,
        status="APPROVED" if auto_approve else "PENDING",
        requested_by_user_id=current_user.id,
        reviewed_by_user_id=current_user.id if auto_approve else None,
        reviewed_at=now if auto_approve else None,
    )
    db.add(req)
    db.flush()

    if req.status == "APPROVED":
        recompute_attendance_range(
            db,
            date_from=req.start_date,
            date_to=req.end_date,
            employee_ids=[emp.id],
        )

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="LEAVE_REQUEST_SUBMIT",
        entity_type="LeaveRequest",
        entity_id=req.id,
        details={"employee_id": emp.id, "leave_type": lt.code, "status": req.status},
    )
    db.commit()
    db.refresh(req)
    return req


@router.post(
    "/requests/{leave_request_id}/decide",
    response_model=LeaveRequestOut,
    dependencies=[
        Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER, UserRole.DEPT_SUPERVISOR))
    ],
)
def decide_leave_request(
    leave_request_id: str,
    payload: ApprovalDecisionInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> LeaveRequest:
    req = db.get(LeaveRequest, leave_request_id)
    if not req:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Leave request not found")
    emp = db.get(Employee, req.employee_id)
    if emp:
        if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != emp.branch_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another branch")
        if current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id != emp.department_id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Employee belongs to another department")

    req.status = payload.decision
    req.reviewed_by_user_id = current_user.id
    req.reviewed_at = datetime.now(timezone.utc)
    req.review_comment = payload.comment

    recompute_attendance_range(
        db,
        date_from=req.start_date,
        date_to=req.end_date,
        employee_ids=[req.employee_id],
    )
    record_audit(
        db,
        actor_user_id=current_user.id,
        action=f"LEAVE_REQUEST_{payload.decision}",
        entity_type="LeaveRequest",
        entity_id=req.id,
        details={"employee_id": req.employee_id, "comment": payload.comment},
    )
    db.commit()
    db.refresh(req)
    return req


@router.get("/requests", response_model=list[LeaveRequestOut])
def list_leave_requests(
    status_filter: str | None = None,
    employee_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[LeaveRequest]:
    stmt = select(LeaveRequest).join(Employee, Employee.id == LeaveRequest.employee_id)
    if status_filter:
        stmt = stmt.where(LeaveRequest.status == status_filter.upper())
    if employee_id:
        stmt = stmt.where(LeaveRequest.employee_id == employee_id)
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Employee.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Employee.department_id == current_user.department_id)

    stmt = stmt.order_by(LeaveRequest.created_at.desc())
    return list(db.execute(stmt).scalars().all())
