from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.live_bus import live_broadcaster
from app.models.entities import Device, DeviceCommandQueue
from app.services.punch_ingestor import ingest_punches
from app.services.usb_dat_parser import parse_zk_attlog_text

router = APIRouter(prefix="/iclock", tags=["ZKTeco ADMS / ICLOCK Push"])


@router.get("/cdata", response_class=PlainTextResponse)
def iclock_handshake(
    SN: str = Query(..., description="ZKTeco Terminal Serial Number"),
    db: Session = Depends(get_db),
) -> str:
    """Initial handshake sent by ZKTeco terminals when ADMS / Cloud Server URL points to this server."""
    device = db.execute(select(Device).where(Device.serial_number == SN)).scalar_one_or_none()
    if device:
        device.status = "ONLINE"
        device.last_seen_at = datetime.now(timezone.utc)
        db.commit()

    return (
        f"GET OPTION FROM: {SN}\n"
        "ATTLOGStamp=None\n"
        "OPERLOGStamp=9999\n"
        "ATTPHOTOStamp=None\n"
        "ErrorDelay=30\n"
        "Delay=10\n"
        "TransTimes=00:00;14:05\n"
        "TransInterval=1\n"
        "TransFlag=TransData AttLog\tOpLog\n"
        "Realtime=1\n"
        "Encrypt=0\n"
    )


@router.post("/cdata", response_class=PlainTextResponse)
async def iclock_push_data(
    request: Request,
    SN: str = Query(..., description="ZKTeco Terminal Serial Number"),
    table: str = Query(default="ATTLOG"),
    db: Session = Depends(get_db),
) -> Response:
    """Receives real-time ATTLOG records pushed over HTTP by ZKTeco standalone terminals."""
    body_bytes = await request.body()
    raw_text = body_bytes.decode("utf-8", errors="replace")

    device = db.execute(select(Device).where(Device.serial_number == SN)).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if device:
        device.status = "ONLINE"
        device.last_seen_at = now

    if table.upper() != "ATTLOG":
        db.commit()
        return PlainTextResponse("OK")

    parsed = parse_zk_attlog_text(raw_text)
    result = ingest_punches(
        db,
        punches=parsed,
        source="ADMS",
        device=device,
        device_serial_override=SN,
    )
    if device:
        device.last_sync_at = now
    db.commit()

    for evt in result.live_events:
        await live_broadcaster.broadcast(evt)

    return PlainTextResponse(f"OK: {len(parsed)}")


@router.get("/getrequest", response_class=PlainTextResponse)
def iclock_heartbeat_and_commands(
    SN: str = Query(...),
    db: Session = Depends(get_db),
) -> str:
    """Periodic heartbeat polled by ADMS terminals; dispatches any queued remote commands."""
    now = datetime.now(timezone.utc)
    device = db.execute(select(Device).where(Device.serial_number == SN)).scalar_one_or_none()
    if device:
        device.status = "ONLINE"
        device.last_seen_at = now

    cmd = (
        db.execute(
            select(DeviceCommandQueue)
            .where(DeviceCommandQueue.device_serial == SN, DeviceCommandQueue.status == "PENDING")
            .order_by(DeviceCommandQueue.id.asc())
            .limit(1)
        )
        .scalars()
        .first()
    )
    if cmd is None:
        db.commit()
        return "OK"

    cmd.status = "SENT"
    cmd.sent_at = now
    db.commit()
    return f"C:{cmd.id}:{cmd.command_payload}"


@router.post("/devicecmd", response_class=PlainTextResponse)
async def iclock_command_ack(
    request: Request,
    SN: str = Query(...),
    db: Session = Depends(get_db),
) -> str:
    """Receives execution acknowledgement (ID=<id>&Return=0) from ZKTeco ADMS terminal."""
    raw = (await request.body()).decode("utf-8", errors="replace")
    now = datetime.now(timezone.utc)
    for line in raw.splitlines():
        kv = dict(part.split("=", 1) for part in line.strip().split("&") if "=" in part)
        cmd_id_str = kv.get("ID", "")
        if cmd_id_str.isdigit():
            cmd = db.get(DeviceCommandQueue, int(cmd_id_str))
            if cmd and cmd.device_serial == SN:
                cmd.status = "ACKED" if kv.get("Return") == "0" else "FAILED"
                cmd.acked_at = now
    db.commit()
    return "OK"
