import os
import sqlite3
import tempfile
import unittest
import zipfile
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import sys

from app.services.notifications import compute_backoff_seconds, evaluate_outbox_failure
from app.services.report_exporter import (
    DailyRecordSlice,
    EmployeeMeta,
    aggregate_payroll_summary,
    build_muster_roll,
    export_rows_to_csv,
    export_rows_to_pdf,
    export_rows_to_xlsx,
)


class Phase4ReportsAndNotificationsTests(unittest.TestCase):
    def test_payroll_summary_and_muster_roll_aggregation(self) -> None:
        emps = [
            EmployeeMeta("e1", "EMP-001", 1001, "Kwame Mensah", "Accra HQ", "Engineering"),
            EmployeeMeta("e2", "EMP-002", 1002, "Ama Boateng", "Accra HQ", "Finance"),
        ]
        recs = [
            DailyRecordSlice("e1", date(2026, 12, 1), "PRESENT", 480, 0, 60, 150),
            DailyRecordSlice("e1", date(2026, 12, 2), "LATE", 460, 20, 0, 150),
            DailyRecordSlice("e1", date(2026, 12, 3), "ON_LEAVE", 0, 0, 0, 150),
            DailyRecordSlice("e1", date(2026, 12, 4), "HOLIDAY_WORKED", 300, 0, 300, 200),
            DailyRecordSlice("e2", date(2026, 12, 1), "HALF_DAY", 240, 0, 0, 150),
            DailyRecordSlice("e2", date(2026, 12, 2), "ABSENT", 0, 0, 0, 150),
        ]

        payroll = aggregate_payroll_summary(emps, recs)
        kwame = payroll[0]
        self.assertEqual(kwame["days_worked"], 3.0)  # PRESENT + LATE + HOLIDAY_WORKED
        self.assertEqual(kwame["paid_leave_days"], 1.0)
        self.assertEqual(kwame["holiday_days"], 1)
        self.assertEqual(kwame["payable_days"], 5.0)
        self.assertEqual(kwame["total_late_mins"], 20)
        self.assertEqual(kwame["approved_regular_ot_hours"], 1.0)
        self.assertEqual(kwame["approved_holiday_ot_hours"], 5.0)

        ama = payroll[1]
        self.assertEqual(ama["days_worked"], 0.5)
        self.assertEqual(ama["unpaid_or_absent_days"], 1.5)
        self.assertEqual(ama["payable_days"], 0.5)

        muster = build_muster_roll(2026, 12, emps, recs)
        self.assertEqual(muster["days_in_month"], 31)
        self.assertEqual(muster["rows"][0]["days"]["1"], "P")
        self.assertEqual(muster["rows"][0]["days"]["2"], "L")
        self.assertEqual(muster["rows"][0]["days"]["3"], "LV")
        self.assertEqual(muster["rows"][0]["days"]["4"], "HW")
        self.assertEqual(muster["rows"][1]["days"]["1"], "HD")
        self.assertEqual(muster["rows"][1]["days"]["2"], "A")

    def test_csv_xlsx_and_pdf_binary_exporters(self) -> None:
        headers = ["Emp Code", "Employee", "Payable Days", "OT 1.5x"]
        rows = [["EMP-001", "Kwame Mensah", 21.5, 4.0], ["EMP-002", "Ama Boateng", 20.0, 0.0]]

        csv_bytes = export_rows_to_csv(headers, rows)
        self.assertTrue(csv_bytes.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"Kwame Mensah", csv_bytes)

        xlsx_bytes = export_rows_to_xlsx("Payroll Summary", headers, rows)
        self.assertTrue(xlsx_bytes.startswith(b"PK"))  # Valid ZIP/OOXML container
        with tempfile.TemporaryFile() as tmp:
            tmp.write(xlsx_bytes)
            tmp.seek(0)
            with zipfile.ZipFile(tmp, "r") as zf:
                names = set(zf.namelist())
                self.assertIn("xl/workbook.xml", names)
                self.assertIn("xl/worksheets/sheet1.xml", names)

        pdf_bytes = export_rows_to_pdf("Payroll Summary", "Dec 2026", headers, rows)
        self.assertTrue(pdf_bytes.startswith(b"%PDF-"))
        self.assertIn(b"%%EOF", pdf_bytes)

    def test_offline_notification_outbox_backoff_and_ttl_expiry(self) -> None:
        self.assertEqual(compute_backoff_seconds(1), 120)
        self.assertEqual(compute_backoff_seconds(3), 480)
        self.assertEqual(compute_backoff_seconds(10), 3600)

        now = datetime(2026, 12, 28, 9, 0, tzinfo=timezone.utc)
        # Requeues with backoff when within TTL and attempts < max_attempts
        st, next_at = evaluate_outbox_failure(
            attempts=1,
            max_attempts=5,
            now_utc=now,
            expires_at=now + timedelta(hours=3),
        )
        self.assertEqual(st, "QUEUED")
        self.assertEqual(next_at, now + timedelta(minutes=2))

        # Expires cleanly if next retry would fall past expires_at (no midnight SMS flood)
        st_exp, _ = evaluate_outbox_failure(
            attempts=2,
            max_attempts=5,
            now_utc=now,
            expires_at=now + timedelta(minutes=1),
        )
        self.assertEqual(st_exp, "EXPIRED")

        # Fails permanently once max_attempts exhausted
        st_fail, _ = evaluate_outbox_failure(
            attempts=5,
            max_attempts=5,
            now_utc=now,
            expires_at=now + timedelta(hours=6),
        )
        self.assertEqual(st_fail, "FAILED")

    def test_database_backup_script_and_retention_pruning(self) -> None:
        repo_root = Path(__file__).resolve().parents[2]
        sys.path.insert(0, str(repo_root / "scripts"))
        import backup_db

        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            db_file = tmp / "sample.db"
            with sqlite3.connect(str(db_file)) as conn:
                conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY, name TEXT)")
                conn.execute("INSERT INTO t (name) VALUES ('ZKTeco K40')")
                conn.commit()

            out_dir = tmp / "backups"
            out_dir.mkdir()
            old_archive = out_dir / "bio_attendance_20200101_000000.sqlite.gz"
            old_archive.write_bytes(b"stale")
            old_ts = datetime(2020, 1, 1, tzinfo=timezone.utc).timestamp()
            os.utime(old_archive, (old_ts, old_ts))

            archive, pruned = backup_db.run_backup(f"sqlite:///{db_file}", out_dir, keep_days=14)
            self.assertTrue(archive.is_file())
            self.assertGreater(archive.stat().st_size, 20)
            self.assertEqual(pruned, 1)
            self.assertFalse(old_archive.exists())


if __name__ == "__main__":
    unittest.main()
