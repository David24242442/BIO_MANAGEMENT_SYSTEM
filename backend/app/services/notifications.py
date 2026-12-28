"""Offline-Resilient Notification Outbox & Provider Adapters (Email, SMS, WhatsApp).

All outbound notifications are written to `notification_outbox` first and delivered
asynchronously with exponential backoff and TTL expiry so internet outages on a
local office LAN never block biometric attendance or cause late-night SMS floods.
"""

from __future__ import annotations

import base64
import json
import smtplib
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from typing import Callable

from app.core.config import Settings, get_settings


class NotificationDeliveryError(RuntimeError):
    """Raised when an external SMTP, SMS, or WhatsApp provider rejects or fails delivery."""


@dataclass(frozen=True)
class DispatchStats:
    checked: int
    sent: int
    requeued: int
    failed: int
    expired: int


def compute_backoff_seconds(attempt_number: int) -> int:
    """Exponential backoff: 2m, 4m, 8m, 16m, 32m (capped at 60m)."""
    mins = min(2 ** max(1, attempt_number), 60)
    return mins * 60


def evaluate_outbox_failure(
    *,
    attempts: int,
    max_attempts: int,
    now_utc: datetime,
    expires_at: datetime | None,
) -> tuple[str, datetime]:
    """Determines next outbox status ('QUEUED' | 'FAILED' | 'EXPIRED') and next_attempt_at."""
    if expires_at is not None:
        exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
        if now_utc >= exp:
            return ("EXPIRED", now_utc)
    if attempts >= max_attempts:
        return ("FAILED", now_utc)
    next_try = now_utc + timedelta(seconds=compute_backoff_seconds(attempts))
    if expires_at is not None:
        exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
        if next_try >= exp:
            return ("EXPIRED", now_utc)
    return ("QUEUED", next_try)


def _post_json(url: str, payload: dict, headers: dict[str, str] | None = None, timeout: int = 12) -> str:
    req_headers = {"Content-Type": "application/json", **(headers or {})}
    req = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers=req_headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        if resp.status >= 400:
            raise NotificationDeliveryError(f"HTTP {resp.status} from {url}")
        return resp.read().decode("utf-8", errors="replace")


def send_email_smtp(settings: Settings, *, recipient: str, subject: str, body: str) -> None:
    if not settings.smtp_host:
        raise NotificationDeliveryError("SMTP_HOST is not configured in .env")
    msg = EmailMessage()
    msg["From"] = settings.smtp_from_email
    msg["To"] = recipient
    msg["Subject"] = subject or "Biometric Attendance Notification"
    msg.set_content(body)

    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=12) as server:
        if settings.smtp_use_tls:
            server.starttls()
        if settings.smtp_user:
            server.login(settings.smtp_user, settings.smtp_password)
        server.send_message(msg)


def send_sms_via_provider(settings: Settings, *, recipient: str, body: str) -> None:
    provider = settings.sms_provider.strip().lower()
    if provider in ("", "none"):
        raise NotificationDeliveryError("SMS_PROVIDER is set to 'none' (configure arkesel/hubtel/mnotify/twilio/webhook)")

    if provider == "arkesel":
        if not settings.sms_api_key:
            raise NotificationDeliveryError("SMS_API_KEY missing for Arkesel")
        _post_json(
            "https://sms.arkesel.com/api/v2/sms/send",
            {"sender": settings.sms_sender_id, "message": body, "recipients": [recipient]},
            headers={"api-key": settings.sms_api_key},
        )
        return

    if provider == "hubtel":
        if not settings.sms_api_key or not settings.sms_api_secret:
            raise NotificationDeliveryError("SMS_API_KEY (ClientId) and SMS_API_SECRET (ClientSecret) required for Hubtel")
        token = base64.b64encode(f"{settings.sms_api_key}:{settings.sms_api_secret}".encode("utf-8")).decode("ascii")
        _post_json(
            "https://smsc.hubtel.com/v1/messages/send",
            {"From": settings.sms_sender_id, "To": recipient, "Content": body},
            headers={"Authorization": f"Basic {token}"},
        )
        return

    if provider == "mnotify":
        if not settings.sms_api_key:
            raise NotificationDeliveryError("SMS_API_KEY missing for mNotify")
        qs = urllib.parse.urlencode({"key": settings.sms_api_key})
        _post_json(
            f"https://api.mnotify.com/api/sms/quick?{qs}",
            {"recipient": [recipient], "sender": settings.sms_sender_id, "message": body},
        )
        return

    if provider == "twilio":
        if not settings.sms_api_key or not settings.sms_api_secret:
            raise NotificationDeliveryError("SMS_API_KEY (Account SID) and SMS_API_SECRET (Auth Token) required for Twilio")
        token = base64.b64encode(f"{settings.sms_api_key}:{settings.sms_api_secret}".encode("utf-8")).decode("ascii")
        form_data = urllib.parse.urlencode({"From": settings.sms_sender_id, "To": recipient, "Body": body}).encode("utf-8")
        req = urllib.request.Request(
            f"https://api.twilio.com/2010-04-01/Accounts/{settings.sms_api_key}/Messages.json",
            data=form_data,
            headers={"Authorization": f"Basic {token}", "Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=12) as resp:
            if resp.status >= 400:
                raise NotificationDeliveryError(f"Twilio HTTP {resp.status}")
        return

    if provider == "webhook":
        if not settings.sms_webhook_url:
            raise NotificationDeliveryError("SMS_WEBHOOK_URL missing for webhook/GSM modem adapter")
        headers = {"Authorization": f"Bearer {settings.sms_api_key}"} if settings.sms_api_key else {}
        _post_json(
            settings.sms_webhook_url,
            {"sender": settings.sms_sender_id, "to": recipient, "message": body},
            headers=headers,
        )
        return

    raise NotificationDeliveryError(f"Unsupported SMS_PROVIDER '{provider}'")


def send_whatsapp_cloud(settings: Settings, *, recipient: str, body: str) -> None:
    if not settings.whatsapp_access_token or not (settings.whatsapp_api_url or settings.whatsapp_phone_number_id):
        raise NotificationDeliveryError("WhatsApp Cloud API credentials are not configured in .env")
    url = (
        settings.whatsapp_api_url
        or f"https://graph.facebook.com/v20.0/{settings.whatsapp_phone_number_id}/messages"
    )
    _post_json(
        url,
        {
            "messaging_product": "whatsapp",
            "to": recipient,
            "type": "text",
            "text": {"body": body},
        },
        headers={"Authorization": f"Bearer {settings.whatsapp_access_token}"},
    )


def dispatch_single_message(channel: str, recipient: str, subject: str | None, body: str) -> None:
    settings = get_settings()
    ch = channel.upper()
    if ch == "EMAIL":
        send_email_smtp(settings, recipient=recipient, subject=subject or "Attendance Alert", body=body)
    elif ch == "SMS":
        send_sms_via_provider(settings, recipient=recipient, body=body)
    elif ch == "WHATSAPP":
        send_whatsapp_cloud(settings, recipient=recipient, body=body)
    else:
        raise NotificationDeliveryError(f"Unknown notification channel '{channel}'")


def enqueue_notification(
    db,
    *,
    channel: str,
    recipient: str,
    body: str,
    subject: str | None = None,
    event_type: str = "GENERAL",
    ttl_minutes: int = 360,
):
    """Persists a notification to the local transactional outbox."""
    from app.models.entities import NotificationOutbox

    now = datetime.now(timezone.utc)
    item = NotificationOutbox(
        channel=channel.upper(),
        recipient=recipient.strip(),
        subject=subject,
        body=body,
        event_type=event_type,
        status="QUEUED",
        attempts=0,
        next_attempt_at=now,
        expires_at=now + timedelta(minutes=ttl_minutes),
    )
    db.add(item)
    db.flush()
    return item


def dispatch_due_notifications(
    db,
    *,
    limit: int = 50,
    sender_fn: Callable[[str, str, str | None, str], None] = dispatch_single_message,
) -> DispatchStats:
    """Processes queued outbox items due now with exponential backoff and TTL expiry."""
    from sqlalchemy import select
    from app.models.entities import NotificationOutbox

    now = datetime.now(timezone.utc)
    rows = (
        db.execute(
            select(NotificationOutbox)
            .where(
                NotificationOutbox.status == "QUEUED",
                NotificationOutbox.next_attempt_at <= now,
            )
            .order_by(NotificationOutbox.created_at.asc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    sent = requeued = failed = expired = 0
    for item in rows:
        if item.expires_at is not None:
            exp = item.expires_at if item.expires_at.tzinfo else item.expires_at.replace(tzinfo=timezone.utc)
            if now >= exp:
                item.status = "EXPIRED"
                item.last_error = "Expired before delivery window"
                expired += 1
                continue

        item.attempts += 1
        try:
            sender_fn(item.channel, item.recipient, item.subject, item.body)
            item.status = "SENT"
            item.sent_at = now
            item.last_error = None
            sent += 1
        except Exception as exc:
            item.last_error = str(exc)[:500]
            next_status, next_try = evaluate_outbox_failure(
                attempts=item.attempts,
                max_attempts=item.max_attempts,
                now_utc=now,
                expires_at=item.expires_at,
            )
            item.status = next_status
            item.next_attempt_at = next_try
            if next_status == "EXPIRED":
                expired += 1
            elif next_status == "FAILED":
                failed += 1
            else:
                requeued += 1

    db.flush()
    return DispatchStats(checked=len(rows), sent=sent, requeued=requeued, failed=failed, expired=expired)
