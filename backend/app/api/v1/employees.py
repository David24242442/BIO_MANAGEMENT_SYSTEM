import base64
import hashlib
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.crypto import encrypt_bytes
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import BiometricTemplate, Branch, Department, Device, Employee, RawAttendanceLog, User
from app.schemas.dto import (
    BiometricTemplateOut,
    BiometricTemplateUpload,
    EmployeeCreate,
    EmployeeOut,
    RawAttendanceLogOut,
)
from app.services.audit import record_audit
from app.services.zk_client import (
    pull_employee_templates_from_device,
    push_employee_and_templates_to_device,
)

router = APIRouter(tags=["Employees, Biometrics & Raw Logs"])


@router.post(
    "/employees",
    response_model=EmployeeOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def create_employee(
    payload: EmployeeCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Employee:
    if not db.get(Branch, payload.branch_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    dept = db.get(Department, payload.department_id)
    if not dept or dept.branch_id != payload.branch_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Department does not belong to branch")

    emp_code = payload.employee_code.strip().upper()
    if db.execute(select(Employee.id).where(Employee.employee_code == emp_code)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Employee code '{emp_code}' already exists")
    if db.execute(select(Employee.id).where(Employee.biometric_pin == payload.biometric_pin)).scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Biometric PIN '{payload.biometric_pin}' is already assigned to another employee",
        )

    emp = Employee(
        branch_id=payload.branch_id,
        department_id=payload.department_id,
        employee_code=emp_code,
        biometric_pin=payload.biometric_pin,
        full_name=payload.full_name.strip(),
        designation=payload.designation,
        phone=payload.phone,
        email=payload.email,
        device_privilege=payload.device_privilege,
        joined_on=payload.joined_on,
    )
    db.add(emp)
    db.flush()

    # Backfill any previously captured unmapped raw punches matching this biometric_pin
    unmapped_logs = (
        db.execute(
            select(RawAttendanceLog).where(
                RawAttendanceLog.biometric_pin == emp.biometric_pin,
                RawAttendanceLog.employee_id.is_(None),
            )
        )
        .scalars()
        .all()
    )
    for log_row in unmapped_logs:
        log_row.employee_id = emp.id

    if unmapped_logs:
        from app.services.attendance_service import recompute_for_ingested_events

        db.flush()
        backfill_events = [
            {
                "employee_id": emp.id,
                "punched_at": r.punched_at.isoformat(),
                "is_ignored_duplicate": r.is_ignored_duplicate,
            }
            for r in unmapped_logs
        ]
        recompute_for_ingested_events(db, backfill_events)

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="EMPLOYEE_CREATE",
        entity_type="Employee",
        entity_id=emp.id,
        details={"employee_code": emp.employee_code, "biometric_pin": emp.biometric_pin},
    )
    db.commit()
    db.refresh(emp)
    return emp


@router.get("/employees", response_model=list[EmployeeOut])
def list_employees(
    branch_id: str | None = None,
    department_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Employee]:
    stmt = select(Employee).order_by(Employee.full_name.asc())
    if branch_id:
        stmt = stmt.where(Employee.branch_id == branch_id)
    if department_id:
        stmt = stmt.where(Employee.department_id == department_id)

    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Employee.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Employee.department_id == current_user.department_id)

    return list(db.execute(stmt).scalars().all())


@router.post(
    "/employees/{employee_id}/templates",
    response_model=BiometricTemplateOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def store_biometric_template(
    employee_id: str,
    payload: BiometricTemplateUpload,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> BiometricTemplate:
    emp = db.get(Employee, employee_id)
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee not found")

    try:
        raw_bytes = base64.b64decode(payload.template_base64, validate=True)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid base64 fingerprint template") from exc

    digest = hashlib.sha256(raw_bytes).hexdigest()
    encrypted = encrypt_bytes(raw_bytes)
    now = datetime.now(timezone.utc)

    tpl = db.execute(
        select(BiometricTemplate).where(
            BiometricTemplate.employee_id == emp.id,
            BiometricTemplate.finger_index == payload.finger_index,
        )
    ).scalar_one_or_none()

    if tpl:
        tpl.template_encrypted = encrypted
        tpl.template_hash = digest
        tpl.template_version = payload.template_version
        tpl.source_device_id = payload.source_device_id
        tpl.updated_at = now
    else:
        tpl = BiometricTemplate(
            employee_id=emp.id,
            finger_index=payload.finger_index,
            template_encrypted=encrypted,
            template_hash=digest,
            template_version=payload.template_version,
            source_device_id=payload.source_device_id,
            updated_at=now,
        )
        db.add(tpl)

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="BIOMETRIC_TEMPLATE_UPSERT",
        entity_type="Employee",
        entity_id=emp.id,
        details={"finger_index": payload.finger_index, "sha256": digest},
    )
    db.commit()
    db.refresh(tpl)
    return tpl


@router.get("/employees/{employee_id}/templates", response_model=list[BiometricTemplateOut])
def list_employee_templates(
    employee_id: str,
    db: Session = Depends(get_db),
    _: User = Depends(get_current_user),
) -> list[BiometricTemplate]:
    return list(
        db.execute(
            select(BiometricTemplate)
            .where(BiometricTemplate.employee_id == employee_id)
            .order_by(BiometricTemplate.finger_index.asc())
        )
        .scalars()
        .all()
    )


@router.post(
    "/employees/{employee_id}/push-to-device/{device_id}",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def push_employee_device_endpoint(
    employee_id: str,
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    emp = db.get(Employee, employee_id)
    device = db.get(Device, device_id)
    if not emp or not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee or Device not found")
    try:
        pushed_fingers = push_employee_and_templates_to_device(db, device, emp)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"ZKTeco push failed: {exc}") from exc

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="EMPLOYEE_PUSH_TO_DEVICE",
        entity_type="Employee",
        entity_id=emp.id,
        details={"device_id": device.id, "pushed_fingers": pushed_fingers},
    )
    db.commit()
    return {"status": "OK", "biometric_pin": emp.biometric_pin, "pushed_templates": pushed_fingers}


@router.post(
    "/employees/{employee_id}/pull-templates/{device_id}",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def pull_employee_templates_endpoint(
    employee_id: str,
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    emp = db.get(Employee, employee_id)
    device = db.get(Device, device_id)
    if not emp or not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Employee or Device not found")
    try:
        pulled_count = pull_employee_templates_from_device(db, device, emp)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"ZKTeco pull failed: {exc}") from exc

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="EMPLOYEE_PULL_TEMPLATES",
        entity_type="Employee",
        entity_id=emp.id,
        details={"device_id": device.id, "pulled_templates": pulled_count},
    )
    db.commit()
    return {"status": "OK", "biometric_pin": emp.biometric_pin, "pulled_templates": pulled_count}


@router.get("/attendance/raw-logs", response_model=list[RawAttendanceLogOut])
def list_raw_attendance_logs(
    employee_id: str | None = None,
    biometric_pin: int | None = None,
    limit: int = 100,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[RawAttendanceLog]:
    stmt = select(RawAttendanceLog).order_by(RawAttendanceLog.punched_at.desc()).limit(min(limit, 500))
    if employee_id:
        stmt = stmt.where(RawAttendanceLog.employee_id == employee_id)
    if biometric_pin is not None:
        stmt = stmt.where(RawAttendanceLog.biometric_pin == biometric_pin)
    return list(db.execute(stmt).scalars().all())
