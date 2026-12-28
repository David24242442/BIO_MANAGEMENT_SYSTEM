from datetime import datetime

from app.services.punch_types import ParsedPunch


def parse_zk_attlog_text(raw_text: str) -> list[ParsedPunch]:
    """Parses ZKTeco USB attlog.dat / SSR_AttLog.dat AND ADMS ATTLOG text payloads.

    Standard ZKTeco ATTLOG row format (tab-separated, occasionally space-padded):
        <PIN>\t<YYYY-MM-DD HH:MM:SS>\t< punch_state / status >\t< verify_mode >\t< work_code >\t< reserved >
    Note: Some older USB SSR_AttLog.dat firmwares swap column 3 & 4, while standard ZKTeco
    attlog.dat / ADMS uses:
        col[0] = User PIN (numeric)
        col[1] = Timestamp (YYYY-MM-DD HH:MM:SS)
        col[2] = Punch State (0=Check-In, 1=Check-Out, 2=Break-Out, 3=Break-In, 4=OT-In, 5=OT-Out)
        col[3] = Verify Mode (1=Fingerprint, 0=Password, 2=Card, 15=Face)
        col[4] = Work Code (optional, default 0)
    """
    cleaned = raw_text.lstrip("\ufeff")
    punches: list[ParsedPunch] = []

    for line_no, raw_line in enumerate(cleaned.splitlines(), start=1):
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue

        if "\t" in line:
            parts = [p.strip() for p in line.split("\t") if p.strip() != ""]
        else:
            # Handle space-delimited export where date and time occupy tokens 1 and 2
            tokens = line.split()
            if len(tokens) < 3:
                raise ValueError(f"Malformed ZKTeco attlog row at line {line_no}: '{raw_line}'")
            parts = [tokens[0], f"{tokens[1]} {tokens[2]}", *tokens[3:]]

        if len(parts) < 2:
            raise ValueError(f"Insufficient columns in ZKTeco attlog row at line {line_no}: '{raw_line}'")

        try:
            pin = int(parts[0])
        except ValueError as exc:
            raise ValueError(f"Non-numeric ZKTeco PIN '{parts[0]}' at line {line_no}") from exc

        try:
            ts = datetime.strptime(parts[1], "%Y-%m-%d %H:%M:%S")
        except ValueError as exc:
            raise ValueError(f"Invalid timestamp '{parts[1]}' at line {line_no}") from exc

        punch_state = int(parts[2]) if len(parts) >= 3 and parts[2].lstrip("-").isdigit() else 0
        verify_mode = int(parts[3]) if len(parts) >= 4 and parts[3].lstrip("-").isdigit() else 1
        work_code = int(parts[4]) if len(parts) >= 5 and parts[4].lstrip("-").isdigit() else 0

        punches.append(
            ParsedPunch(
                biometric_pin=pin,
                punched_at=ts,
                verify_mode=verify_mode,
                punch_state=punch_state,
                work_code=work_code,
            )
        )

    return punches
