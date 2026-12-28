from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import UserRole, create_access_token, hash_password, verify_password
from app.models.entities import User
from app.schemas.dto import LoginRequest, TokenResponse, UserCreate, UserOut
from app.services.audit import record_audit

router = APIRouter(prefix="/auth", tags=["Authentication & RBAC"])


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> TokenResponse:
    user = db.execute(select(User).where(User.email == payload.email.lower().strip())).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")

    user.last_login_at = datetime.now(timezone.utc)
    record_audit(
        db,
        actor_user_id=user.id,
        action="USER_LOGIN",
        entity_type="User",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
    )
    db.commit()

    token = create_access_token(
        subject=user.id,
        role=user.role,
        extra={"branch_id": user.branch_id, "department_id": user.department_id},
    )
    return TokenResponse(
        access_token=token,
        role=user.role,
        full_name=user.full_name,
        user_id=user.id,
    )


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user


@router.post(
    "/users",
    response_model=UserOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN))],
)
def create_user(
    payload: UserCreate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> User:
    email_norm = payload.email.lower().strip()
    exists = db.execute(select(User.id).where(User.email == email_norm)).scalar_one_or_none()
    if exists:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User email already exists")

    user = User(
        email=email_norm,
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=payload.role.value,
        branch_id=payload.branch_id,
        department_id=payload.department_id,
    )
    db.add(user)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="USER_CREATE",
        entity_type="User",
        entity_id=user.id,
        ip_address=request.client.host if request.client else None,
        details={"email": user.email, "role": user.role},
    )
    db.commit()
    db.refresh(user)
    return user


@router.get(
    "/users",
    response_model=list[UserOut],
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def list_users(db: Session = Depends(get_db)) -> list[User]:
    return list(db.execute(select(User).order_by(User.created_at.desc())).scalars().all())
