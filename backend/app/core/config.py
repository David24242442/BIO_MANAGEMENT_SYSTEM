import os
from functools import lru_cache
from pathlib import Path
from pydantic import BaseModel


def _load_dotenv_files() -> None:
    for candidate in (Path(".env"), Path("../.env")):
        if candidate.is_file():
            for raw_line in candidate.read_text(encoding="utf-8").splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                key = k.strip()
                val = v.strip().strip('"').strip("'")
                os.environ.setdefault(key, val)


class Settings(BaseModel):
    app_name: str = "Biometric Attendance Management System"
    app_env: str = "development"
    app_timezone: str = "Africa/Accra"
    database_url: str = "sqlite:///./bio_attendance.db"

    jwt_secret_key: str = "dev_only_secret_change_in_production_64_chars_minimum_0123456789"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 480

    biometric_master_key: str = "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef"

    bootstrap_admin_email: str = "admin@attendance.local"
    bootstrap_admin_password: str = "ChangeMe@123!"
    bootstrap_admin_name: str = "System Administrator"

    enable_background_sync: bool = False
    zk_poll_interval_seconds: int = 300
    zk_debounce_seconds: int = 180
    zk_connect_timeout_seconds: int = 8

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from_email: str = "attendance@company.local"
    smtp_use_tls: bool = True

    sms_provider: str = "none"  # none | arkesel | hubtel | mnotify | twilio | webhook
    sms_api_key: str = ""
    sms_api_secret: str = ""
    sms_sender_id: str = "ATTENDANCE"
    sms_webhook_url: str = ""

    whatsapp_api_url: str = ""
    whatsapp_access_token: str = ""
    whatsapp_phone_number_id: str = ""


@lru_cache
def get_settings() -> Settings:
    _load_dotenv_files()
    env_map: dict[str, object] = {}
    for field_name in Settings.model_fields:
        env_val = os.environ.get(field_name.upper())
        if env_val is not None:
            env_map[field_name] = env_val
    return Settings(**env_map)
