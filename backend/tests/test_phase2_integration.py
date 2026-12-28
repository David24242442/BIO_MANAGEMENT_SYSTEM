import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

TEST_DB_PATH = Path("/tmp/test_bio_attendance_phase2.db")
if TEST_DB_PATH.exists():
    TEST_DB_PATH.unlink()

os.environ["DATABASE_URL"] = f"sqlite:///{TEST_DB_PATH}"
os.environ["ENABLE_BACKGROUND_SYNC"] = "false"
os.environ["BOOTSTRAP_ADMIN_EMAIL"] = "admin@attendance.local"
os.environ["BOOTSTRAP_ADMIN_PASSWORD"] = "TestAdmin@2026!"

from app.main import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c
    if TEST_DB_PATH.exists():
        TEST_DB_PATH.unlink()


def _admin_headers(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@attendance.local", "password": "TestAdmin@2026!"},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def test_phase2_shifts_leaves_regularizations_and_live_recompute(client: TestClient):
    headers = _admin_headers(client)

    # Verify bootstrap seeded default shift & core leave types
    shifts = client.get("/api/v1/shifts", headers=headers).json()
    assert len(shifts) >= 1
    leave_types = client.get("/api/v1/leaves/types", headers=headers).json()
    annual_lt = next(lt for lt in leave_types if lt["code"] == "ANNUAL")

    # Setup branch, department, device, and employee
    branch = client.post("/api/v1/org/branches", headers=headers, json={"code": "KUM-01", "name": "Kumasi Branch"}).json()
    dept = client.post(
        "/api/v1/org/departments",
        headers=headers,
        json={"branch_id": branch["id"], "code": "OPS", "name": "Operations"},
    ).json()
    emp = client.post(
        "/api/v1/employees",
        headers=headers,
        json={
            "branch_id": branch["id"],
            "department_id": dept["id"],
            "employee_code": "EMP-KUM-01",
            "biometric_pin": 3001,
            "full_name": "Kofi Mensah",
        },
    ).json()

    # Push a single morning punch via ZKTeco ADMS /iclock/cdata -> auto-computes MISSED_OUT
    client.post(
        "/iclock/cdata",
        params={"SN": "ZKK40KUM01", "table": "ATTLOG"},
        content=b"3001\t2026-12-28 08:22:00\t0\t1\t0\t0\n",
    )

    daily = client.get(
        "/api/v1/attendance/daily",
        headers=headers,
        params={"date_from": "2026-12-28", "date_to": "2026-12-28", "employee_id": emp["id"]},
    ).json()
    assert len(daily) == 1
    assert daily[0]["status"] == "MISSED_OUT"
    assert daily[0]["late_mins"] == 22

    # HR regularizes missed checkout (18:00 -> 60m raw OT) with auto_approve=True
    reg_res = client.post(
        "/api/v1/attendance/regularizations",
        headers=headers,
        json={
            "employee_id": emp["id"],
            "attendance_date": "2026-12-28",
            "regularization_type": "MISSED_PUNCH",
            "override_out_at": "2026-12-28T18:00:00Z",
            "reason": "Forgot to punch out after stock count",
            "auto_approve": True,
        },
    )
    assert reg_res.status_code == 201

    updated = client.get(
        "/api/v1/attendance/daily",
        headers=headers,
        params={"date_from": "2026-12-28", "date_to": "2026-12-28", "employee_id": emp["id"]},
    ).json()[0]
    assert updated["status"] == "LATE"
    assert updated["overtime_raw_mins"] == 60
    assert updated["overtime_approved_mins"] == 0

    # Approve 60m OT for payroll
    ot_res = client.post(
        f"/api/v1/attendance/daily/{updated['id']}/approve-overtime",
        headers=headers,
        json={"approved_overtime_mins": 60, "remarks": "Approved end-of-year stock count OT"},
    )
    assert ot_res.status_code == 200
    assert ot_res.json()["overtime_approved_mins"] == 60

    # Submit and approve Annual Leave for 2026-12-29 -> status becomes ON_LEAVE
    lv = client.post(
        "/api/v1/leaves/requests",
        headers=headers,
        json={
            "employee_id": emp["id"],
            "leave_type_id": annual_lt["id"],
            "start_date": "2026-12-29",
            "end_date": "2026-12-29",
            "reason": "Family event",
        },
    ).json()
    client.post(
        f"/api/v1/leaves/requests/{lv['id']}/decide",
        headers=headers,
        json={"decision": "APPROVED", "comment": "Approved by HR"},
    )

    lv_sheet = client.get(
        "/api/v1/attendance/daily",
        headers=headers,
        params={"date_from": "2026-12-29", "date_to": "2026-12-29", "employee_id": emp["id"]},
    ).json()[0]
    assert lv_sheet["status"] == "ON_LEAVE"
