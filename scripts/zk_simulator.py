#!/usr/bin/env python3
"""Software ZKTeco Standalone Terminal Simulator (Zero external dependencies).

Allows testing real-time ADMS HTTP push punches (/iclock/cdata) and generating
authentic ZKTeco USB flash exports (SSR_AttLog.dat) before physical ZKTeco K40/F18
terminals are plugged into the office LAN.
"""

import argparse
from datetime import datetime
from pathlib import Path
import urllib.parse
import urllib.request


def generate_sample_dat(output_path: Path, pins: list[int], date_str: str) -> None:
    lines: list[str] = []
    for idx, pin in enumerate(pins):
        minute_in = (5 + idx * 7) % 45
        minute_out = (5 + idx * 5) % 45
        lines.append(f"{pin}\t{date_str} 08:{minute_in:02d}:12\t0\t1\t0\t0")
        lines.append(f"{pin}\t{date_str} 17:{minute_out:02d}:40\t1\t1\t0\t0")

    output_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[OK] Wrote {len(lines)} ZKTeco ATTLOG records to {output_path}")


def push_adms_punch(base_url: str, serial_number: str, pin: int, state: int) -> None:
    base = base_url.rstrip("/")
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    payload = f"{pin}\t{now_str}\t{state}\t1\t0\t0\n".encode("utf-8")

    hs_qs = urllib.parse.urlencode({"SN": serial_number, "options": "all"})
    with urllib.request.urlopen(f"{base}/iclock/cdata?{hs_qs}", timeout=10) as hs_resp:
        assert hs_resp.status == 200

    push_qs = urllib.parse.urlencode({"SN": serial_number, "table": "ATTLOG", "Stamp": "9999"})
    req = urllib.request.Request(
        f"{base}/iclock/cdata?{push_qs}",
        data=payload,
        headers={"Content-Type": "text/plain"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        body = resp.read().decode("utf-8")
        print(f"[OK] Pushed fingerprint punch (SN={serial_number}, PIN={pin}, ts={now_str}) -> Server replied: {body}")


def main() -> None:
    parser = argparse.ArgumentParser(description="ZKTeco Standalone Fingerprint Terminal Simulator")
    sub = parser.add_subparsers(dest="cmd", required=True)

    gen = sub.add_parser("generate-dat", help="Generate a ZKTeco USB SSR_AttLog.dat file")
    gen.add_argument("--out", type=Path, default=Path("SSR_AttLog.dat"))
    gen.add_argument("--pins", type=int, nargs="+", default=[1001, 1002, 1003])
    gen.add_argument("--date", type=str, default=datetime.now().strftime("%Y-%m-%d"))

    push = sub.add_parser("push-punch", help="Simulate a real-time ZKTeco ADMS /iclock/cdata punch")
    push.add_argument("--url", type=str, default="http://127.0.0.1:8000")
    push.add_argument("--sn", type=str, default="ZKK40GH001")
    push.add_argument("--pin", type=int, required=True)
    push.add_argument("--state", type=int, default=0, help="0=Check-In, 1=Check-Out")

    args = parser.parse_args()
    if args.cmd == "generate-dat":
        generate_sample_dat(args.out, args.pins, args.date)
    elif args.cmd == "push-punch":
        push_adms_punch(args.url, args.sn, args.pin, args.state)


if __name__ == "__main__":
    main()
