#!/usr/bin/env python3
"""Cross-Platform Automated Database Backup & Retention Rotation Script.

Supports:
  - XAMPP MariaDB / MySQL (`mysql+pymysql://...`) via `mysqldump` (auto-detects C:/xampp/mysql/bin/mysqldump.exe)
  - PostgreSQL (`postgresql://...`) via `pg_dump`
  - SQLite (`sqlite:///...`) via online `sqlite3.Connection.backup()`

Compresses backups as `.gz` and automatically prunes archives older than `--keep-days` (default: 14).
Schedule daily via Windows Task Scheduler (XAMPP) or Linux cron.
"""

from __future__ import annotations

import argparse
import gzip
import os
import shutil
import sqlite3
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse


def _find_binary(name: str, extra_candidates: list[Path]) -> str:
    found = shutil.which(name)
    if found:
        return found
    for cand in extra_candidates:
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Required backup tool '{name}' not found on PATH or standard install directories")


def backup_sqlite(db_path: Path, out_dir: Path, stamp: str) -> Path:
    if not db_path.is_file():
        raise FileNotFoundError(f"SQLite database not found at {db_path}")
    raw_copy = out_dir / f"bio_attendance_{stamp}.sqlite"
    with sqlite3.connect(str(db_path)) as src, sqlite3.connect(str(raw_copy)) as dst:
        src.backup(dst)
    gz_path = out_dir / f"bio_attendance_{stamp}.sqlite.gz"
    with raw_copy.open("rb") as f_in, gzip.open(gz_path, "wb") as f_out:
        shutil.copyfileobj(f_in, f_out)
    raw_copy.unlink(missing_ok=True)
    return gz_path


def backup_mysql_xampp(db_url: str, out_dir: Path, stamp: str) -> Path:
    parsed = urlparse(db_url.replace("mysql+pymysql://", "mysql://", 1))
    mysqldump = _find_binary(
        "mysqldump",
        [Path("C:/xampp/mysql/bin/mysqldump.exe"), Path("/opt/lampp/bin/mysqldump")],
    )
    host = parsed.hostname or "127.0.0.1"
    port = str(parsed.port or 3306)
    user = parsed.username or "root"
    db_name = parsed.path.lstrip("/")
    env = os.environ.copy()
    if parsed.password:
        env["MYSQL_PWD"] = parsed.password

    cmd = [mysqldump, "-h", host, "-P", port, "-u", user, "--single-transaction", "--routines", db_name]
    gz_path = out_dir / f"bio_attendance_{stamp}.sql.gz"
    proc = subprocess.run(cmd, env=env, capture_output=True, check=True)
    with gzip.open(gz_path, "wb") as f_out:
        f_out.write(proc.stdout)
    return gz_path


def backup_postgres(db_url: str, out_dir: Path, stamp: str) -> Path:
    parsed = urlparse(db_url.replace("postgresql+psycopg://", "postgresql://", 1))
    pg_dump = _find_binary("pg_dump", [])
    env = os.environ.copy()
    if parsed.password:
        env["PGPASSWORD"] = parsed.password
    cmd = [
        pg_dump,
        "-h",
        parsed.hostname or "127.0.0.1",
        "-p",
        str(parsed.port or 5432),
        "-U",
        parsed.username or "postgres",
        parsed.path.lstrip("/"),
    ]
    gz_path = out_dir / f"bio_attendance_{stamp}.pg.sql.gz"
    proc = subprocess.run(cmd, env=env, capture_output=True, check=True)
    with gzip.open(gz_path, "wb") as f_out:
        f_out.write(proc.stdout)
    return gz_path


def prune_old_backups(out_dir: Path, keep_days: int) -> int:
    cutoff = time.time() - (keep_days * 86400)
    removed = 0
    for item in out_dir.glob("bio_attendance_*.gz"):
        if item.is_file() and item.stat().st_mtime < cutoff:
            item.unlink()
            removed += 1
    return removed


def run_backup(db_url: str, out_dir: Path, keep_days: int) -> tuple[Path, int]:
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

    if db_url.startswith("sqlite:///"):
        archive = backup_sqlite(Path(db_url.removeprefix("sqlite:///")), out_dir, stamp)
    elif db_url.startswith("mysql"):
        archive = backup_mysql_xampp(db_url, out_dir, stamp)
    elif db_url.startswith("postgres"):
        archive = backup_postgres(db_url, out_dir, stamp)
    else:
        raise ValueError(f"Unsupported DATABASE_URL scheme: {db_url}")

    pruned = prune_old_backups(out_dir, keep_days)
    return (archive, pruned)


def main() -> None:
    parser = argparse.ArgumentParser(description="Automated Database Backup & Rotation for BioTrack LAN")
    parser.add_argument(
        "--db-url",
        default=os.environ.get("DATABASE_URL", "sqlite:///./backend/bio_attendance.db"),
        help="SQLAlchemy DATABASE_URL (defaults to DATABASE_URL env var)",
    )
    parser.add_argument("--out-dir", type=Path, default=Path("backups"), help="Backup destination directory")
    parser.add_argument("--keep-days", type=int, default=14, help="Retention period in days")
    args = parser.parse_args()

    archive, pruned = run_backup(args.db_url, args.out_dir, args.keep_days)
    print(f"[OK] Created backup: {archive} ({archive.stat().st_size} bytes). Pruned {pruned} expired archive(s).")


if __name__ == "__main__":
    main()
