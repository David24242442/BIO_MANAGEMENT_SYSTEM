import asyncio
import logging
from datetime import datetime
from zoneinfo import ZoneInfo
from sqlalchemy import select

from app.core.config import get_settings
from app.core.database import SessionLocal
from app.models.entities import Device
from app.services.zk_client import pull_attendance_from_device, sync_device_clock

logger = logging.getLogger("bio_attendance.scheduler")


def poll_all_lan_devices() -> None:
    """Scheduled reconciliation job: pulls buffered punches from all active TCP_POLL_LIVE ZKTeco terminals."""
    with SessionLocal() as db:
        devices = (
            db.execute(
                select(Device).where(
                    Device.is_active.is_(True),
                    Device.sync_mode == "TCP_POLL_LIVE",
                    Device.ip_address.is_not(None),
                )
            )
            .scalars()
            .all()
        )
        for dev in devices:
            try:
                res = pull_attendance_from_device(db, dev)
                logger.info(
                    "Polled ZKTeco '%s' (%s): inserted=%d dupes=%d",
                    dev.name,
                    dev.ip_address,
                    res.inserted,
                    res.duplicates_skipped,
                )
            except Exception as exc:
                logger.warning("ZKTeco poll failed for '%s' (%s): %s", dev.name, dev.ip_address, exc)


def nightly_clock_sync_all_devices() -> None:
    """Nightly RTC clock synchronization to eliminate terminal clock drift."""
    with SessionLocal() as db:
        devices = (
            db.execute(
                select(Device).where(
                    Device.is_active.is_(True),
                    Device.sync_mode == "TCP_POLL_LIVE",
                    Device.ip_address.is_not(None),
                )
            )
            .scalars()
            .all()
        )
        for dev in devices:
            try:
                sync_device_clock(db, dev)
            except Exception as exc:
                logger.warning("Nightly clock sync failed for '%s': %s", dev.name, exc)


def flush_notification_outbox() -> None:
    """Attempts delivery of any due queued Email/SMS/WhatsApp alerts when internet is reachable."""
    from app.services.notifications import dispatch_due_notifications

    with SessionLocal() as db:
        stats = dispatch_due_notifications(db)
        db.commit()
        if stats.checked > 0:
            logger.info(
                "Notification outbox flushed: checked=%d sent=%d requeued=%d expired=%d failed=%d",
                stats.checked,
                stats.sent,
                stats.requeued,
                stats.expired,
                stats.failed,
            )


async def run_periodic_sync_loop(stop_event: asyncio.Event) -> None:
    """Lightweight native asyncio periodic worker (no external Redis/APScheduler daemon needed on XAMPP)."""
    settings = get_settings()
    last_clock_sync_day: int | None = None

    while not stop_event.is_set():
        await asyncio.to_thread(poll_all_lan_devices)
        await asyncio.to_thread(flush_notification_outbox)

        local_now = datetime.now(ZoneInfo(settings.app_timezone))
        if local_now.hour == 2 and last_clock_sync_day != local_now.day:
            await asyncio.to_thread(nightly_clock_sync_all_devices)
            last_clock_sync_day = local_now.day

        try:
            await asyncio.wait_for(stop_event.wait(), timeout=settings.zk_poll_interval_seconds)
        except TimeoutError:
            continue
