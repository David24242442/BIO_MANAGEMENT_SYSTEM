import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from app.api import iclock
from app.api.v1 import attendance, auth, devices, employees, leaves, notifications, org, reports, shifts
from app.core.config import get_settings
from app.core.database import Base, SessionLocal, engine
from app.core.live_bus import live_broadcaster
from app.core.security import UserRole, hash_password
from app.models.entities import User
from app.services.attendance_service import ensure_default_shift_and_leave_types
from app.workers.sync_scheduler import run_periodic_sync_loop


def bootstrap_database() -> None:
    Base.metadata.create_all(bind=engine)
    settings = get_settings()
    with SessionLocal() as db:
        has_any_user = db.execute(select(User.id).limit(1)).scalar_one_or_none()
        if has_any_user is None:
            admin = User(
                email=settings.bootstrap_admin_email.lower().strip(),
                full_name=settings.bootstrap_admin_name,
                password_hash=hash_password(settings.bootstrap_admin_password),
                role=UserRole.SUPER_ADMIN.value,
                is_active=True,
            )
            db.add(admin)
        ensure_default_shift_and_leave_types(db)
        db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    bootstrap_database()
    stop_event = asyncio.Event()
    sync_task: asyncio.Task | None = None
    if get_settings().enable_background_sync:
        sync_task = asyncio.create_task(run_periodic_sync_loop(stop_event))
    try:
        yield
    finally:
        stop_event.set()
        if sync_task is not None:
            sync_task.cancel()


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="On-Premise LAN Biometric Attendance Management API (ZKTeco + XAMPP/Docker + Vue 3)",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.get("/api/health", tags=["System"])
    def health_check() -> dict:
        return {"status": "ok", "app": settings.app_name, "version": "1.0.0", "timezone": settings.app_timezone}

    # REST API v1
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(org.router, prefix="/api/v1")
    app.include_router(devices.router, prefix="/api/v1")
    app.include_router(employees.router, prefix="/api/v1")
    app.include_router(shifts.router, prefix="/api/v1")
    app.include_router(leaves.router, prefix="/api/v1")
    app.include_router(attendance.router, prefix="/api/v1")
    app.include_router(reports.router, prefix="/api/v1")
    app.include_router(notifications.router, prefix="/api/v1")

    # ZKTeco ADMS / ICLOCK HTTP Push endpoints (proxied directly via XAMPP httpd /iclock/)
    app.include_router(iclock.router)

    # Live Reception WebSocket Stream (proxied via XAMPP httpd mod_proxy_wstunnel /ws/)
    @app.websocket("/ws/live-attendance")
    async def ws_live_attendance(websocket: WebSocket) -> None:
        await live_broadcaster.connect(websocket)
        try:
            while True:
                await websocket.receive_text()
        except WebSocketDisconnect:
            await live_broadcaster.disconnect(websocket)

    return app


app = create_app()
