from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.crypto import encrypt_secret_str
from app.core.database import get_db
from app.core.live_bus import live_broadcaster
from app.core.security import UserRole
from app.models.entities import Branch, Device, User
from app.schemas.dto import DeviceCreate, DeviceOut, IngestionSummaryOut
from app.services.audit import record_audit
from app.services.punch_ingestor import ingest_punches
from app.services.usb_dat_parser import parse_zk_attlog_text
from app.services.zk_client import (
    ping_and_inspect_device,
    pull_attendance_from_device,
    sync_device_clock,
)

router = APIRouter(prefix="/devices", tags=["ZKTeco Biometric Devices"])


@router.post(
    "",
    response_model=DeviceOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def register_device(
    payload: DeviceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Device:
    if not db.get(Branch, payload.branch_id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Branch not found")

    sn = payload.serial_number.strip().upper()
    if db.execute(select(Device.id).where(Device.serial_number == sn)).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Device serial '{sn}' already registered")

    device = Device(
        branch_id=payload.branch_id,
        name=payload.name.strip(),
        serial_number=sn,
        model_name=payload.model_name,
        ip_address=payload.ip_address.strip() if payload.ip_address else None,
        port=payload.port,
        comm_key_encrypted=encrypt_secret_str(payload.comm_key.strip()),
        sync_mode=payload.sync_mode,
    )
    db.add(device)
    db.flush()
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="DEVICE_REGISTER",
        entity_type="Device",
        entity_id=device.id,
        details={"serial_number": device.serial_number, "ip": device.ip_address, "sync_mode": device.sync_mode},
    )
    db.commit()
    db.refresh(device)
    return device


@router.get("", response_model=list[DeviceOut])
def list_devices(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[Device]:
    stmt = select(Device).order_by(Device.name.asc())
    if current_user.role in {UserRole.BRANCH_MANAGER.value, UserRole.DEPT_SUPERVISOR.value} and current_user.branch_id:
        stmt = stmt.where(Device.branch_id == current_user.branch_id)
    return list(db.execute(stmt).scalars().all())


@router.post(
    "/{device_id}/ping",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
def ping_device(device_id: str, db: Session = Depends(get_db)) -> dict:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    try:
        info = ping_and_inspect_device(db, device)
        return {"status": "ONLINE", "device_info": info}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"ZKTeco connection failed: {exc}") from exc


@router.post(
    "/{device_id}/sync",
    response_model=IngestionSummaryOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
async def sync_device_logs(
    device_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IngestionSummaryOut:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    try:
        result = pull_attendance_from_device(db, device)
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"ZKTeco sync failed: {exc}") from exc

    record_audit(
        db,
        actor_user_id=current_user.id,
        action="DEVICE_MANUAL_SYNC",
        entity_type="Device",
        entity_id=device.id,
        details={"inserted": result.inserted, "duplicates": result.duplicates_skipped},
    )
    db.commit()

    for evt in result.live_events:
        await live_broadcaster.broadcast(evt)

    return IngestionSummaryOut(
        source=result.source,
        total_received=result.total_received,
        inserted=result.inserted,
        duplicates_skipped=result.duplicates_skipped,
        debounced_flagged=result.debounced_flagged,
    )


@router.post(
    "/{device_id}/sync-clock",
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN))],
)
def sync_clock_endpoint(device_id: str, db: Session = Depends(get_db)) -> dict:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")
    try:
        synced_time = sync_device_clock(db, device)
        return {"status": "OK", "synced_local_time": synced_time.isoformat()}
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=f"Clock sync failed: {exc}") from exc


@router.post(
    "/{device_id}/import-usb-dat",
    response_model=IngestionSummaryOut,
    dependencies=[Depends(require_roles(UserRole.SUPER_ADMIN, UserRole.HR_ADMIN, UserRole.BRANCH_MANAGER))],
)
async def import_usb_attlog_file(
    device_id: str,
    file: UploadFile = File(..., description="ZKTeco USB attlog.dat or SSR_AttLog.dat file"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> IngestionSummaryOut:
    device = db.get(Device, device_id)
    if not device:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Device not found")

    raw_bytes = await file.read()
    try:
        parsed = parse_zk_attlog_text(raw_bytes.decode("utf-8", errors="replace"))
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)) from exc

    result = ingest_punches(db, punches=parsed, source="USB_DAT", device=device)
    record_audit(
        db,
        actor_user_id=current_user.id,
        action="USB_ATTLOG_IMPORT",
        entity_type="Device",
        entity_id=device.id,
        details={
            "filename": file.filename,
            "total_received": result.total_received,
            "inserted": result.inserted,
            "duplicates_skipped": result.duplicates_skipped,
        },
    )
    db.commit()

    for evt in result.live_events:
        await live_broadcaster.broadcast(evt)

    return IngestionSummaryOut(
        source=result.source,
        total_received=result.total_received,
        inserted=result.inserted,
        duplicates_skipped=result.duplicates_skipped,
        debounced_flagged=result.debounced_flagged,
    )
