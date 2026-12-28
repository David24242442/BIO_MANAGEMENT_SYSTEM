import hashlib
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.crypto import decrypt_bytes, decrypt_secret_str, encrypt_bytes
from app.models.entities import BiometricTemplate, Device, Employee
from app.services.punch_ingestor import IngestionResult, ParsedPunch, ingest_punches


def _build_zk_driver(device: Device):
    try:
        from zk import ZK
    except ImportError as exc:
        raise RuntimeError("pyzk package is required for TCP 4370 connections (pip install pyzk)") from exc

    if not device.ip_address:
        raise ValueError(f"Device '{device.name}' has no LAN IP address configured")
    comm_key_str = decrypt_secret_str(device.comm_key_encrypted)
    password = int(comm_key_str) if comm_key_str.isdigit() else 0
    return ZK(
        device.ip_address,
        port=device.port,
        timeout=get_settings().zk_connect_timeout_seconds,
        password=password,
        force_udp=False,
        ommit_ping=True,
    )


def ping_and_inspect_device(db: Session, device: Device) -> dict[str, Any]:
    """Connects over TCP 4370 using pyzk to verify reachability, CommKey auth, and buffer health."""
    zk = _build_zk_driver(device)
    conn = None
    try:
        conn = zk.connect()
        conn.read_sizes()
        info = {
            "serial_number": conn.get_serialnumber(),
            "firmware_version": conn.get_firmware_version(),
            "device_name": conn.get_device_name(),
            "device_time": conn.get_time().isoformat() if conn.get_time() else None,
            "users_count": getattr(conn, "users", 0),
            "fingers_count": getattr(conn, "fingers", 0),
            "records_count": getattr(conn, "records", 0),
            "records_max": getattr(conn, "rec_cap", 100000),
        }
        now = datetime.now(timezone.utc)
        device.status = "ONLINE"
        device.last_seen_at = now
        db.commit()
        return info
    except Exception:
        device.status = "OFFLINE"
        db.commit()
        raise
    finally:
        if conn:
            try:
                conn.disconnect()
            except Exception:
                pass


def pull_attendance_from_device(db: Session, device: Device) -> IngestionResult:
    """Polls buffered punches from ZKTeco port 4370 without wiping device flash memory."""
    zk = _build_zk_driver(device)
    conn = None
    try:
        conn = zk.connect()
        conn.disable_device()
        raw_records = conn.get_attendance() or []
        conn.enable_device()

        parsed = [
            ParsedPunch(
                biometric_pin=int(rec.user_id),
                punched_at=rec.timestamp,
                verify_mode=int(getattr(rec, "punch", 1)),
                punch_state=int(getattr(rec, "status", 0)),
            )
            for rec in raw_records
            if str(rec.user_id).isdigit()
        ]
        result = ingest_punches(db, punches=parsed, source="TCP_POLL", device=device)
        now = datetime.now(timezone.utc)
        device.status = "ONLINE"
        device.last_seen_at = now
        device.last_sync_at = now
        db.commit()
        return result
    finally:
        if conn:
            try:
                conn.enable_device()
                conn.disconnect()
            except Exception:
                pass


def sync_device_clock(db: Session, device: Device) -> datetime:
    """Synchronizes ZKTeco internal RTC clock with the local server timezone to eliminate drift."""
    zk = _build_zk_driver(device)
    conn = None
    try:
        conn = zk.connect()
        local_now = datetime.now(ZoneInfo(get_settings().app_timezone)).replace(tzinfo=None)
        conn.set_time(local_now)
        device.status = "ONLINE"
        device.last_seen_at = datetime.now(timezone.utc)
        db.commit()
        return local_now
    finally:
        if conn:
            try:
                conn.disconnect()
            except Exception:
                pass


def push_employee_and_templates_to_device(db: Session, device: Device, employee: Employee) -> int:
    """Creates/updates the Employee stub on a ZKTeco terminal and pushes any stored encrypted fingerprint templates."""
    zk = _build_zk_driver(device)
    conn = None
    try:
        conn = zk.connect()
        conn.disable_device()

        existing_users = conn.get_users() or []
        pin_str = str(employee.biometric_pin)
        matched = next((u for u in existing_users if str(u.user_id) == pin_str), None)
        uid = matched.uid if matched else (max((u.uid for u in existing_users), default=0) + 1)

        conn.set_user(
            uid=uid,
            name=employee.full_name[:24],
            privilege=employee.device_privilege,
            password="",
            group_id="",
            user_id=pin_str,
        )

        # Decrypt stored templates and push to terminal so employee doesn't have to re-enroll
        stored_templates = (
            db.execute(select(BiometricTemplate).where(BiometricTemplate.employee_id == employee.id))
            .scalars()
            .all()
        )
        from zk.finger import Finger

        finger_objs: list[Finger] = []
        for tpl in stored_templates:
            raw_tpl = decrypt_bytes(tpl.template_encrypted)
            finger_objs.append(Finger(uid=uid, fid=tpl.finger_index, valid=1, template=raw_tpl))

        if finger_objs:
            user_obj = next((u for u in (conn.get_users() or []) if str(u.user_id) == pin_str), None)
            if user_obj:
                conn.save_user_template(user_obj, finger_objs)

        conn.enable_device()
        device.status = "ONLINE"
        device.last_seen_at = datetime.now(timezone.utc)
        db.commit()
        return len(finger_objs)
    finally:
        if conn:
            try:
                conn.enable_device()
                conn.disconnect()
            except Exception:
                pass


def pull_employee_templates_from_device(db: Session, device: Device, employee: Employee) -> int:
    """Extracts enrolled VX10 fingerprint templates for an employee from ZKTeco and stores them AES-256-GCM encrypted."""
    zk = _build_zk_driver(device)
    conn = None
    try:
        conn = zk.connect()
        conn.disable_device()
        pin_str = str(employee.biometric_pin)
        users = conn.get_users() or []
        user_obj = next((u for u in users if str(u.user_id) == pin_str), None)
        if user_obj is None:
            conn.enable_device()
            return 0

        templates = conn.get_templates() or []
        emp_fingers = [t for t in templates if t.uid == user_obj.uid and t.template]
        conn.enable_device()

        saved = 0
        now = datetime.now(timezone.utc)
        for f in emp_fingers:
            raw_bytes = bytes(f.template)
            digest = hashlib.sha256(raw_bytes).hexdigest()
            enc_blob = encrypt_bytes(raw_bytes)

            existing = db.execute(
                select(BiometricTemplate).where(
                    BiometricTemplate.employee_id == employee.id,
                    BiometricTemplate.finger_index == f.fid,
                )
            ).scalar_one_or_none()

            if existing:
                existing.template_encrypted = enc_blob
                existing.template_hash = digest
                existing.source_device_id = device.id
                existing.updated_at = now
            else:
                db.add(
                    BiometricTemplate(
                        employee_id=employee.id,
                        finger_index=f.fid,
                        template_encrypted=enc_blob,
                        template_hash=digest,
                        template_version="VX10",
                        source_device_id=device.id,
                        updated_at=now,
                    )
                )
            saved += 1

        device.status = "ONLINE"
        device.last_seen_at = now
        db.commit()
        return saved
    finally:
        if conn:
            try:
                conn.enable_device()
                conn.disconnect()
            except Exception:
                pass
