from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import Branch, Department, User
from app.schemas.dto import BranchCreate, BranchOut, DepartmentCreate, DepartmentOut
from app.services.audit import record_audit

router = APIRouter(prefix="/org", tags=["Organization (Branches & Departments)"])


@router.post(
    "/branches",
    response_model=BranchOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def create_branch(
    payload: BranchCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Branch:
    code = payload.code.upper().strip()
    if db.execute(select(Branch.id).where(Branch.code == code)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Branch code '{code}' already exists")

    branch = Branch(
        code=code,
        name=payload.name.strip(),
        location=payload.location,
        timezone=payload.timezone,
    )
    db.add(branch)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="BRANCH_CREATE",
        entity_type="Branch",
        entity_id=branch.id,
        details={"code": branch.code, "name": branch.name},
    )
    db.commit()
    db.refresh(branch)
    return branch


@router.get("/branches", response_model=list[BranchOut])
def list_branches(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Branch]:
    stmt = select(Branch).order_by(Branch.name.asc())
    if current_user.role in {UserRole.BRANCH_MANAGER.value, UserRole.DEPT_SUPERVISOR.value} and current_user.branch_id:
        stmt = stmt.where(Branch.id == current_user.branch_id)
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/departments",
    response_model=DepartmentOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def create_department(
    payload: DepartmentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Department:
    if not db.get(Branch, payload.branch_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id != payload.branch_id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Cannot create department in another branch")

    code = payload.code.upper().strip()
    existing = db.execute(
        select(Department.id).where(Department.branch_id == payload.branch_id, Department.code == code)
    ).scalar_one_or_none()
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Department code already exists in branch")

    dept = Department(
        branch_id=payload.branch_id,
        code=code,
        name=payload.name.strip(),
        default_shift_id=payload.default_shift_id,
    )
    db.add(dept)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="DEPARTMENT_CREATE",
        entity_type="Department",
        entity_id=dept.id,
        details={"branch_id": dept.branch_id, "code": dept.code},
    )
    db.commit()
    db.refresh(dept)
    return dept


@router.get("/departments", response_model=list[DepartmentOut])
def list_departments(
    branch_id: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Department]:
    stmt = select(Department).order_by(Department.name.asc())
    if branch_id:
        stmt = stmt.where(Department.branch_id == branch_id)
    if current_user.role == UserRole.BRANCH_MANAGER.value and current_user.branch_id:
        stmt = stmt.where(Department.branch_id == current_user.branch_id)
    elif current_user.role == UserRole.DEPT_SUPERVISOR.value and current_user.department_id:
        stmt = stmt.where(Department.id == current_user.department_id)
    return list(db.execute(stmt).scalars().all())
