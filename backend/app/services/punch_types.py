from dataclasses import dataclass
from datetime import datetime


@dataclass
class ParsedPunch:
    biometric_pin: int
    punched_at: datetime
    verify_mode: int = 1
    punch_state: int = 0
    work_code: int = 0


@dataclass
class IngestionResult:
    source: str
    total_received: int
    inserted: int
    duplicates_skipped: int
    debounced_flagged: int
    live_events: list[dict]
