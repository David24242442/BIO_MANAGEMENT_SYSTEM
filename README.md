# Biometric Attendance Management System

On-Premise (LAN-first) Employee Biometric Attendance Management System engineered for **ZKTeco standalone fingerprint terminals** (e.g., ZKTeco K40 / K40 Pro, K14, LX50, WL20, F18), supporting **XAMPP (`Apache httpd` VirtualHost + MariaDB/MySQL)** as well as **Docker Compose**, with a **Vue 3** web dashboard.

Full architecture documentation: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)

---

## Core Architecture Highlights

- **Triple-Path ZKTeco Ingestion**:
  1. **LAN TCP/IP Port `4370` (`pyzk`)**: Real-time & scheduled reconciliation polling, RTC clock drift sync, `CommKey` authentication, and single-enrollment fingerprint template backup/distribution (`AES-256-GCM` encrypted at rest).
  2. **ZKTeco ADMS / ICLOCK Push (`/iclock/cdata`)**: Direct HTTP push support for multi-subnet or branch terminals (proxied seamlessly through XAMPP `httpd` on Port `80`).
  3. **USB Flash Drive Fallback (`SSR_AttLog.dat` / `attlog.dat`)**: Drag-and-drop offline import when LAN cables or networks are down.
- **Zero-Duplicate & Debounced Ledger**: Composite unique constraints prevent duplicate punches across repeated polls/imports, while a configurable anti-passback debounce window (`180s` default) prevents accidental double-taps from breaking `IN`/`OUT` pairing.
- **Dual Deployment Ready**:
  - **Option A — XAMPP Native (Windows / Linux Office PC)**: Uses XAMPP's **MariaDB/MySQL (`3306`)** and **Apache `httpd-vhosts.conf`** (`deploy/xampp/httpd-vhosts.conf`) to serve the compiled **Vue 3** app and reverse-proxy `/api/`, `/ws/`, and `/iclock/`.
  - **Option B — Docker Compose**: One-command `docker compose up -d`.

---

## Quick Start (Backend & ZKTeco Simulator)

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e ".[dev]"

# Copy .env.example -> .env and set DATABASE_URL to XAMPP MySQL:
# DATABASE_URL="mysql+pymysql://root:@127.0.0.1:3306/bio_attendance?charset=utf8mb4"
uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

### Run Automated Test Suite

```bash
cd backend
pytest -v
```

### Test Punches Without Physical Hardware

```bash
# Push a simulated live fingerprint scan over ZKTeco ADMS protocol:
python3 scripts/zk_simulator.py push-punch --url http://127.0.0.1:8000 --sn ZKK40GH001 --pin 1001

# Generate a sample USB flash drive SSR_AttLog.dat export:
python3 scripts/zk_simulator.py generate-dat --out sample_SSR_AttLog.dat --pins 1001 1002
```
