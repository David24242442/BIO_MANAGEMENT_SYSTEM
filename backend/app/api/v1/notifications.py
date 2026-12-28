from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.database import get_db
from app.core.security import UserRole
from app.models.entities import AuditLog, NotificationOutbox, User
from app.schemas.dto import (
    AuditLogOut,
    NotificationDispatchSummaryOut,
    NotificationEnqueueInput,
    NotificationOutboxOut,
)
from app.services.audit import record_audit
from app.services.notifications import dispatch_due_notifications, enqueue_notification

router = APIRouter(prefix="/notifications", tags=["Notification Outbox & System Audit Logs"])


@router.get(
    "/outbox",
    response_model=list[NotificationOutboxOut],
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def list_notification_outbox(
    status_filter: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[NotificationOutbox]:
    stmt = select(NotificationOutbox).order_by(NotificationOutbox.created_at.desc()).limit(min(limit, 300))
    if status_filter:
        stmt = stmt.where(NotificationOutbox.status == status_filter.upper())
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/enqueue",
    response_model=NotificationOutboxOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def enqueue_alert(
    payload: NotificationEnqueueInput,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationOutbox:
    item = enqueue_notification(
        db,
        channel=payload.channel,
        recipient=payload.recipient,
        subject=payload.subject,
        body=payload.body,
        event_type=payload.event_type,
        ttl_minutes=payload.ttl_minutes,
    )
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="NOTIFICATION_ENQUEUE",
        entity_type="NotificationOutbox",
        entity_id=item.id,
        details={"channel": item.channel, "recipient": item.recipient, "event_type": item.event_type},
    )
    db.commit()
    db.refresh(item)
    return item


@router.post(
    "/dispatch-now",
    response_model=NotificationDispatchSummaryOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def dispatch_outbox_now(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationDispatchSummaryOut:
    stats = dispatch_due_notifications(db)
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="NOTIFICATION_DISPATCH_RUN",
        entity_type="NotificationOutbox",
        details={
            "checked": stats.checked,
            "sent": stats.sent,
            "requeued": stats.requeued,
            "failed": stats.failed,
            "expired": stats.expired,
        },
    )
    db.commit()
    return NotificationDispatchSummaryOut(
        checked=stats.checked,
        sent=stats.sent,
        requeued=stats.requeued,
        failed=stats.failed,
        expired=stats.expired,
    )


@router.get(
    "/audit-logs",
    response_model=list[AuditLogOut],
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def list_audit_logs(
    action: str | None = None,
    limit: int = 100,
    db: Session = Depends(get_db),
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(AuditLog.id.desc()).limit(min(limit, 500))
    if action:
        stmt = stmt.where(AuditLog.action == action.upper())
    return list(db.execute(stmt).scalars().all())
