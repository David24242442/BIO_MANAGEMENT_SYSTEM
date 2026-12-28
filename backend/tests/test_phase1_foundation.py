import base64
import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

# Configure isolated test SQLite DB before importing app modules
TEST_DB_PATH = Path("/tmp/test_bio_attendance_phase1.db")
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["ENABLE_BACKGROUND_SYNC"] = "false"
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = "admin@attendance.local"
os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "TestAdmin@2026!"

from app.core.crypto import decrypt_bytes, decrypt_secret_str  # noqa: E402
from app.core.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import BiometricTemplate, Device  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


def _auth_headers(client: TestClient, email: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    token = res.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_health_and_bootstrap_admin_auth(client: TestClient):
    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"

    headers = _auth_headers(client, "admin@attendance.local", "TestAdmin@2026!")
    me = client.get("/api/v1/auth/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["role"] == "SUPER_ADMIN"


def test_rbac_enforcement_for_payroll_officer(client: TestClient):
    admin_headers = _auth_headers(client, "admin@attendance.local", "TestAdmin@2026!")
    create_payroll = client.post(
        "/api/v1/auth/users",
        headers=admin_headers,
        json={
            "email": "payroll@attendance.local",
            "full_name": "Ama Boateng",
            "password": "PayrollUser@123!",
            "role": "PAYROLL_OFFICER",
        },
    )
    assert create_payroll.status_code == 201

    payroll_headers = _auth_headers(client, "payroll@attendance.local", "PayrollUser@123!")
    forbidden_branch = client.post(
        "/api/v1/org/branches",
        headers=payroll_headers,
        json={"code": "ACC-HQ", "name": "Accra Head Office"},
    )
    assert forbidden_branch.status_code == 403


def test_end_to_end_org_device_encryption_adms_and_usb_deduplication(client: TestClient):
    headers = _auth_headers(client, "admin@attendance.local", "TestAdmin@2026!")

    # 1. Create Branch & Department
    b_res = client.post(
        "/api/v1/org/branches",
        headers=headers,
        json={"code": "ACC-HQ", "name": "Accra Head Office", "location": "East Legon, Accra"},
    )
    assert b_res.status_code == 201
    branch_id = b_res.json()["id"]

    d_res = client.post(
        "/api/v1/org/departments",
        headers=headers,
        json={"branch_id": branch_id, "code": "ENG", "name": "Engineering & IT"},
    )
    assert d_res.status_code == 201
    dept_id = d_res.json()["id"]

    # 2. Register ZKTeco K40 Terminal with CommKey (verify encrypted at rest)
    dev_res = client.post(
        "/api/v1/devices",
        headers=headers,
        json={
            "branch_id": branch_id,
            "name": "Main Reception ZKTeco K40 Pro",
            "serial_number": "ZKK40GH001",
            "model_name": "ZKTeco K40 Pro",
            "ip_address": "192.168.1.201",
            "port": 4370,
            "comm_key": "849201",
            "sync_mode": "ADMS_PUSH",
        },
    )
    assert dev_res.status_code == 201
    device_id = dev_res.json()["id"]

    with SessionLocal() as db:
        dev_row = db.get(Device, device_id)
        assert dev_row is not None
        assert dev_row.comm_key_encrypted != "849201"
        assert decrypt_secret_str(dev_row.comm_key_encrypted) == "849201"

    # 3. Create Employee & Store AES-256-GCM Encrypted VX10 Fingerprint Template
    emp_res = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "branch_id": branch_id,
            "department_id": dept_id,
            "employee_code": "EMP-0001",
            "biometric_pin": 1001,
            "full_name": "Kwame Mensah",
            "designation": "Systems Engineer",
        },
    )
    assert emp_res.status_code == 201
    emp_id = emp_res.json()["id"]

    sample_vx10_template = b"ZKTECO_VX10_FP_TEMPLATE_BINARY_PAYLOAD_" + os.urandom(128)
    tpl_res = client.post(
        f"/api/v1/employees/{emp_id}/templates",
        headers=headers,
        json={
            "finger_index": 6,
            "template_base64": base64.b64encode(sample_vx10_template).decode("ascii"),
            "source_device_id": device_id,
        },
    )
    assert tpl_res.status_code == 201
    tpl_id = tpl_res.json()["id"]

    with SessionLocal() as db:
        tpl_row = db.get(BiometricTemplate, tpl_id)
        assert tpl_row is not None
        assert tpl_row.template_encrypted != sample_vx10_template
        assert decrypt_bytes(tpl_row.template_encrypted) == sample_vx10_template

    # 4. Simulate ZKTeco ADMS /iclock/cdata Handshake + Real-Time Fingerprint Punches
    hs = client.get("/iclock/cdata", params={"SN": "ZKK40GH001", "options": "all"})
    assert hs.status_code == 200
    assert "GET OPTION FROM: ZKK40GH001" in hs.text

    # Includes:
    # - 08:02:10 valid Check-In for PIN 1001
    # - 08:02:25 anxious double-tap 15s later (must be flagged is_ignored_duplicate=True!)
    # - 17:15:00 valid Check-Out for PIN 1001
    adms_body = (
        "1001\t2026-12-26 08:02:10\t0\t1\t0\t0\n"
        "1001\t2026-12-26 08:02:25\t0\t1\t0\t0\n"
        "1001\t2026-12-26 17:15:00\t1\t1\t0\t0\n"
    )
    push_res = client.post(
        "/iclock/cdata",
        params={"SN": "ZKK40GH001", "table": "ATTLOG"},
        content=adms_body.encode("utf-8"),
    )
    assert push_res.status_code == 200
    assert push_res.text == "OK: 3"

    # 5. Upload USB SSR_AttLog.dat containing overlapping punches + a punch for unmapped PIN 2050
    usb_dat_content = (
        "1001\t2026-12-26 08:02:10\t0\t1\t0\t0\n"  # exact duplicate -> must be skipped!
        "2050\t2026-12-26 08:10:00\t0\t1\t0\t0\n"  # new unmapped PIN 2050
    )
    usb_res = client.post(
        f"/api/v1/devices/{device_id}/import-usb-dat",
        headers=headers,
        files={"file": ("SSR_AttLog.dat", usb_dat_content.encode("utf-8"), "text/plain")},
    )
    assert usb_res.status_code == 200
    summary = usb_res.json()
    assert summary["total_received"] == 2
    assert summary["inserted"] == 1
    assert summary["duplicates_skipped"] == 1

    # Verify PIN 1001 logs (3 records: 1 debounced duplicate, 2 active)
    logs_1001 = client.get("/api/v1/attendance/raw-logs", headers=headers, params={"biometric_pin": 1001}).json()
    assert len(logs_1001) == 3
    assert sum(1 for r in logs_1001 if r["is_ignored_duplicate"]) == 1
    assert all(r["employee_id"] == emp_id for r in logs_1001)

    # 6. Onboard Employee with PIN 2050 AFTER punch was captured -> verify automatic backfill!
    emp2_res = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "branch_id": branch_id,
            "department_id": dept_id,
            "employee_code": "EMP-0002",
            "biometric_pin": 2050,
            "full_name": "Esi Osei",
        },
    )
    assert emp2_res.status_code == 201
    emp2_id = emp2_res.json()["id"]

    logs_2050 = client.get("/api/v1/attendance/raw-logs", headers=headers, params={"biometric_pin": 2050}).json()
    assert len(logs_2050) == 1
    assert logs_2050[0]["employee_id"] == emp2_id
