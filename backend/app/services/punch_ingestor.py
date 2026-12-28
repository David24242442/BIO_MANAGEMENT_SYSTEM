from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import Device, Employee, RawAttendanceLog
from app.services.punch_types import IngestionResult, ParsedPunch


def normalize_punch_timestamp(dt: datetime, tz_name: str | None = None) -> datetime:
    """Ensures every ZKTeco device timestamp is stored consistently in UTC."""
    if dt.tzinfo is None:
        zone = ZoneInfo(tz_name or get_settings().app_timezone)
        local_dt = dt.replace(tzinfo=zone)
        return local_dt.astimezone(timezone.utc)
    return dt.astimezone(timezone.utc)


def ingest_punches(
    db: Session,
    *,
    punches: list[ParsedPunch],
    source: str,
    device: Device | None = None,
    device_serial_override: str | None = None,
) -> IngestionResult:
    """Idempotent, debounced ingestion pipeline shared by TCP 4370, ADMS /iclock, and USB .dat."""
    settings = get_settings()
    debounce_window = timedelta(seconds=settings.zk_debounce_seconds)
    serial = device_serial_override or (device.serial_number if device else "USB_MANUAL")
    device_id = device.id if device else None

    if not punches:
        return IngestionResult(source, 0, 0, 0, 0, [])

    ordered = sorted(punches, key=lambda p: (p.biometric_pin, normalize_punch_timestamp(p.punched_at)))
    pins = {p.biometric_pin for p in ordered}

    emp_rows = db.execute(select(Employee).where(Employee.biometric_pin.in_(pins))).scalars().all()
    pin_to_emp: dict[int, Employee] = {e.biometric_pin: e for e in emp_rows}

    inserted = 0
    duplicates_skipped = 0
    debounced_flagged = 0
    live_events: list[dict] = []

    # Track latest valid non-ignored punch timestamp per PIN to evaluate anti-passback debounce
    last_valid_by_pin: dict[int, datetime] = {}

    for item in ordered:
        utc_ts = normalize_punch_timestamp(item.punched_at)

        # 1. Exact duplicate check: (biometric_pin, punched_at, device_serial)
        existing = db.execute(
            select(RawAttendanceLog.id).where(
                RawAttendanceLog.biometric_pin == item.biometric_pin,
                RawAttendanceLog.punched_at == utc_ts,
                RawAttendanceLog.device_serial == serial,
            )
        ).scalar_one_or_none()

        if existing is not None:
            duplicates_skipped += 1
            continue

        # 2. Anti-passback debounce check (prevents anxious double-taps within e.g. 180s)
        prior_ts = last_valid_by_pin.get(item.biometric_pin)
        if prior_ts is None:
            db_prior = db.execute(
                select(RawAttendanceLog.punched_at)
                .where(
                    RawAttendanceLog.biometric_pin == item.biometric_pin,
                    RawAttendanceLog.is_ignored_duplicate.is_(False),
                    RawAttendanceLog.punched_at <= utc_ts,
                    RawAttendanceLog.punched_at >= (utc_ts - debounce_window),
                )
                .order_by(RawAttendanceLog.punched_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            if db_prior is not None:
                prior_ts = normalize_punch_timestamp(db_prior)

        is_debounced = False
        if prior_ts is not None and abs((utc_ts - prior_ts).total_seconds()) < settings.zk_debounce_seconds:
            is_debounced = True
            debounced_flagged += 1
        else:
            last_valid_by_pin[item.biometric_pin] = utc_ts

        emp = pin_to_emp.get(item.biometric_pin)
        log_row = RawAttendanceLog(
            device_id=device_id,
            device_serial=serial,
            biometric_pin=item.biometric_pin,
            employee_id=emp.id if emp else None,
            punched_at=utc_ts,
            verify_mode=item.verify_mode,
            punch_state=item.punch_state,
            work_code=item.work_code,
            ingestion_source=source,
            is_ignored_duplicate=is_debounced,
        )
        db.add(log_row)
        db.flush()
        inserted += 1

        live_events.append(
            {
                "event": "attendance_punch",
                "log_id": log_row.id,
                "biometric_pin": item.biometric_pin,
                "employee_id": emp.id if emp else None,
                "employee_code": emp.employee_code if emp else None,
                "employee_name": emp.full_name if emp else f"Unmapped PIN #{item.biometric_pin}",
                "punched_at": utc_ts.isoformat(),
                "verify_mode": item.verify_mode,
                "punch_state": item.punch_state,
                "device_serial": serial,
                "source": source,
                "is_ignored_duplicate": is_debounced,
            }
        )

    if live_events:
        from app.services.attendance_service import recompute_for_ingested_events

        recompute_for_ingested_events(db, live_events)

    return IngestionResult(
        source=source,
        total_received=len(punches),
        inserted=inserted,
        duplicates_skipped=duplicates_skipped,
        debounced_flagged=debounced_flagged,
        live_events=live_events,
    )
