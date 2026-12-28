# Biometric Attendance Management System — Architecture & Implementation Plan

## 1. Executive Summary & System Goals

This document defines the complete software, hardware, and network architecture for an **On-Premise (LAN-first) Employee Biometric Attendance Management System** tailored for **standalone fingerprint-only ZKTeco terminals**.

The architecture is engineered around five non-negotiable operational realities of workplace attendance systems:
1. **Zero Data Loss During Outages**: Standalone ZKTeco terminals buffer up to `100,000+` punches locally during PC reboots, LAN disconnects, or power cuts; the server reconciles missed logs automatically without duplicates.
2. **100% Local LAN Autonomy**: All core operations—biometric capture, real-time monitoring, shift/overtime calculation, leave approvals, and Excel/PDF payroll exports—work completely offline on the local network with zero external CDN or cloud dependency.
3. **Immutable Auditability**: Raw device punches are stored as append-only records; HR regularizations (missed check-outs, permissions, field duty) layer on top with full user/timestamp audit trails so payroll disputes are always traceable.
4. **Accurate Shift & Punch Inference**: Handles duplicate anxious finger taps (debouncing), single-button terminals where employees forget to press `Check-In` vs. `Check-Out`, grace periods, night shifts crossing midnight, and holiday/weekend overtime multipliers.
5. **Queued Outbound Alerts**: SMS, Email, and WhatsApp notifications use a local transactional outbox that dispatches whenever the office server has internet connectivity, never blocking local attendance operations.

---

## 2. Hardware Recommendation & ZKTeco Device Integration Strategy

### 2.1 Recommended Small ZKTeco Fingerprint-Only Terminals

For pure fingerprint attendance capture on an office LAN, the following ZKTeco standalone models offer full compatibility with the ZKTeco TCP/IP (`port 4370`) and USB `.dat` ecosystems:

| Model | Fingerprint Capacity | Log Buffer | Connectivity | Built-in Battery | Best Fit |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **ZKTeco K40 / K40 Pro** *(Top Pick)* | 1,000 – 3,000 | 100,000 – 200,000 | TCP/IP LAN + USB Host | **Yes (2,000 mAh backup)** | Best overall value; keeps capturing punches during power cuts without an external mini-UPS. |
| **ZKTeco LX50 / K14** | 500 – 3,000 | 50,000 – 100,000 | TCP/IP LAN (K14) / USB | No | Ultra-compact desk/wall unit for small departments (pair with a 12V DC mini-UPS). |
| **ZKTeco WL20** | 1,000 – 1,500 | 50,000 | Wi-Fi + USB | Optional | Offices where running Ethernet cable to the entrance is impractical. |
| **ZKTeco F18 / F22** | 3,000 | 100,000 | TCP/IP LAN + Wi-Fi (F22) + USB | External 12V UPS | Heavy-duty optical sensor + optional door-relay access control if needed later. |

> [!TIP]
> **Hardware Sizing Rule**: Always enroll **2 fingers per employee** (e.g., Right Index + Left Index) to avoid false rejections from dry, wet, or lightly scratched fingertips. A 1,000-template device comfortably serves **400–450 staff**.

### 2.2 Triple-Path Data Ingestion Architecture

Relying on a single sync method is the #1 cause of missing punches in custom biometric software. Our system implements three complementary ingestion channels feeding into a single idempotent ingestion pipeline:

```mermaid
flowchart TB
    subgraph Terminals["Entrance / Branch Layer (ZKTeco Hardware)"]
        ZK1["ZKTeco Terminal 1 (Main Gate - LAN IP)"]
        ZK2["ZKTeco Terminal 2 (Warehouse / Floor 2 - LAN IP)"]
        ZK3["Remote Branch Terminal (ADMS HTTP Push or USB)"]
    end

    subgraph Server["On-Premise Office Server (XAMPP on Windows/Linux OR Docker Compose)"]
        subgraph Ingestion["Device Ingestion Layer"]
            SyncWorker["ZK TCP Sync Daemon (pyzk Port 4370 Live + Poll)"]
            ADMS["ADMS / ICLOCK Receiver (HTTP Push Endpoint)"]
            USBImport["USB attlog.dat Parser (Manual Fallback Upload)"]
        end

        API["Core Backend API (FastAPI + RBAC + Audit)"]
        Engine["Attendance & Shift Rule Engine (Async Scheduler / Worker)"]
        DB[("MariaDB / MySQL (XAMPP) or PostgreSQL 16")]
        Outbox["Notification Worker (SMS / Email / WhatsApp)"]
        WebUI["XAMPP Apache httpd VHost or Nginx + Vue 3 SPA"]
    end

    subgraph Clients["Office LAN Clients"]
        HR["HR & Admin PCs (Browser via LAN)"]
        Mgr["Dept / Branch Managers (Browser via LAN)"]
        TV["Reception Live Monitor (WebSocket Feed)"]
    end

    ZK1 <-->|"TCP/UDP 4370 (CommKey Auth)"| SyncWorker
    ZK2 <-->|"TCP/UDP 4370 (CommKey Auth)"| SyncWorker
    ZK3 -->|"HTTP POST /iclock/cdata"| WebUI
    WebUI --> ADMS
    ZK3 -.->|"USB Flash SSR_AttLog.dat"| USBImport

    SyncWorker --> DB
    ADMS --> DB
    USBImport --> DB

    Engine <--> DB
    Engine --> Outbox
    API <--> DB
    WebUI <--> API

    HR --> WebUI
    Mgr --> WebUI
    TV <-->|"Live Punch WebSocket"| WebUI
```

1. **Channel A — Persistent TCP/IP `4370` Sync Daemon (Primary LAN Mode)**:
   - Uses Python `pyzk` to maintain a persistent `live_capture()` socket to each LAN terminal for **sub-second real-time punches**.
   - Runs a **scheduled 5-minute reconciliation poll** (`get_attendance()`) to pull any buffered logs recorded while the server or switch was restarting.
   - Runs a **nightly clock sync** (`set_time()`) against the server clock so terminal timestamps never drift by 5–10 minutes over months.
   - Note: Device log memory is **never auto-wiped** immediately on read; logs are only cleared on a controlled retention schedule (e.g., when buffer utilization exceeds 80% and full DB backup is verified).

2. **Channel B — ZKTeco ADMS / ICLOCK Push Receiver (Multi-Branch / Routed Subnet Mode)**:
   - Exposes `/iclock/cdata` and `/iclock/getrequest` endpoints (reverse-proxied cleanly through XAMPP Apache `httpd` or Nginx on port `80`) compatible with ZKTeco's built-in *Cloud Server / ADMS* menu setting.
   - Allows terminals on separate VLANs or remote branch routers to push punches outbound via HTTP to the central server IP without exposing inbound port `4370`.

3. **Channel C — USB Flash Drive `.dat` Importer (Air-Gapped / Cable-Cut Fallback)**:
   - If an Ethernet cable breaks or a remote branch has zero network connectivity, an admin exports `attlog.dat` (`SSR_AttLog.dat`) onto a USB drive from the terminal keypad and drops it into the web UI.
   - The parser normalizes tab-separated ZKTeco records (`PIN`, `Timestamp`, `VerifyMode`, `InOutMode`, `WorkCode`) through the exact same deduplication pipeline.

---

## 3. Recommended Technology Stack ("The Best System" for On-Premise LAN)

| Layer | Choice | Architectural Rationale |
| :--- | :--- | :--- |
| **Frontend Web App** | **Vue 3 + TypeScript + Vite + Pinia + PrimeVue + Tailwind CSS** | Compiles to pure offline static files (`dist/`) served directly by **XAMPP Apache `httpd`** or Nginx. **Vue 3 + PrimeVue** offers ultra-fast enterprise `DataTable` grids, shift calendars, smaller bundle sizes on older office PCs, and rapid maintainability. |
| **Backend & Device Engine** | **Python 3.12 + FastAPI + SQLAlchemy 2.0 + Alembic** | Python's `pyzk` is the gold-standard library for ZKTeco binary protocol (`4370`), supporting `live_capture`, `CommKey` auth, user sync, and VX10 fingerprint template extraction/distribution. SQLAlchemy 2.0 runs seamlessly against **XAMPP's MariaDB/MySQL** or **PostgreSQL**. |
| **Database** | **MariaDB / MySQL (via XAMPP)** *or* **PostgreSQL 16 (via Docker)** | Dialect-agnostic ORM design lets you use **XAMPP's built-in MariaDB (`3306`)** with zero extra DB setup on Windows office PCs, or PostgreSQL 16 on dedicated Linux Docker servers. |
| **Background Scheduler & Live Bus** | **In-Process `APScheduler` + `asyncio` Bus** *(XAMPP Single-Server)* or **Redis + Worker** *(Multi-Server)* | In XAMPP mode, running the `pyzk` device daemon, cron scheduler, and WebSocket broadcaster inside the Python Windows Service eliminates the need to install Redis on Windows while keeping memory usage under `350 MB`. |
| **Reporting Engine** | **openpyxl (Excel) + ReportLab (PDF) + CSV** | Pure-Python multi-sheet Excel payroll workbooks and printable PDF attendance registers that work identically on Windows (XAMPP) and Linux (Docker) with no OS-specific binary headaches. |
| **Web Server & Packaging** | **Dual Support: XAMPP (`Apache httpd` + `vhost` + NSSM Service) AND Docker Compose** | Deploy directly onto an office Windows PC using XAMPP VirtualHosts, or deploy on a Linux server with `docker compose up -d`. |

### 3.1 XAMPP (`httpd` + `vhost`) vs. Docker Compose — Which Should You Use?

Both deployment models are **first-class citizens** in this architecture:

| Criteria | Option A: XAMPP (`Apache httpd` + `vhost` + MariaDB) | Option B: Docker Compose (`Nginx` + `Postgres/MariaDB`) |
| :--- | :--- | :--- |
| **Best Host OS** | **Windows 10 / 11 / Windows Server** office PC | **Ubuntu / Debian Linux Server** mini-PC or VM |
| **RAM Footprint** | **Very Low (`~300–450 MB` total)** — great for 8 GB RAM office PCs | Higher on Windows (`2.5–4 GB` due to WSL2/Hyper-V VM); low on native Linux (`~500 MB`) |
| **Power-Cut Recovery** | **Excellent on Windows** — Apache, MySQL, and the Python NSSM service start automatically at Windows boot *before* any user logs in | Excellent on Linux (`restart: unless-stopped`); on Windows, Docker Desktop often waits for a desktop user login |
| **Local IT Familiarity** | Manageable via XAMPP Control Panel, `phpMyAdmin`, and `httpd-vhosts.conf` | Single-command upgrades (`docker compose up -d --build`) & isolated containers |

> [!TIP]
> **Recommendation**: If your local office server runs **Windows**, **XAMPP (`httpd` + `vhost` + MariaDB) + a lightweight Windows Service for the Python backend** is actually *more reliable and lighter* than Docker Desktop on Windows. If your office server runs **Ubuntu Linux**, **Docker Compose** is cleaner. We will include ready-to-run configs for **both** in the repository.

#### How XAMPP `httpd-vhosts.conf` Serves the Entire System

By enabling `mod_rewrite`, `mod_proxy`, `mod_proxy_http`, and `mod_proxy_wstunnel` in `C:\xampp\apache\conf\httpd.conf`, XAMPP's Apache `httpd` acts as the single LAN entry point on Port `80` (or `443`):
- Serves the compiled **Vue 3** static bundle from `C:/xampp/htdocs/bio-attendance/dist`
- Proxies REST API calls (`/api/*`) to FastAPI (`127.0.0.1:8000`)
- Proxies Live Reception WebSockets (`/ws/*`) via `mod_proxy_wstunnel`
- Proxies ZKTeco ADMS HTTP Push terminals (`/iclock/*`) directly to the backend

```apache
# C:/xampp/apache/conf/extra/httpd-vhosts.conf
<VirtualHost *:80>
    ServerName attendance.local
    ServerAlias 192.168.1.*
    DocumentRoot "C:/xampp/htdocs/bio-attendance/dist"

    ProxyPreserveHost On
    ProxyRequests Off

    # 1. Live Attendance WebSocket Feed
    ProxyPass        "/ws/"     "ws://127.0.0.1:8000/ws/"
    ProxyPassReverse "/ws/"     "ws://127.0.0.1:8000/ws/"

    # 2. FastAPI REST Endpoints & File Exports
    ProxyPass        "/api/"    "http://127.0.0.1:8000/api/"
    ProxyPassReverse "/api/"    "http://127.0.0.1:8000/api/"

    # 3. ZKTeco ADMS / ICLOCK Push Protocol Endpoints
    ProxyPass        "/iclock/" "http://127.0.0.1:8000/iclock/"
    ProxyPassReverse "/iclock/" "http://127.0.0.1:8000/iclock/"

    # 4. Vue 3 SPA Static Files & Client-Side Routing Fallback
    <Directory "C:/xampp/htdocs/bio-attendance/dist">
        Options -Indexes +FollowSymLinks
        AllowOverride All
        Require all granted
        FallbackResource /index.html
    </Directory>

    ErrorLog "logs/bio-attendance-error.log"
    CustomLog "logs/bio-attendance-access.log" combined
</VirtualHost>
```

---

## 4. Biometric Enrollment & Template Synchronization Workflow

A major advantage of managing ZKTeco templates centrally in the database is **Single Enrollment, Multi-Terminal Sync**: an employee enrolls their finger once on an HR desk terminal (or nearest gate terminal), and the system automatically backs up and distributes their fingerprint template to any other authorized ZKTeco terminal.

```mermaid
sequenceDiagram
    autonumber
    actor HR as HR Officer (Web UI)
    participant API as FastAPI Backend
    participant Sync as ZK Sync Service
    participant ZK1 as Primary ZKTeco Terminal
    participant DB as PostgreSQL (AES-256)
    participant ZK2 as Secondary ZKTeco Terminal

    HR->>API: Create Employee (Assign EmpCode & Numeric Device PIN e.g. 1042)
    API->>DB: Save Employee Profile
    API->>Sync: Queue Command: Push User Stub (PIN=1042, Name, Privilege=User)
    Sync->>ZK1: set_user(uid, user_id="1042", name="Kwame Mensah")
    Note over HR,ZK1: Employee places finger 3x on ZK1 (Menu -> User Mgt -> Enroll FP)
    HR->>API: Click "Pull Enrolled Fingerprints" (or Auto-Sync detects new template)
    API->>Sync: Fetch Templates for PIN 1042
    Sync->>ZK1: get_templates() for PIN 1042
    ZK1-->>Sync: Fingerprint Template Bytes (Finger Index 6 & 7, VX10)
    Sync->>DB: Encrypt (AES-256-GCM) & Store Biometric Templates
    opt Multi-Door / Multi-Branch Assignment
        API->>Sync: Distribute Employee 1042 to ZK2
        Sync->>ZK2: save_user_template(user=1042, templates=[FP6, FP7])
    end
```

> [!IMPORTANT]
> **Numeric Device PIN Mapping**: Small ZKTeco fingerprint terminals use numeric strings (`1` to `99999999`, typically up to 9 digits depending on firmware) as the on-device `User ID (PIN)`. Our schema decouples the human HR `employee_code` (e.g., `EMP-GH-0042`) from the numeric `biometric_pin` (`42` or `10042`), ensuring 100% compatibility across older and newer ZKTeco firmware.

---

## 5. Attendance Calculation Engine & Business Rules

Most naive attendance systems break on real-world human behavior. Our **Rule Engine** processes raw punches through a deterministic 6-stage pipeline:

```mermaid
flowchart LR
    Raw["1. Raw Punch Ingestion (Idempotent Dedupe)"] --> Debounce["2. Anti-Passback Debounce (e.g. ignore repeat taps < 3m)"]
    Debounce --> Window["3. Shift Window Assignment (Day & Cross-Midnight Night Shifts)"]
    Window --> Pair["4. IN / OUT Pairing (Auto-Inference + Keypad State)"]
    Pair --> Policy["5. Policy Evaluation (Grace, Late, Early-Out, Half-Day, OT)"]
    Policy --> Overlay["6. Leave / Holiday / Excuse Overlay -> Daily Record"]
```

### 5.1 Edge Cases Handled by Default

1. **Duplicate / Anxious Punches (Debounce Window)**:
   - Employees frequently place their finger twice within seconds ("just to be sure it registered").
   - Any subsequent punch by the same employee within a configurable `debounce_seconds` window (default: `180 seconds`) is stored in `raw_attendance_logs` marked as `is_ignored_duplicate = true` so it never triggers an accidental 10-second `Check-In -> Check-Out` workday.

2. **Direction-Agnostic Pairing (Fingerprint-Only Convenience)**:
   - On small ZKTeco devices, employees rarely press the `Check-In` / `Check-Out` function keys accurately before scanning.
   - Each shift defines a **Capture Envelope** (e.g., for an `08:00 – 17:00` shift, envelope is `05:00 – 23:59`; for a `22:00 – 06:00` night shift, envelope is `19:00 Day D` to `10:00 Day D+1`).
   - Within the envelope:
     - **First valid punch** = `check_in_at`
     - **Last valid punch** (if separated from `check_in_at` by at least `min_punch_gap_mins`, default `30 mins`) = `check_out_at`
     - Intermediate punches (if `4+` punches exist and break tracking is enabled) = `break_out_at` / `break_in_at`.
   - If only a single punch exists after the shift envelope closes, the day is flagged as `MISSED_OUT` (surfacing in HR's Morning Exception Queue for 1-click regularization) rather than silently granting 0 hours or 8 hours.

3. **Grace Periods, Late-Coming & Early-Departure Policies**:
   - **Grace In** (e.g., `15 mins` on `08:00` shift): Check-in up to `08:15:59` = `PRESENT` (`late_minutes = 0`).
   - **Late Deduction Mode** (configurable per company policy):
     - *From Shift Start*: Check-in at `08:20` -> `20 mins late`.
     - *After Grace*: Check-in at `08:20` -> `5 mins late`.
   - **Half-Day / Absent Thresholds**: E.g., arriving after `11:00` or working fewer than `4.0 hours` automatically classifies as `HALF_DAY` unless covered by an approved **Permission / Short Leave**.

4. **Overtime (OT) Rules**:
   - Supports **Pre-Shift OT**, **Post-Shift OT** (only counted once overtime exceeds a minimum threshold, e.g., `>= 30 mins` past `17:00`, to ignore normal queue time at the exit gate), **Weekend OT (`1.5x`)**, and **Public Holiday OT (`2.0x`)**.
   - Supports two governance modes: `AUTO_APPROVE` or `REQUIRES_MANAGER_APPROVAL` (calculates `raw_overtime_mins` vs. `approved_overtime_mins` for payroll).

5. **Leave, Holiday & Permission / Excuse Integration**:
   - **Public Holidays** (branch-specific or organization-wide) automatically mark scheduled staff as `HOLIDAY` (or trigger `Holiday OT` if they punch in).
   - **Approved Leaves** (Annual, Sick, Maternity, Casual, Unpaid) mark the daily record `ON_LEAVE` (paid vs. unpaid flagged for payroll).
   - **Short Permissions / Official Duty**: An approved 2-hour morning hospital/bank permission waives `late_minutes` without consuming a full leave day.

---

## 6. Database Schema Architecture

```mermaid
erDiagram
    BRANCHES ||--o{ DEPARTMENTS : contains
    BRANCHES ||--o{ DEVICES : hosts
    BRANCHES ||--o{ EMPLOYEES : employs
    DEPARTMENTS ||--o{ EMPLOYEES : groups
    USERS ||--o{ AUDIT_LOGS : generates

    EMPLOYEES ||--o{ BIOMETRIC_TEMPLATES : has
    EMPLOYEES ||--o{ EMPLOYEE_SHIFTS : assigned
    SHIFTS ||--o{ EMPLOYEE_SHIFTS : defines

    DEVICES ||--o{ RAW_ATTENDANCE_LOGS : captures
    EMPLOYEES ||--o{ RAW_ATTENDANCE_LOGS : produces
    EMPLOYEES ||--o{ DAILY_ATTENDANCE : summarizes

    EMPLOYEES ||--o{ LEAVE_REQUESTS : submits
    LEAVE_TYPES ||--o{ LEAVE_REQUESTS : categorizes
    EMPLOYEES ||--o{ ATTENDANCE_ADJUSTMENTS : requests

    BRANCHES {
        uuid id PK
        string code UK
        string name
        string timezone
        boolean is_active
    }

    DEVICES {
        uuid id PK
        uuid branch_id FK
        string name
        string serial_number UK
        string ip_address
        int port "Default 4370"
        string comm_key_encrypted
        string sync_mode "TCP_POLL_LIVE | ADMS_PUSH | USB_ONLY"
        timestamptz last_seen_at
        timestamptz last_sync_at
        string status "ONLINE | OFFLINE | ERROR"
    }

    EMPLOYEES {
        uuid id PK
        uuid branch_id FK
        uuid department_id FK
        string employee_code UK "e.g. EMP-0042"
        int biometric_pin UK "Numeric ZK PIN e.g. 1042"
        string full_name
        string phone
        string email
        string designation
        string employment_status "ACTIVE | SUSPENDED | TERMINATED"
        date joined_on
    }

    BIOMETRIC_TEMPLATES {
        uuid id PK
        uuid employee_id FK
        int finger_index "0 to 9"
        bytea template_encrypted "AES-256-GCM VX10 blob"
        string template_hash
        uuid source_device_id FK
        timestamptz updated_at
    }

    SHIFTS {
        uuid id PK
        string name "Regular Day / Night Shift"
        time start_time
        time end_time
        boolean crosses_midnight
        int grace_in_mins
        int early_out_grace_mins
        int break_duration_mins
        int min_overtime_mins
        int half_day_min_work_mins
        int full_day_min_work_mins
    }

    RAW_ATTENDANCE_LOGS {
        bigint id PK
        uuid device_id FK
        int biometric_pin
        uuid employee_id FK
        timestamptz punched_at
        int verify_mode "1=FP, 0=Pwd, 15=Face"
        int punch_state "0=In, 1=Out, 4=OT-In, 5=OT-Out"
        string ingestion_source "TCP_LIVE | TCP_POLL | ADMS | USB_DAT"
        boolean is_ignored_duplicate
        timestamptz ingested_at
    }

    DAILY_ATTENDANCE {
        uuid id PK
        uuid employee_id FK
        date attendance_date
        uuid shift_id FK
        timestamptz first_in_at
        timestamptz last_out_at
        string status "PRESENT | LATE | HALF_DAY | ABSENT | ON_LEAVE | HOLIDAY | WEEKEND | MISSED_OUT"
        int worked_mins
        int late_mins
        int early_out_mins
        int overtime_raw_mins
        int overtime_approved_mins
        boolean is_regularized
    }
```

**Key Integrity Constraints**:
- `RAW_ATTENDANCE_LOGS` enforces `UNIQUE (biometric_pin, punched_at, COALESCE(device_serial, 'MANUAL'))` — polling the full ZKTeco buffer 100 times or importing the same USB `.dat` file twice produces **zero duplicate records**.
- `DAILY_ATTENDANCE` enforces `UNIQUE (employee_id, attendance_date)` and can be deterministically recomputed for any date range whenever HR retroactively approves a leave, adds a forgotten public holiday, or uploads offline USB logs.

---

## 7. Security, RBAC & LAN Hardening

Because biometric data is sensitive and ZKTeco terminals sit at physical entrances on the LAN, the architecture enforces five layers of protection:

1. **ZKTeco `CommKey` & Keypad Admin Lock**:
   - Every ZKTeco device is configured with a non-zero numeric **Communication Key (`CommKey`)** (stored encrypted in `devices.comm_key_encrypted`). Without this password, anyone plugging a laptop into the LAN could use free ZKTeco tools on port `4370` to alter attendance logs.
   - At least one HR/IT supervisor is pushed to the terminal with `Privilege = Admin (14)`, locking the physical `MENU` button on the ZKTeco keypad against tampering by staff.
2. **Network Segmentation Recommendation**:
   - Assign static IPs (or DHCP MAC reservations) to all ZKTeco terminals, ideally on an isolated IoT/Biometric subnet where only the Attendance Server IP can reach TCP/UDP `4370`.
3. **Encryption of Biometric Templates at Rest**:
   - Raw VX10 fingerprint templates pulled from devices are encrypted using `AES-256-GCM` via an environment master key before writing to PostgreSQL.
4. **Multi-Branch & Multi-Department Role-Based Access Control (RBAC)**:
   - **`SUPER_ADMIN`**: Full system configuration, device keys, branches, RBAC, audit logs, database backup trigger.
   - **`HR_ADMIN`**: Employee onboarding, fingerprint sync, shifts/rosters, leave & excuse approvals, attendance regularization, full reports.
   - **`BRANCH_MANAGER`**: Scoped strictly to their `branch_id` (devices, employees, leaves, overtime approvals, and branch reports).
   - **`DEPT_SUPERVISOR`**: Scoped strictly to their `department_id` (view live team attendance, approve team leave/OT/permissions).
   - **`PAYROLL_OFFICER`**: Read-only access to finalized attendance summaries and CSV/Excel/PDF payroll exports (cannot alter punches or shifts).
5. **Append-Only Audit Trail**:
   - Every manual punch addition, overtime approval, shift edit, device command, or user login records `actor_id`, `ip_address`, `entity_type`, `before_json`, and `after_json` in `audit_logs`.

---

## 8. Reporting, Payroll Exports & Notification Architecture

### 8.1 Built-in Reports & Payroll Exports (`CSV`, `XLSX`, `PDF`)
1. **Live Today Board**: Real-time Present / Late / Not-Yet-In / On-Leave headcount by Branch & Department with live punch ticker.
2. **Daily Attendance Register**: In-time, Out-time, Shift, Worked Hours, Late Minutes, Early-Out Minutes, OT Hours, and Remarks.
3. **Monthly Attendance Matrix (Muster Roll)**: Classic `Employee x Day (1..31)` grid (`P`, `L`, `HD`, `A`, `LV`, `H`, `WO`) ready for notice boards or HR sign-off.
4. **Exception & Discipline Report**: Top latecomers, chronic absentees, and unresolved `MISSED_OUT` punches.
5. **Payroll Summary Export**: Per-employee totals for a pay period:
   - `Scheduled Days`, `Days Worked`, `Paid Leave Days`, `Unpaid Leave / Absent Days`, `Total Late Minutes`, `Approved Regular OT Hours (1.5x)`, `Approved Holiday/Weekend OT Hours (2.0x)`, `Payable Days`.
   - Exportable in custom CSV column mappings for instant import into existing payroll software or Excel payroll sheets.

### 8.2 Offline-Resilient Alerts (`SMS` / `Email` / `WhatsApp`)
- Uses a pluggable **Provider Adapter Pattern** backed by `notification_outbox`:
  - **SMS Adapters**: Local/regional HTTP SMS gateways (e.g., **Arkesel**, **Hubtel**, **mNotify** for Ghana, plus **Twilio** / generic REST webhook) + optional local USB GSM modem webhook.
  - **Email Adapter**: Standard SMTP / StartTLS (works with internal Exchange/Postfix or Gmail/M365 relay).
  - **WhatsApp Adapter**: Meta WhatsApp Cloud API / configurable webhook.
- **Supported Triggers** (all individually toggleable):
  - *Daily Morning Attendance Summary* to Branch/Dept Managers (e.g., at `09:00`: who is Present, Late, Absent, On Leave).
  - *Device Offline Alert* if a ZKTeco terminal misses heartbeats for `> 15 minutes`.
  - *Optional Employee Alerts*: Leave approval/rejection confirmation, or instant late/missed-checkout reminders.
- If the local LAN has no internet at the moment an alert is generated, items stay `QUEUED` in `notification_outbox` with exponential backoff and expire cleanly if past their validity window (`expires_at`), preventing midnight SMS floods when internet returns.

---

## 9. Proposed Repository Structure (`BIO_MANAGEMENT_SYSTEM`)

```text
BIO_MANAGEMENT_SYSTEM/
├── docker-compose.yml              # Option B: One-command Docker stack (MariaDB/Postgres, API, UI, Nginx)
├── .env.example                    # On-prem config (XAMPP MySQL URL or Postgres URL, keys, SMS/SMTP)
├── deploy/
│   └── xampp/                      # Option A: XAMPP Native Deployment Kit
│       ├── httpd-vhosts.conf       # Ready-to-drop XAMPP Apache VirtualHost (SPA + /api + /ws + /iclock)
│       ├── .htaccess               # Vue 3 SPA FallbackResource & cache headers for htdocs
│       └── install_service.bat     # Registers FastAPI + ZK Sync Daemon as auto-start Windows Service (NSSM)
├── scripts/
│   ├── backup_db.py                # Cross-platform automated mysqldump / pg_dump rotation & retention
│   └── zk_simulator.py             # Software ZKTeco simulator for testing live punches without hardware
├── backend/
│   ├── Dockerfile
│   ├── pyproject.toml
│   ├── alembic/                    # Database migrations (compatible with XAMPP MariaDB/MySQL & PostgreSQL)
│   └── app/
│       ├── main.py                 # FastAPI entrypoint + WebSocket live feed + /iclock ADMS routes
│       ├── core/                   # JWT auth, RBAC dependencies, AES-256 template crypto, config
│       ├── models/                 # SQLAlchemy 2.0 models (branches, devices, employees, shifts, logs)
│       ├── schemas/                # Pydantic v2 request/response DTOs
│       ├── services/
│       │   ├── zk_client.py        # pyzk wrapper (live_capture, poll, clock sync, user/FP template sync)
│       │   ├── usb_dat_parser.py   # ZKTeco SSR_AttLog.dat / attlog.dat file parser
│       │   ├── attendance_engine.py# Debounce, shift pairing, cross-midnight, grace/late/OT calculator
│       │   ├── report_exporter.py  # CSV, openpyxl XLSX, and ReportLab PDF report builders
│       │   └── notifications/      # Outbox processor + SMTP, SMS (Arkesel/Hubtel/mNotify/Twilio), WhatsApp
│       ├── api/v1/                 # Modular REST endpoints (auth, org, devices, employees, shifts, leaves, reports)
│       └── workers/                # Background daemon for device TCP connections & scheduled batch jobs
└── frontend/                       # Vue 3 + TypeScript + Vite + Pinia + PrimeVue + Tailwind CSS
    ├── Dockerfile
    ├── nginx.conf                  # Used in Docker mode (XAMPP uses deploy/xampp/httpd-vhosts.conf)
    ├── package.json
    └── src/
        ├── views/
        │   ├── DashboardLiveView.vue   # Real-time attendance ticker & headcount cards
        │   ├── DevicesView.vue         # ZKTeco status, ping/sync trigger, clock sync, USB .dat upload
        │   ├── EmployeesView.vue       # Staff directory, biometric PIN, push/pull fingerprint templates
        │   ├── ShiftsRostersView.vue   # Day/night shifts, grace rules, department/individual rosters
        │   ├── AttendanceLogsView.vue  # Daily computed sheets, missed-punch regularization modal, raw logs
        │   ├── LeavesHolidaysView.vue  # Leave types, approval queue, permissions, holiday calendar
        │   ├── ReportsPayrollView.vue  # Muster roll, late/OT summaries, Excel/CSV/PDF downloads
        │   └── SettingsRbacView.vue    # Branches, departments, users/roles, SMS/Email alert rules, audit log
        └── components/                 # Offline-ready UI components, data tables, status badges
```

---

## 10. Phased Implementation Roadmap

We are building the complete production system inside `BIO_MANAGEMENT_SYSTEM` in four clean phases:

- **Phase 1 — Foundation, Database (XAMPP MariaDB / Postgres), RBAC & ZKTeco Ingestion Engine**
  - Scaffold FastAPI + SQLAlchemy 2.0 (supporting both XAMPP MySQL/MariaDB `3306` and Docker) + XAMPP `httpd-vhosts.conf` & Docker Compose configs.
  - Implement Organization hierarchy (Branches, Departments), RBAC (`Super Admin` through `Payroll Officer`), and Audit Logging.
  - Build the ZKTeco Integration Layer: `pyzk` TCP `4370` Live/Poll Connector, `/iclock` ADMS Push Receiver, USB `attlog.dat` Parser, AES-256 fingerprint template vault, and a built-in **ZKTeco Hardware Simulator** so you can test punches immediately before connecting physical terminals.
- **Phase 2 — Attendance Rule Engine, Shifts, Leaves & Regularization**
  - Implement Day & Cross-Midnight Shift definitions, Employee/Department Shift Assignments, Debounce logic, `IN`/`OUT` auto-pairing, Grace/Late/Half-Day/Overtime calculations, Public Holidays, Leave workflows, and Missed-Punch / Short-Permission regularizations.
- **Phase 3 — Offline-Ready LAN Web Portal (Vue 3) & Live Reception Monitor**
  - Build the **Vue 3 + TypeScript + PrimeVue + Tailwind CSS** enterprise dashboard (100% locally bundled assets for LAN-only use, compiling cleanly into `htdocs` for XAMPP `httpd`) covering Live WebSocket Feed, Device Manager, Employee & Fingerprint Sync UI, Shift/Leave Management, and Exception Queue.
- **Phase 4 — Payroll/Report Exporters, Notification Outbox & On-Premise Operations**
  - Implement Excel (`XLSX`), `CSV`, and `PDF` reports (Daily Register, Monthly Muster Roll, Payroll Summary).
  - Build the offline-resilient Notification Outbox (`Email`, `SMS` via Arkesel/Hubtel/mNotify/Twilio, `WhatsApp` adapters) + automated DB backup scripts and step-by-step XAMPP & Docker setup guide.
